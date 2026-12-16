from __future__ import annotations

import errno
import hashlib
import hmac
import json
import logging
import os
import shutil
import stat
import tempfile
import zipfile
from datetime import UTC, datetime
from io import TextIOWrapper
from pathlib import Path, PurePosixPath
from typing import Any
from uuid import UUID, uuid4

from fastapi import HTTPException
from pydantic import ValidationError
from sqlalchemy import func
from sqlalchemy.orm import selectinload
from sqlmodel import Session, select

from app.core.config import settings
from app.core.task_cancellation import (
    TASK_CANCELLED_MESSAGE,
    CancellationToken,
    TaskCancelledError,
)
from app.enums import QueueStatus
from app.media_paths import (
    audio_filename_candidates,
    logical_audio_media_path,
    logical_photo_media_path,
    media_root,
    resolve_existing_media_path,
)
from app.models import (
    Annotation,
    AnnotationReview,
    AnnotationReviewStatus,
    AudioSetting,
    Camera,
    Collection,
    FileUpload,
    IucnGet,
    Label,
    LabelMedia,
    Lens,
    License,
    Media,
    MediaCollection,
    Microphone,
    PhotoSetting,
    Project,
    ProjectCollection,
    Queue,
    Recorder,
    Sensor,
    Setting,
    Site,
    SiteCollection,
    SiteProject,
    SoundClassification,
    Taxon,
    User,
)
from app.repositories import device_repository
from app.repositories.label_repository import label_repository
from app.repositories.taxon_repository import taxon_repository
from app.repositories.user_repository import user_repository
from app.schemas.data_import import (
    DataImportSummary,
    DataImportWarning,
)
from app.schemas.offline_bundle import (
    OfflineBundleManifest,
    OfflineBundlePayloads,
    OfflineMediaPayload,
    OfflineSensorPayload,
    OfflineTaxonPayload,
)
from app.services.annotation_service import _normalize_annotation_fields
from app.services import permission_service
from app.services.media_preview_service import generate_media_previews
from app.services.storage_service import ensure_available_storage
from app.services.upload_validation_service import validate_filename

logger = logging.getLogger(__name__)

BUNDLE_SCHEMA = "offline-bundle"
SIGNATURE_ALGORITHM = "hmac-sha256"
SIGNATURE_ALGORITHM_NONE = "none"
_KEY_FEDERATION_SECRET = "network_federation_secret"
_ARCHIVE_COPY_CHUNK_SIZE = 1024 * 1024
_MAX_ARCHIVE_MEMBERS = 100_000
_MAX_COMPRESSION_RATIO = 200


def _json_default(value: Any) -> Any:
    if isinstance(value, datetime):
        dt = value if value.tzinfo else value.replace(tzinfo=UTC)
        return dt.strftime("%Y-%m-%d %H:%M:%S")
    if isinstance(value, UUID):
        return str(value)
    raise TypeError(f"Object of type {type(value)!r} is not JSON serializable")


def _canonical_json_bytes(payload: Any) -> bytes:
    return json.dumps(
        payload,
        ensure_ascii=False,
        separators=(",", ":"),
        sort_keys=True,
        default=_json_default,
    ).encode("utf-8")


def _get_federation_secret(session: Session) -> str:
    row = session.get(Setting, _KEY_FEDERATION_SECRET)
    return row.value.strip() if row and row.value else ""


def _compute_signature(manifest: dict[str, Any], checksums: dict[str, str], secret: str = "") -> str:
    if not secret:
        return ""
    message = _canonical_json_bytes({"checksums": checksums, "manifest": manifest})
    return hmac.new(secret.encode("utf-8"), message, hashlib.sha256).hexdigest()


def _safe_bundle_member(path: str) -> PurePosixPath:
    pure = PurePosixPath(path)
    if pure.is_absolute() or ".." in pure.parts:
        raise HTTPException(status_code=400, detail=f"Unsafe bundle path: {path}")
    return pure


def _hash_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as file_obj:
        for chunk in iter(lambda: file_obj.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def _hash_archive_member(archive: zipfile.ZipFile, member: str) -> str:
    digest = hashlib.sha256()
    try:
        with archive.open(member) as source:
            for chunk in iter(lambda: source.read(_ARCHIVE_COPY_CHUNK_SIZE), b""):
                digest.update(chunk)
    except KeyError as exc:
        raise HTTPException(status_code=400, detail=f"Missing bundle payload file: {member}") from exc
    return digest.hexdigest()


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(_canonical_json_bytes(payload))


def _write_json_array(path: Path, payloads) -> int:
    """Write a JSON array incrementally and return its item count."""
    path.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with path.open("wb") as output:
        output.write(b"[")
        for payload in payloads:
            if count:
                output.write(b",")
            output.write(_canonical_json_bytes(payload))
            count += 1
        output.write(b"]")
    return count


def _iter_query(session: Session, statement):
    result = session.exec(statement.execution_options(yield_per=1000))
    for partition in result.partitions(1000):
        yield from partition


def _collection_payload(collection: Collection) -> dict[str, Any]:
    return {
        "collection_id": collection.collection_id,
        "uuid": str(collection.uuid),
        "name": collection.name,
        "doi": collection.doi,
        "description": collection.description,
        "sphere": collection.sphere,
        "external_media_url": collection.external_media_url,
        "project_url": collection.project_url,
        "public_access": collection.public_access,
        "public_tags": collection.public_tags,
        "creator_id": collection.creator_id,
        "creation_date": collection.creation_date,
    }


def _site_payload(site: Site) -> dict[str, Any]:
    return {
        "site_id": site.site_id,
        "uuid": str(site.uuid),
        "name": site.name,
        "longitude": site.longitude,
        "latitude": site.latitude,
        "topography_m": site.topography_m,
        "freshwater_depth_m": site.freshwater_depth_m,
        "realm_id": site.realm_id,
        "biome_id": site.biome_id,
        "functional_type_id": site.functional_type_id,
        "iho": site.iho,
        "gadm0": site.gadm0,
        "gadm1": site.gadm1,
        "gadm2": site.gadm2,
        "gadm0_gid": site.gadm0_gid,
        "gadm1_gid": site.gadm1_gid,
        "gadm2_gid": site.gadm2_gid,
        "creator_id": site.creator_id,
        "creation_date": site.creation_date,
    }


def _annotation_payload(annotation: Annotation) -> dict[str, Any]:
    return {
        "annotation_id": annotation.annotation_id,
        "uuid": str(annotation.uuid),
        "media_uuid": str(annotation.media.uuid) if annotation.media else None,
        "sound_id": annotation.sound_id,
        "object_type": annotation.object_type,
        "creator_id": annotation.creator_id,
        "taxon_id": annotation.taxon_id,
        "creator_type": annotation.creator_type,
        "confidence": annotation.confidence,
        "min_x": annotation.min_x,
        "max_x": annotation.max_x,
        "min_y": annotation.min_y,
        "max_y": annotation.max_y,
        "uncertain": annotation.uncertain,
        "sound_distance_m": annotation.sound_distance_m,
        "distance_not_estimable": annotation.distance_not_estimable,
        "individual_num": annotation.individual_num,
        "animal_sound_type": annotation.animal_sound_type,
        "reference": annotation.reference,
        "comments": annotation.comments,
        "creation_date": annotation.creation_date,
    }


def _review_payload(review: AnnotationReview) -> dict[str, Any]:
    status_name = review.status.name if review.status else None
    annotation_uuid = str(review.annotation.uuid) if review.annotation else None
    return {
        "annotation_uuid": annotation_uuid,
        "reviewer_id": review.reviewer_id,
        "status_id": review.annotation_review_status_id,
        "status_name": status_name,
        "taxon_id": review.taxon_id,
        "note": review.note,
        "creation_date": review.creation_date,
    }


def _label_assignment_payload(label_media: LabelMedia) -> dict[str, Any]:
    return {
        "media_uuid": str(label_media.media.uuid) if label_media.media else None,
        "user_id": label_media.user_id,
        "label_name": label_media.label.name if label_media.label else None,
    }


def _taxon_payload(taxon: Taxon) -> dict[str, Any]:
    return {
        "taxon_id": taxon.taxon_id,
        "col_species_id": taxon.col_species_id,
        "col_genus_id": taxon.col_genus_id,
        "col_family_id": taxon.col_family_id,
        "col_order_id": taxon.col_order_id,
        "col_class_id": taxon.col_class_id,
        "cached_scientific_name": taxon.cached_scientific_name,
        "cached_common_name": taxon.cached_common_name,
        "taxonomy_source": taxon.taxonomy_source,
    }


def _recorder_payload(recorder: Recorder | None) -> dict[str, Any] | None:
    if recorder is None:
        return None
    return {
        "uuid": str(recorder.uuid),
        "name": recorder.name,
        "version": recorder.version,
        "brand": recorder.brand,
    }


def _microphone_payload(microphone: Microphone | None) -> dict[str, Any] | None:
    if microphone is None:
        return None
    return {
        "uuid": str(microphone.uuid),
        "name": microphone.name,
        "microphone_element": microphone.microphone_element,
        "sensitivity": microphone.sensitivity,
        "signal_to_noise_ratio": microphone.signal_to_noise_ratio,
    }


def _camera_payload(camera: Camera | None) -> dict[str, Any] | None:
    if camera is None:
        return None
    return {
        "uuid": str(camera.uuid),
        "name": camera.name,
        "version": camera.version,
        "brand": camera.brand,
    }


def _lens_payload(lens: Lens | None) -> dict[str, Any] | None:
    if lens is None:
        return None
    return {
        "uuid": str(lens.uuid),
        "name": lens.name,
        "focal_length": lens.focal_length,
        "max_aperture": lens.max_aperture,
        "brand": lens.brand,
    }


def _sensor_payload(sensor: Sensor) -> dict[str, Any]:
    return {
        "sensor_id": sensor.sensor_id,
        "uuid": str(sensor.uuid),
        "name": sensor.name,
        "sensor_type": sensor.sensor_type,
        "description": sensor.description,
        "serial_number": sensor.serial_number,
        "recorder": _recorder_payload(sensor.recorder),
        "microphone": _microphone_payload(sensor.microphone),
        "camera": _camera_payload(sensor.camera),
        "lens": _lens_payload(sensor.lens),
    }


def _user_payload(user: User) -> dict[str, Any]:
    return {
        "user_id": user.user_id,
        "username": user.username,
        "email": user.email,
    }


def _sound_classification_payload(sound: SoundClassification) -> dict[str, Any]:
    return {
        "sound_id": sound.sound_id,
        "soundscape_component": sound.soundscape_component,
        "sound_type": sound.sound_type,
    }


def _resolve_media_source(session: Session, media: Media) -> Path:
    """Resolve the single physical media file for bundle export and duplicate checks.

    Bucket lookup order:
    1. If ``media.storage_collection_id`` is set, inspect that storage bucket first and
       stop scanning additional linked buckets once any candidate is found there.
    2. Otherwise inspect all linked collection buckets; if files are found across
       multiple buckets, raise HTTP 409 as ambiguous.

    Within each collection bucket:
    - Audio media checks the exact ``media.filename`` first. When the exact file exists,
      alternate same-stem extension fallbacks are not consulted.
    - When the exact audio file is absent, same-stem fallback extensions from
      ``audio_filename_candidates`` are checked; if multiple fallbacks exist, raise
      HTTP 409 as ambiguous.
    - Photo media checks only the exact ``media.filename``.
    """
    if media.media_type not in {"audio", "photo"}:
        raise HTTPException(
            status_code=409,
            detail=f"Media {media.uuid} has unsupported type {media.media_type!r}",
        )
    if not media.filename or media.directory is None:
        raise HTTPException(status_code=409, detail=f"Media {media.uuid} has no storage path")

    linked_collection_ids = list(
        session.exec(
            select(MediaCollection.collection_id).where(MediaCollection.media_id == media.media_id)
        ).all()
    )
    collection_ids: list[int] = []
    if media.storage_collection_id is not None:
        collection_ids.append(media.storage_collection_id)
    for linked_collection_id in linked_collection_ids:
        if linked_collection_id not in collection_ids:
            collection_ids.append(linked_collection_id)
    candidates: list[Path] = []
    for linked_collection_id in collection_ids:
        if media.media_type == "audio":
            audio_candidates = audio_filename_candidates(media.filename)
            if audio_candidates:
                exact_resolved = resolve_existing_media_path(
                    logical_audio_media_path(
                        linked_collection_id,
                        media.directory,
                        audio_candidates[0],
                    )
                )
                if exact_resolved is not None:
                    if exact_resolved not in candidates:
                        candidates.append(exact_resolved)
                else:
                    for fallback_candidate in audio_candidates[1:]:
                        resolved = resolve_existing_media_path(
                            logical_audio_media_path(
                                linked_collection_id,
                                media.directory,
                                fallback_candidate,
                            )
                        )
                        if resolved is not None and resolved not in candidates:
                            candidates.append(resolved)
        else:
            resolved = resolve_existing_media_path(
                logical_photo_media_path(
                    linked_collection_id,
                    media.directory,
                    media.filename,
                )
            )
            if resolved is not None and resolved not in candidates:
                candidates.append(resolved)
        if candidates and linked_collection_id == media.storage_collection_id:
            break
    if not candidates:
        raise HTTPException(
            status_code=409,
            detail=f"Media {media.uuid} binary file is missing",
        )
    if len(candidates) > 1:
        raise HTTPException(
            status_code=409,
            detail=f"Media {media.uuid} resolves to multiple binary files",
        )
    return candidates[0]


def _media_bundle_relative_path(media: Media, source: Path) -> str:
    media_root_name = "sounds" if media.media_type == "audio" else "images"
    return (Path("media") / media_root_name / str(media.uuid) / source.name).as_posix()


def _media_payload(media: Media, source: Path | None = None) -> dict[str, Any]:
    audio_setting = None
    if media.audio_setting:
        audio_setting = {
            "recording_gain_db": media.audio_setting.recording_gain_db,
            "sampling_rate_hz": media.audio_setting.sampling_rate_hz,
            "bit_depth": media.audio_setting.bit_depth,
            "channel_num": media.audio_setting.channel_num,
            "duration_s": media.audio_setting.duration_s,
            "file_metadata": media.audio_setting.file_metadata,
        }

    photo_setting = None
    if media.photo_setting:
        photo_setting = {
            "exposure_ms": media.photo_setting.exposure_ms,
            "aperture": media.photo_setting.aperture,
            "iso": media.photo_setting.iso,
        }

    payload = {
        "media_id": media.media_id,
        "uuid": str(media.uuid),
        "media_type": media.media_type,
        "is_metadata": media.is_metadata,
        "directory": media.directory,
        "filename": source.name if source is not None else None,
        "name": media.name,
        "medium": media.medium,
        "duty_cycle_recording": media.duty_cycle_recording,
        "duty_cycle_period": media.duty_cycle_period,
        "note": media.note,
        "date_time": media.date_time,
        "creation_date": media.creation_date,
        "size_b": source.stat().st_size if source is not None else None,
        "md5_hash": media.md5_hash,
        "doi": media.doi,
        "uploader_id": media.uploader_id,
        "creator_id": media.creator_id,
        "site_uuid": str(media.site.uuid) if media.site else None,
        "license_name": media.license.name if media.license else None,
        "sensor_id": media.sensor_id,
        "audio_setting": audio_setting,
        "photo_setting": photo_setting,
        "bundle_path": _media_bundle_relative_path(media, source) if source is not None else None,
        "bundle_sha256": _hash_file(source) if source is not None else None,
    }
    return payload


def estimate_collection_bundle_export_bytes(session: Session, collection_id: int) -> int:
    """Estimate target filesystem bytes required to write an exported collection bundle."""
    known_media_bytes = int(
        session.exec(
            select(func.coalesce(func.sum(Media.size_b), 0))
            .join(MediaCollection, MediaCollection.media_id == Media.media_id)
            .where(
                MediaCollection.collection_id == collection_id,
                Media.is_metadata == False,  # noqa: E712
                Media.size_b.is_not(None),
            )
        ).one()
        or 0
    )
    unsized_media = session.exec(
        select(Media)
        .join(MediaCollection, MediaCollection.media_id == Media.media_id)
        .where(
            MediaCollection.collection_id == collection_id,
            Media.is_metadata == False,  # noqa: E712
            Media.size_b.is_(None),
        )
    ).all()
    fallback_media_bytes = 0
    for media in unsized_media:
        try:
            source = _resolve_media_source(session, media)
            fallback_media_bytes += source.stat().st_size
        except (HTTPException, OSError):
            continue
    media_bytes = known_media_bytes + fallback_media_bytes
    overhead = max(64 * 1024, int(media_bytes * 0.02))
    return media_bytes + overhead


def export_collection_bundle(
    session: Session,
    collection_id: int,
    *,
    output_path: Path,
    cancellation_token: CancellationToken | None = None,
) -> dict[str, Any]:
    if cancellation_token is not None:
        cancellation_token.raise_if_cancelled()
    collection = session.get(Collection, collection_id)
    if collection is None:
        raise HTTPException(status_code=404, detail="Collection not found")

    media_statement = (
        select(Media)
        .join(MediaCollection, MediaCollection.media_id == Media.media_id)
        .where(MediaCollection.collection_id == collection_id)
        .options(
            selectinload(Media.audio_setting),
            selectinload(Media.photo_setting),
            selectinload(Media.site),
            selectinload(Media.license),
        )
    )
    site_statement = (
        select(Site)
        .join(SiteCollection, SiteCollection.site_id == Site.site_id)
        .where(SiteCollection.collection_id == collection_id)
    )
    annotation_statement = (
        select(Annotation)
        .join(MediaCollection, MediaCollection.media_id == Annotation.media_id)
        .where(MediaCollection.collection_id == collection_id)
        .options(selectinload(Annotation.media))
    )
    review_statement = (
        select(AnnotationReview)
        .join(Annotation, Annotation.annotation_id == AnnotationReview.annotation_id)
        .join(MediaCollection, MediaCollection.media_id == Annotation.media_id)
        .where(MediaCollection.collection_id == collection_id)
        .options(
            selectinload(AnnotationReview.annotation),
            selectinload(AnnotationReview.status),
        )
    )
    label_statement = (
        select(LabelMedia)
        .join(MediaCollection, MediaCollection.media_id == LabelMedia.media_id)
        .where(MediaCollection.collection_id == collection_id)
        .options(selectinload(LabelMedia.media), selectinload(LabelMedia.label))
    )

    output = Path(output_path)
    output.parent.mkdir(parents=True, exist_ok=True)
    warnings: list[str] = []

    # Keep temporary JSON metadata beside output rather than container /tmp to avoid filling rootfs.
    with tempfile.TemporaryDirectory(prefix=".offline-bundle-", dir=output.parent) as temp_dir:
        bundle_root = Path(temp_dir)
        data_dir = bundle_root / "data"

        referenced_user_ids: set[int] = set()
        referenced_sensor_ids: set[int] = set()
        referenced_taxon_ids: set[int] = set()
        referenced_sound_ids: set[int] = set()

        if collection.creator_id is not None:
            referenced_user_ids.add(collection.creator_id)

        _write_json(data_dir / "collection.json", _collection_payload(collection))

        def site_payloads():
            for site in _iter_query(session, site_statement):
                if site.creator_id is not None:
                    referenced_user_ids.add(site.creator_id)
                yield _site_payload(site)

        site_count = _write_json_array(data_dir / "sites.json", site_payloads())

        media_type_counts = {"audio": 0, "photo": 0}
        media_file_count = 0
        media_archive_entries: list[tuple[str, Path, str]] = []
        total_media_bytes = 0

        def media_payloads():
            nonlocal media_file_count, total_media_bytes
            for media in _iter_query(session, media_statement):
                if cancellation_token is not None:
                    cancellation_token.raise_if_cancelled()
                source = None if media.is_metadata else _resolve_media_source(session, media)
                payload = _media_payload(media, source)
                try:
                    OfflineMediaPayload.model_validate(payload)
                except ValidationError as exc:
                    raise HTTPException(
                        status_code=409,
                        detail=f"Media {media.uuid} cannot be exported: {exc.errors(include_url=False)}",
                    ) from exc
                if media.uploader_id is not None:
                    referenced_user_ids.add(media.uploader_id)
                if media.creator_id is not None:
                    referenced_user_ids.add(media.creator_id)
                if media.sensor_id is not None:
                    referenced_sensor_ids.add(media.sensor_id)
                if source is not None:
                    media_archive_entries.append(
                        (str(payload["bundle_path"]), source, str(payload["bundle_sha256"]))
                    )
                    total_media_bytes += int(payload["size_b"] or 0)
                    media_file_count += 1
                media_type_counts[media.media_type] += 1
                yield payload

        media_count = _write_json_array(data_dir / "media.json", media_payloads())

        def annotation_payloads():
            for item in _iter_query(session, annotation_statement):
                if item.creator_id is not None:
                    referenced_user_ids.add(item.creator_id)
                if item.taxon_id is not None:
                    referenced_taxon_ids.add(item.taxon_id)
                if item.sound_id is not None:
                    referenced_sound_ids.add(item.sound_id)
                yield _annotation_payload(item)

        annotation_count = _write_json_array(data_dir / "annotations.json", annotation_payloads())

        def review_payloads():
            for item in _iter_query(session, review_statement):
                if item.reviewer_id is not None:
                    referenced_user_ids.add(item.reviewer_id)
                if item.taxon_id is not None:
                    referenced_taxon_ids.add(item.taxon_id)
                yield _review_payload(item)

        review_count = _write_json_array(data_dir / "reviews.json", review_payloads())

        def label_payloads():
            for item in _iter_query(session, label_statement):
                if item.user_id is not None:
                    referenced_user_ids.add(item.user_id)
                yield _label_assignment_payload(item)

        label_count = _write_json_array(data_dir / "labels.json", label_payloads())

        def validated_taxon_payloads():
            for item in (
                _iter_query(
                    session,
                    select(Taxon)
                    .where(Taxon.taxon_id.in_(referenced_taxon_ids))
                    .order_by(Taxon.taxon_id.asc()),
                )
                if referenced_taxon_ids
                else ()
            ):
                payload = _taxon_payload(item)
                try:
                    OfflineTaxonPayload.model_validate(payload)
                except ValidationError as exc:
                    raise HTTPException(
                        status_code=409,
                        detail=f"Taxon {item.taxon_id} cannot be exported: {exc.errors(include_url=False)}",
                    ) from exc
                yield payload

        taxon_count = _write_json_array(data_dir / "taxa.json", validated_taxon_payloads())

        def validated_sensor_payloads():
            for item in (
                _iter_query(
                    session,
                    select(Sensor)
                    .where(Sensor.sensor_id.in_(referenced_sensor_ids))
                    .options(
                        selectinload(Sensor.recorder),
                        selectinload(Sensor.microphone),
                        selectinload(Sensor.camera),
                        selectinload(Sensor.lens),
                    )
                    .order_by(Sensor.sensor_id.asc()),
                )
                if referenced_sensor_ids
                else ()
            ):
                payload = _sensor_payload(item)
                try:
                    OfflineSensorPayload.model_validate(payload)
                except ValidationError as exc:
                    raise HTTPException(
                        status_code=409,
                        detail=f"Sensor {item.uuid} cannot be exported: {exc.errors(include_url=False)}",
                    ) from exc
                yield payload

        sensor_count = _write_json_array(data_dir / "sensors.json", validated_sensor_payloads())
        user_count = _write_json_array(
            data_dir / "users.json",
            (
                _user_payload(item)
                for item in (
                    _iter_query(
                        session,
                        select(User)
                        .where(User.user_id.in_(referenced_user_ids))
                        .order_by(User.user_id.asc()),
                    )
                    if referenced_user_ids
                    else ()
                )
            ),
        )
        sound_classification_count = _write_json_array(
            data_dir / "sound_classifications.json",
            (
                _sound_classification_payload(item)
                for item in (
                    _iter_query(
                        session,
                        select(SoundClassification)
                        .where(SoundClassification.sound_id.in_(referenced_sound_ids))
                        .order_by(SoundClassification.sound_id.asc()),
                    )
                    if referenced_sound_ids
                    else ()
                )
            ),
        )

        checksum_entries: dict[str, str] = {}
        for path in sorted(bundle_root.rglob("*")):
            if cancellation_token is not None:
                cancellation_token.raise_if_cancelled()
            if not path.is_file():
                continue
            rel = path.relative_to(bundle_root).as_posix()
            checksum_entries[rel] = _hash_file(path)
        for arcname, _source, digest in media_archive_entries:
            if cancellation_token is not None:
                cancellation_token.raise_if_cancelled()
            checksum_entries[arcname] = digest

        federation_secret = _get_federation_secret(session)
        signature_algorithm = SIGNATURE_ALGORITHM if federation_secret else SIGNATURE_ALGORITHM_NONE

        manifest = {
            "schema": BUNDLE_SCHEMA,
            "exported_at": datetime.now(UTC),
            "collection_id": collection.collection_id,
            "collection_uuid": str(collection.uuid),
            "includes_media": True,
            "hash_algorithm": "sha256",
            "signature_algorithm": signature_algorithm,
            "counts": {
                "sites": site_count,
                "media": media_count,
                "audio": media_type_counts["audio"],
                "photos": media_type_counts["photo"],
                "media_files": media_file_count,
                "annotations": annotation_count,
                "reviews": review_count,
                "labels": label_count,
                "taxa": taxon_count,
                "sensors": sensor_count,
                "users": user_count,
                "sound_classifications": sound_classification_count,
            },
            "warnings": warnings,
        }
        _write_json(bundle_root / "checksums.json", checksum_entries)
        _write_json(bundle_root / "manifest.json", manifest)
        signature = _compute_signature(manifest, checksum_entries, federation_secret) if federation_secret else ""
        (bundle_root / "manifest.sig").write_text(signature, encoding="utf-8")

        metadata_bytes = sum(
            path.stat().st_size for path in bundle_root.rglob("*") if path.is_file()
        )
        ensure_available_storage(
            total_media_bytes + metadata_bytes,
            path=output.parent,
            operation="collection bundle export",
        )

        archive_entries = [
            (path.relative_to(bundle_root).as_posix(), path)
            for path in bundle_root.rglob("*")
            if path.is_file()
        ] + [(arcname, source) for arcname, source, _ in media_archive_entries]
        archive_entries.sort(key=lambda item: item[0])

        with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
            for arcname, source_path in archive_entries:
                if cancellation_token is not None:
                    cancellation_token.raise_if_cancelled()
                archive.write(source_path, arcname=arcname)

    return {
        "output_path": str(output),
        "collection_id": collection.collection_id,
        "collection_uuid": str(collection.uuid),
        "counts": manifest["counts"],
        "warnings": warnings,
    }


def _load_json(archive: zipfile.ZipFile, member: str) -> Any:
    try:
        with archive.open(member) as source, TextIOWrapper(source, encoding="utf-8") as text:
            return json.load(text)
    except KeyError as exc:
        raise HTTPException(status_code=400, detail=f"Missing required bundle file: {member}") from exc
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail=f"Invalid JSON in bundle file: {member}") from exc


def _verify_bundle(
    archive: zipfile.ZipFile,
    session: Session | None = None,
    federation_secret: str | None = None,
) -> tuple[dict[str, Any], dict[str, str], bool]:
    members = archive.infolist()
    if len(members) > _MAX_ARCHIVE_MEMBERS:
        raise HTTPException(status_code=400, detail="Offline bundle contains too many files")
    member_names = [member.filename for member in members]
    if len(member_names) != len(set(member_names)):
        raise HTTPException(status_code=400, detail="Offline bundle contains duplicate file names")
    for member in members:
        relative = _safe_bundle_member(member.filename)
        mode = member.external_attr >> 16
        if stat.S_ISLNK(mode):
            raise HTTPException(status_code=400, detail=f"Symbolic link is not allowed: {member.filename}")
        if (
            not member.is_dir()
            and member.file_size > 0
            and member.file_size / max(member.compress_size, 1) > _MAX_COMPRESSION_RATIO
        ):
            raise HTTPException(status_code=400, detail=f"Suspicious compression ratio: {member.filename}")
        # Bundles have a deliberately closed layout.  This prevents a signed
        # archive from carrying arbitrary executable or web-served payloads.
        parts = relative.parts
        allowed_root_file = relative.as_posix() in {"manifest.json", "checksums.json", "manifest.sig"}
        allowed_data_file = len(parts) == 2 and parts[0] == "data" and parts[1] in {
            "collection.json",
            "sites.json",
            "media.json",
            "annotations.json",
            "reviews.json",
            "labels.json",
            "taxa.json",
            "sensors.json",
            "users.json",
            "sound_classifications.json",
        }
        allowed_media_file = (
            len(parts) == 4
            and parts[0] == "media"
            and parts[1] in {"sounds", "images"}
            and _is_uuid(parts[2])
        )
        if not member.is_dir() and not (allowed_root_file or allowed_data_file or allowed_media_file):
            raise HTTPException(status_code=400, detail="unsafe_archive")
        if allowed_media_file:
            validate_filename(parts[-1])

    manifest = _load_json(archive, "manifest.json")
    checksums = _load_json(archive, "checksums.json")
    signature = ""
    if "manifest.sig" in archive.namelist():
        try:
            with archive.open("manifest.sig") as source, TextIOWrapper(source, encoding="utf-8") as text:
                signature = text.read().strip()
        except KeyError:
            pass

    try:
        OfflineBundleManifest.model_validate(manifest)
    except ValidationError as exc:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid offline bundle manifest: {exc.errors(include_url=False)}",
        ) from exc
    if not isinstance(checksums, dict) or any(
        not isinstance(key, str)
        or not isinstance(value, str)
        or len(value) != 64
        for key, value in checksums.items()
    ):
        raise HTTPException(status_code=400, detail="Invalid offline bundle checksums")

    payload_members = {
        member.filename
        for member in members
        if not member.is_dir()
        and member.filename not in {"manifest.json", "checksums.json", "manifest.sig"}
    }
    if set(checksums) != payload_members:
        raise HTTPException(
            status_code=400,
            detail="Offline bundle checksum list does not match archive payload files",
        )

    for member, expected in checksums.items():
        actual = _hash_archive_member(archive, member)
        if actual != expected:
            raise HTTPException(status_code=400, detail=f"Checksum mismatch for bundle file: {member}")

    if federation_secret is not None:
        secret = federation_secret.strip()
    elif session is not None:
        secret = _get_federation_secret(session)
    else:
        secret = ""

    sig_algo = manifest.get("signature_algorithm", SIGNATURE_ALGORITHM_NONE)
    signature_verified = False
    if sig_algo == SIGNATURE_ALGORITHM:
        if "manifest.sig" not in archive.namelist():
            raise HTTPException(status_code=400, detail="Missing required bundle file: manifest.sig")
        if secret:
            expected_signature = _compute_signature(manifest, checksums, secret)
            if not hmac.compare_digest(expected_signature, signature):
                raise HTTPException(
                    status_code=400,
                    detail=(
                        "Offline bundle signature verification failed: "
                        "The bundle signature does not match this server's Federation secret. "
                        "Please ensure both instances use the same Federation secret in Settings > Server."
                    ),
                )
            signature_verified = True
        else:
            # Server has no federation secret configured; allow import with signature_verified = False
            signature_verified = False
    else:
        signature_verified = False

    return manifest, checksums, signature_verified


def _is_uuid(value: str) -> bool:
    try:
        UUID(value)
    except ValueError:
        return False
    return True


def _load_json_file(path: Path) -> Any:
    try:
        with path.open(encoding="utf-8") as source:
            return json.load(source)
    except FileNotFoundError as exc:
        raise HTTPException(status_code=400, detail=f"Missing required bundle file: {path.name}") from exc
    except json.JSONDecodeError as exc:
        raise HTTPException(status_code=400, detail=f"Invalid JSON in bundle file: {path.name}") from exc


def _validate_bundle_payloads(
    *,
    manifest: dict[str, Any],
    checksums: dict[str, str],
    collection_payload: Any,
    sites_payload: Any,
    media_payload: Any,
    annotations_payload: Any,
    reviews_payload: Any,
    labels_payload: Any,
    taxa_payload: Any,
    sensors_payload: Any,
    users_payload: Any,
    sound_classifications_payload: Any,
) -> dict[str, Any]:
    try:
        payloads = OfflineBundlePayloads.model_validate(
            {
                "collection": collection_payload,
                "sites": sites_payload,
                "media": media_payload,
                "annotations": annotations_payload,
                "reviews": reviews_payload,
                "labels": labels_payload,
                "taxa": taxa_payload,
                "sensors": sensors_payload,
                "users": users_payload,
                "sound_classifications": sound_classifications_payload,
            }
        )
    except ValidationError as exc:
        raise HTTPException(
            status_code=400,
            detail=f"Invalid offline bundle data: {exc.errors(include_url=False)}",
        ) from exc

    if str(payloads.collection.uuid) != str(manifest["collection_uuid"]):
        raise HTTPException(status_code=400, detail="Collection UUID does not match manifest")

    actual_counts = {
        "sites": len(payloads.sites),
        "media": len(payloads.media),
        "audio": sum(item.media_type == "audio" for item in payloads.media),
        "photos": sum(item.media_type == "photo" for item in payloads.media),
        "media_files": sum(not item.is_metadata for item in payloads.media),
        "annotations": len(payloads.annotations),
        "reviews": len(payloads.reviews),
        "labels": len(payloads.labels),
        "taxa": len(payloads.taxa),
        "sensors": len(payloads.sensors),
        "users": len(payloads.users),
        "sound_classifications": len(payloads.sound_classifications),
    }
    if actual_counts != manifest["counts"]:
        raise HTTPException(status_code=400, detail="Bundle item counts do not match manifest")

    taxon_ids = _unique_lookup_ids((item.taxon_id for item in payloads.taxa), "taxon_id")
    sensor_ids = _unique_lookup_ids((item.sensor_id for item in payloads.sensors), "sensor_id")
    user_ids = _unique_lookup_ids((item.user_id for item in payloads.users), "user_id")
    sound_ids = _unique_lookup_ids((item.sound_id for item in payloads.sound_classifications), "sound_id")

    _check_references_present(
        [payloads.collection.creator_id]
        + [item.creator_id for item in payloads.sites]
        + [item.uploader_id for item in payloads.media]
        + [item.creator_id for item in payloads.media]
        + [item.creator_id for item in payloads.annotations]
        + [item.reviewer_id for item in payloads.reviews]
        + [item.user_id for item in payloads.labels],
        user_ids,
        "user",
    )
    _check_references_present([item.sensor_id for item in payloads.media], sensor_ids, "sensor")
    _check_references_present(
        [item.taxon_id for item in payloads.annotations] + [item.taxon_id for item in payloads.reviews],
        taxon_ids,
        "taxon",
    )
    _check_references_present([item.sound_id for item in payloads.annotations], sound_ids, "sound_classification")

    file_media = [item for item in payloads.media if not item.is_metadata]
    referenced_media_paths = {item.bundle_path for item in file_media}
    if len(referenced_media_paths) != len(file_media):
        raise HTTPException(status_code=400, detail="Multiple media records reference the same bundle file")
    archive_media_paths = {path for path in checksums if path.startswith("media/")}
    if referenced_media_paths != archive_media_paths:
        raise HTTPException(status_code=400, detail="Bundle media records do not match media files")
    for item in file_media:
        if checksums[item.bundle_path] != item.bundle_sha256:
            raise HTTPException(
                status_code=400,
                detail=f"Media checksum does not match media record: {item.uuid}",
            )

    return payloads.model_dump(mode="python")


def _extract_archive(archive: zipfile.ZipFile, destination: Path) -> None:
    members = archive.infolist()
    extracted_bytes = sum(member.file_size for member in members if not member.is_dir())
    media_bytes = sum(
        member.file_size
        for member in members
        if not member.is_dir() and member.filename.startswith("media/")
    )
    # Account for extracted payload plus ~5% preview generation; final media uses same-FS hard links.
    required_space = extracted_bytes + int(media_bytes * 0.05)
    ensure_available_storage(
        required_space,
        path=destination,
        operation="collection bundle extraction",
    )
    for member in members:
        relative = _safe_bundle_member(member.filename)
        target = destination / relative
        if member.is_dir():
            target.mkdir(parents=True, exist_ok=True)
            continue
        target.parent.mkdir(parents=True, exist_ok=True)
        with archive.open(member) as source, target.open("wb") as output:
            shutil.copyfileobj(source, output, length=_ARCHIVE_COPY_CHUNK_SIZE)


def _offline_import_temp_dir(batch_id: str) -> Path:
    return media_root() / "tmp" / "offline-imports" / batch_id


def cleanup_offline_import_artifacts(
    *,
    batch_id: str,
    zip_path: Path | None = None,
) -> None:
    """Best-effort cleanup of uploaded bundle zip and temporary extraction directory."""
    if zip_path is not None:
        try:
            zip_path.unlink(missing_ok=True)
        except OSError:
            logger.warning("Failed to remove uploaded offline import zip: %s", zip_path, exc_info=True)
    extract_root = _offline_import_temp_dir(batch_id)
    if extract_root.exists():
        try:
            shutil.rmtree(extract_root)
        except OSError:
            logger.warning("Failed to remove offline import temp directory: %s", extract_root, exc_info=True)


def _unique_lookup_ids(ids, label: str) -> set[int]:
    seen: set[int] = set()
    for item_id in ids:
        if item_id in seen:
            raise HTTPException(status_code=400, detail=f"Duplicate {label} in bundle: {item_id}")
        seen.add(item_id)
    return seen


def _check_references_present(values: list[int | None], valid_ids: set[int], resource_name: str) -> None:
    missing = sorted({val for val in values if val is not None and val not in valid_ids})
    if missing:
        raise HTTPException(
            status_code=400,
            detail=f"Bundle references unknown {resource_name} id(s): {', '.join(str(v) for v in missing)}",
        )


def _resolve_or_create_collection(
    session: Session,
    payload: dict[str, Any],
    creator_id: int,
) -> tuple[Collection, bool]:
    collection = session.exec(
        select(Collection).where(Collection.uuid == payload["uuid"])
    ).first()
    created = False
    if collection is None:
        collection = Collection(
            uuid=payload["uuid"],
            name=payload["name"],
            doi=payload.get("doi"),
            description=payload.get("description"),
            sphere=payload.get("sphere"),
            external_media_url=payload.get("external_media_url"),
            project_url=payload.get("project_url"),
            public_access=bool(payload.get("public_access", False)),
            public_tags=bool(payload.get("public_tags", False)),
            creator_id=creator_id,
        )
        session.add(collection)
        session.flush()
        created = True
    return collection, created


def _link_collection_to_project(session: Session, project_id: int, collection_id: int) -> bool:
    existing = session.exec(
        select(ProjectCollection).where(
            ProjectCollection.project_id == project_id,
            ProjectCollection.collection_id == collection_id,
        )
    ).first()
    if existing is not None:
        return False
    session.add(ProjectCollection(project_id=project_id, collection_id=collection_id))
    session.flush()
    return True


def _resolve_or_create_site(
    session: Session,
    payload: dict[str, Any],
    creator_id: int,
    project_id: int,
    collection_id: int,
    valid_iucn_ids: set[int],
    missing_iucn: dict[tuple[str, int], int],
) -> tuple[Site, bool, bool]:
    site = session.exec(select(Site).where(Site.uuid == payload["uuid"])).first()
    created = False
    if site is None:
        def resolve_iucn(field_name: str) -> int | None:
            identifier = payload.get(field_name)
            if identifier is None:
                return None
            if identifier in valid_iucn_ids:
                return identifier
            missing_iucn[(field_name, identifier)] = missing_iucn.get((field_name, identifier), 0) + 1
            return None

        site = Site(
            uuid=payload["uuid"],
            name=payload["name"],
            creator_id=creator_id,
            longitude=payload.get("longitude"),
            latitude=payload.get("latitude"),
            topography_m=payload.get("topography_m"),
            freshwater_depth_m=payload.get("freshwater_depth_m"),
            realm_id=resolve_iucn("realm_id"),
            biome_id=resolve_iucn("biome_id"),
            functional_type_id=resolve_iucn("functional_type_id"),
            iho=payload.get("iho"),
            gadm0=payload.get("gadm0"),
            gadm1=payload.get("gadm1"),
            gadm2=payload.get("gadm2"),
            gadm0_gid=payload.get("gadm0_gid"),
            gadm1_gid=payload.get("gadm1_gid"),
            gadm2_gid=payload.get("gadm2_gid"),
        )
        session.add(site)
        session.flush()
        created = True

    collection_linked = session.exec(
        select(SiteCollection).where(
            SiteCollection.site_id == site.site_id,
            SiteCollection.collection_id == collection_id,
        )
    ).first()
    if collection_linked is None:
        session.add(SiteCollection(site_id=site.site_id, collection_id=collection_id))
        collection_linked = True
    else:
        collection_linked = False

    project_linked = session.exec(
        select(SiteProject).where(
            SiteProject.site_id == site.site_id,
            SiteProject.project_id == project_id,
        )
    ).first()
    if project_linked is None:
        session.add(SiteProject(site_id=site.site_id, project_id=project_id))
    session.flush()
    return site, created, collection_linked


def _extract_lowest_col_id_optional(item: dict[str, Any]) -> str | None:
    for field in ("col_species_id", "col_genus_id", "col_family_id", "col_order_id", "col_class_id"):
        value = item.get(field)
        if isinstance(value, str) and value.strip():
            return value.strip()
    return None


def _as_uuid(value: UUID | str) -> UUID:
    return value if isinstance(value, UUID) else UUID(str(value))


def _resolve_bundle_taxa(
    session: Session,
    taxa_payload: list[dict[str, Any]],
    result: DataImportSummary,
) -> dict[int, int]:
    col_ids_to_fetch: set[str] = set()
    custom_names_to_fetch: set[str] = set()
    for item in taxa_payload:
        lowest_col_id = _extract_lowest_col_id_optional(item)
        if lowest_col_id is not None:
            col_ids_to_fetch.add(lowest_col_id)
        else:
            sci_name = str(item.get("cached_scientific_name") or "").strip()
            if sci_name:
                custom_names_to_fetch.add(sci_name)

    col_cache = taxon_repository.get_map_by_lowest_col_ids(session, col_ids_to_fetch)
    custom_cache = taxon_repository.get_custom_map_by_scientific_names(session, custom_names_to_fetch)

    taxon_map: dict[int, int] = {}
    resolved_by_key: dict[tuple[str, str], int] = {}
    for item in taxa_payload:
        lowest_col_id = _extract_lowest_col_id_optional(item)
        if lowest_col_id is not None:
            match_key = ("col", lowest_col_id.casefold())
        else:
            sci_name = str(item.get("cached_scientific_name") or "").strip()
            match_key = ("custom", sci_name.casefold())

        if match_key in resolved_by_key:
            taxon_map[item["taxon_id"]] = resolved_by_key[match_key]
            continue

        if lowest_col_id is not None:
            existing = col_cache.get(match_key[1])
        else:
            existing = custom_cache.get(match_key[1])

        if existing is not None:
            target_id = existing.taxon_id
            result.skipped_counts.taxa += 1
        else:
            source = (item.get("taxonomy_source") or "").strip()
            normalized_source = (
                "custom"
                if lowest_col_id is None
                else (source or "CatalogueOfLife-XR")
            )
            raw_sci_name = item.get("cached_scientific_name")
            cleaned_sci_name = (
                raw_sci_name.strip()
                if isinstance(raw_sci_name, str) and raw_sci_name.strip()
                else raw_sci_name
            )
            taxon = Taxon(
                col_species_id=item.get("col_species_id"),
                col_genus_id=item.get("col_genus_id"),
                col_family_id=item.get("col_family_id"),
                col_order_id=item.get("col_order_id"),
                col_class_id=item.get("col_class_id"),
                cached_scientific_name=cleaned_sci_name,
                cached_common_name=item.get("cached_common_name"),
                taxonomy_source=normalized_source,
            )
            session.add(taxon)
            session.flush()
            target_id = taxon.taxon_id
            result.created_counts.taxa += 1

        resolved_by_key[match_key] = target_id
        taxon_map[item["taxon_id"]] = target_id
    return taxon_map


def _resolve_or_create_device(
    session: Session,
    model: type[Recorder] | type[Microphone] | type[Camera] | type[Lens],
    pk_attr: str,
    payload: dict[str, Any] | None,
    device_map: dict[UUID, Any],
    seen_device_keys: set[tuple[str, UUID]],
    result: DataImportSummary,
) -> int | None:
    if payload is None:
        return None
    dev_uuid = _as_uuid(payload["uuid"])
    seen_key = (pk_attr, dev_uuid)
    existing = device_map.get(dev_uuid)
    if existing is not None:
        if seen_key not in seen_device_keys:
            result.skipped_counts.devices += 1
            seen_device_keys.add(seen_key)
        return int(getattr(existing, pk_attr))
    device = model(**payload)
    session.add(device)
    session.flush()
    device_map[dev_uuid] = device
    seen_device_keys.add(seen_key)
    result.created_counts.devices += 1
    return int(getattr(device, pk_attr))


def _resolve_bundle_sensors(
    session: Session,
    sensors_payload: list[dict[str, Any]],
    result: DataImportSummary,
) -> dict[int, int]:
    sensors_by_uuid = device_repository.get_map_by_uuids(
        session,
        Sensor,
        {_as_uuid(item["uuid"]) for item in sensors_payload},
    )
    recorders_by_uuid = device_repository.get_map_by_uuids(
        session,
        Recorder,
        {_as_uuid(item["recorder"]["uuid"]) for item in sensors_payload if item.get("recorder")},
    )
    mics_by_uuid = device_repository.get_map_by_uuids(
        session,
        Microphone,
        {_as_uuid(item["microphone"]["uuid"]) for item in sensors_payload if item.get("microphone")},
    )
    cameras_by_uuid = device_repository.get_map_by_uuids(
        session,
        Camera,
        {_as_uuid(item["camera"]["uuid"]) for item in sensors_payload if item.get("camera")},
    )
    lenses_by_uuid = device_repository.get_map_by_uuids(
        session,
        Lens,
        {_as_uuid(item["lens"]["uuid"]) for item in sensors_payload if item.get("lens")},
    )

    sensor_map: dict[int, int] = {}
    seen_device_keys: set[tuple[str, UUID]] = set()
    ensured_recorder_mics: set[tuple[int, int]] = set()
    ensured_camera_lenses: set[tuple[int, int]] = set()

    def _ensure_sensor_device_links(
        rec_id: int | None,
        mic_id: int | None,
        cam_id: int | None,
        ln_id: int | None,
    ) -> None:
        changed = False
        if rec_id is not None and mic_id is not None and (rec_id, mic_id) not in ensured_recorder_mics:
            link = device_repository.ensure_recorder_microphone(session, rec_id, mic_id)
            ensured_recorder_mics.add((rec_id, mic_id))
            if link in session.new:
                changed = True
        if cam_id is not None and ln_id is not None and (cam_id, ln_id) not in ensured_camera_lenses:
            link = device_repository.ensure_camera_lens(session, cam_id, ln_id)
            ensured_camera_lenses.add((cam_id, ln_id))
            if link in session.new:
                changed = True
        if changed:
            session.flush()

    for item in sensors_payload:
        sensor_uuid = _as_uuid(item["uuid"])
        existing_by_uuid = sensors_by_uuid.get(sensor_uuid)
        if existing_by_uuid is not None:
            _ensure_sensor_device_links(
                existing_by_uuid.recorder_id,
                existing_by_uuid.microphone_id,
                existing_by_uuid.camera_id,
                existing_by_uuid.lens_id,
            )
            result.skipped_counts.sensors += 1
            sensor_map[item["sensor_id"]] = existing_by_uuid.sensor_id
            continue

        recorder_id = _resolve_or_create_device(
            session, Recorder, "recorder_id", item.get("recorder"), recorders_by_uuid, seen_device_keys, result
        )
        microphone_id = _resolve_or_create_device(
            session, Microphone, "microphone_id", item.get("microphone"), mics_by_uuid, seen_device_keys, result
        )
        camera_id = _resolve_or_create_device(
            session, Camera, "camera_id", item.get("camera"), cameras_by_uuid, seen_device_keys, result
        )
        lens_id = _resolve_or_create_device(
            session, Lens, "lens_id", item.get("lens"), lenses_by_uuid, seen_device_keys, result
        )

        serial_number = (item.get("serial_number") or "").strip() or None

        # Match by device combination and serial number (blank matches blank).
        existing_by_combo = device_repository.find_sensor_by_device_combination(
            session,
            sensor_type=item["sensor_type"],
            recorder_id=recorder_id,
            microphone_id=microphone_id,
            camera_id=camera_id,
            lens_id=lens_id,
            serial_number=serial_number,
        )
        if existing_by_combo is not None:
            _ensure_sensor_device_links(
                existing_by_combo.recorder_id,
                existing_by_combo.microphone_id,
                existing_by_combo.camera_id,
                existing_by_combo.lens_id,
            )
            result.skipped_counts.sensors += 1
            sensor_map[item["sensor_id"]] = existing_by_combo.sensor_id
            continue

        _ensure_sensor_device_links(recorder_id, microphone_id, camera_id, lens_id)
        sensor = Sensor(
            uuid=sensor_uuid,
            name=item["name"],
            sensor_type=item["sensor_type"],
            recorder_id=recorder_id,
            microphone_id=microphone_id,
            camera_id=camera_id,
            lens_id=lens_id,
            description=item.get("description"),
            serial_number=serial_number,
        )
        session.add(sensor)
        session.flush()
        sensors_by_uuid[sensor_uuid] = sensor
        result.created_counts.sensors += 1
        sensor_map[item["sensor_id"]] = sensor.sensor_id
    return sensor_map


def _resolve_bundle_users(
    session: Session,
    users_payload: list[dict[str, Any]],
    current_user: User,
    result: DataImportSummary,
) -> dict[int, int]:
    emails = {
        (item.get("email") or "").strip()
        for item in users_payload
        if (item.get("email") or "").strip()
    }
    users_by_email = user_repository.get_groups_by_emails_ci(session, emails=emails)

    user_map: dict[int, int] = {}
    fallback_usernames: list[str] = []
    for item in users_payload:
        email = (item.get("email") or "").strip().casefold()
        matches = users_by_email.get(email, []) if email else []
        if len(matches) == 1:
            user_map[item["user_id"]] = matches[0].user_id
        else:
            user_map[item["user_id"]] = current_user.user_id
            fallback_usernames.append(str(item["username"]))

    if fallback_usernames:
        result.warnings.append(
            DataImportWarning(
                resource_type="user",
                identifier="",
                message=(
                    f"{len(fallback_usernames)} user(s) could not be uniquely matched by email; "
                    f"records attributed to the importing user: {', '.join(fallback_usernames)}."
                ),
            )
        )
    return user_map


def _resolve_bundle_sound_classifications(
    session: Session,
    sound_classifications_payload: list[dict[str, Any]],
    result: DataImportSummary,
) -> dict[int, int]:
    existing_by_key: dict[tuple[str | None, str | None], int] = {}
    for sc in sorted(
        taxon_repository.get_all_sound_classifications(session),
        key=lambda row: row.sound_id or 0,
    ):
        comp_k = sc.soundscape_component.strip().casefold() if isinstance(sc.soundscape_component, str) else None
        type_k = sc.sound_type.strip().casefold() if isinstance(sc.sound_type, str) else None
        existing_by_key.setdefault((comp_k, type_k), sc.sound_id)

    sound_map: dict[int, int] = {}
    seen_keys: set[tuple[str | None, str | None]] = set()
    for item in sound_classifications_payload:
        component = item.get("soundscape_component")
        sound_type = item.get("sound_type")
        comp_key = component.strip().casefold() if isinstance(component, str) else None
        type_key = sound_type.strip().casefold() if isinstance(sound_type, str) else None
        key = (comp_key, type_key)

        if key in existing_by_key:
            if key not in seen_keys:
                result.skipped_counts.sound_classifications += 1
                seen_keys.add(key)
            sound_map[item["sound_id"]] = existing_by_key[key]
            continue

        sc = SoundClassification(
            soundscape_component=component.strip() if isinstance(component, str) else None,
            sound_type=sound_type.strip() if isinstance(sound_type, str) else None,
        )
        session.add(sc)
        session.flush()
        existing_by_key[key] = sc.sound_id
        seen_keys.add(key)
        result.created_counts.sound_classifications += 1
        sound_map[item["sound_id"]] = sc.sound_id
    return sound_map


def _copy_bundle_media_file(
    extracted_root: Path,
    bundle_path: str,
    target_collection_id: int,
    payload: dict[str, Any],
    created_files: list[Path],
) -> tuple[Path, str]:
    source = extracted_root / _safe_bundle_member(bundle_path)
    if not source.is_file():
        raise HTTPException(status_code=400, detail=f"Bundle file is missing: {bundle_path}")

    filename = str(payload["filename"])
    directory = payload["directory"]

    if payload.get("media_type") == "audio":
        relative = logical_audio_media_path(target_collection_id, directory, filename)
    else:
        relative = logical_photo_media_path(target_collection_id, directory, filename)
    target = media_root() / relative
    if target.exists():
        path = Path(filename)
        filename = f"{path.stem}__{payload['uuid']}{path.suffix}"
        if payload.get("media_type") == "audio":
            relative = logical_audio_media_path(target_collection_id, directory, filename)
        else:
            relative = logical_photo_media_path(target_collection_id, directory, filename)
        target = media_root() / relative
    if target.exists():
        raise HTTPException(
            status_code=409,
            detail=f"Deterministic media target already exists for {payload['uuid']}",
        )

    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.link(source, target)
        created_files.append(target)
        return target, filename
    except FileExistsError as exc:
        raise HTTPException(
            status_code=409,
            detail=f"Deterministic media target already exists for {payload['uuid']}",
        ) from exc
    except OSError as exc:
        if exc.errno not in {errno.EXDEV, errno.EPERM, errno.EACCES, errno.ENOTSUP, errno.EMLINK}:
            raise

    ensure_available_storage(
        source.stat().st_size,
        path=target.parent,
        operation="collection bundle import",
    )
    part = target.with_name(f".{target.name}.{uuid4().hex}.part")
    try:
        shutil.copy2(source, part)
        try:
            os.link(part, target)
        except FileExistsError as exc:
            raise HTTPException(
                status_code=409,
                detail=f"Deterministic media target already exists for {payload['uuid']}",
            ) from exc
        except OSError as exc:
            if exc.errno not in {errno.EXDEV, errno.EPERM, errno.EACCES, errno.ENOTSUP, errno.EMLINK}:
                raise
            if target.exists():
                raise HTTPException(
                    status_code=409,
                    detail=f"Deterministic media target already exists for {payload['uuid']}",
                ) from exc
            part.replace(target)
        created_files.append(target)
    finally:
        part.unlink(missing_ok=True)
    return target, filename


def _ensure_media_collection_link(
    session: Session,
    *,
    media_id: int,
    collection_id: int,
    added_by: int,
) -> bool:
    existing = session.exec(
        select(MediaCollection).where(
            MediaCollection.media_id == media_id,
            MediaCollection.collection_id == collection_id,
        )
    ).first()
    if existing is not None:
        return False
    session.add(
        MediaCollection(
            media_id=media_id,
            collection_id=collection_id,
            added_by=added_by,
        )
    )
    session.flush()
    return True


def _as_datetime(value: datetime | str | None) -> datetime | None:
    if value is None or isinstance(value, datetime):
        return value
    return datetime.strptime(value, "%Y-%m-%d %H:%M:%S")


def _import_bundle_payloads(
    session: Session,
    *,
    project_id: int,
    current_user: User,
    manifest: dict[str, Any],
    collection_payload: dict[str, Any],
    sites_payload: list[dict[str, Any]],
    media_payload: list[dict[str, Any]],
    annotations_payload: list[dict[str, Any]],
    reviews_payload: list[dict[str, Any]],
    labels_payload: list[dict[str, Any]],
    taxa_payload: list[dict[str, Any]],
    sensors_payload: list[dict[str, Any]],
    users_payload: list[dict[str, Any]],
    sound_classifications_payload: list[dict[str, Any]],
    extracted_root: Path,
    cancellation_token: CancellationToken | None = None,
    created_files: list[Path] | None = None,
    commit: bool = True,
) -> DataImportSummary:
    result = DataImportSummary(
        project_id=project_id,
        collection_id=0,
        collection_uuid=str(collection_payload["uuid"]),
        bundle_manifest=manifest,
    )

    user_map = _resolve_bundle_users(session, users_payload, current_user, result)
    taxon_map = _resolve_bundle_taxa(session, taxa_payload, result)
    sensor_map = _resolve_bundle_sensors(session, sensors_payload, result)
    sound_map = _resolve_bundle_sound_classifications(session, sound_classifications_payload, result)

    def mapped_user(src_id: int | None) -> int:
        if src_id is None:
            return current_user.user_id
        return user_map.get(src_id, current_user.user_id)

    collection, collection_created = _resolve_or_create_collection(
        session,
        collection_payload,
        mapped_user(collection_payload.get("creator_id")),
    )
    result.collection_id = collection.collection_id
    if collection_created:
        result.created_counts.collections += 1
    else:
        result.skipped_counts.collections += 1
        result.warnings.append(
            DataImportWarning(
                resource_type="collection",
                identifier=str(collection.uuid),
                message=f"Collection '{collection.name}' already exists in this database; existing collection was reused.",
            )
        )
    if _link_collection_to_project(session, project_id, collection.collection_id):
        result.created_counts.project_links += 1
    else:
        result.skipped_counts.project_links += 1

    referenced_iucn_ids = {
        site_item[field]
        for site_item in sites_payload
        for field in ("realm_id", "biome_id", "functional_type_id")
        if site_item.get(field) is not None
    }
    valid_iucn_ids = (
        set(
            session.exec(
                select(IucnGet.iucn_get_id).where(IucnGet.iucn_get_id.in_(referenced_iucn_ids))
            ).all()
        )
        if referenced_iucn_ids
        else set()
    )
    missing_iucn: dict[tuple[str, int], int] = {}

    site_map: dict[str, int] = {}
    skipped_sites_existing = 0
    for site_item in sites_payload:
        if cancellation_token is not None:
            cancellation_token.raise_if_cancelled()
        site, created, linked = _resolve_or_create_site(
            session,
            site_item,
            mapped_user(site_item.get("creator_id")),
            project_id,
            collection.collection_id,
            valid_iucn_ids,
            missing_iucn,
        )
        site_map[str(site.uuid)] = site.site_id
        if created:
            result.created_counts.sites += 1
        else:
            result.skipped_counts.sites += 1
            skipped_sites_existing += 1
        if linked:
            result.created_counts.site_links += 1
        else:
            result.skipped_counts.site_links += 1
    for (field_name, identifier), count in sorted(missing_iucn.items()):
        result.warnings.append(
            DataImportWarning(
                resource_type="site",
                identifier="",
                message=f"Referenced {field_name}={identifier} does not exist in target instance; field imported as null for {count} site(s).",
            )
        )
    if skipped_sites_existing > 0:
        result.warnings.append(
            DataImportWarning(
                resource_type="site",
                identifier="",
                message=f"{skipped_sites_existing} site(s) already exist in this database and were skipped to prevent duplicate records.",
            )
        )

    license_map = device_repository.get_all_licenses_by_name_ci(session)
    missing_licenses: dict[str, int] = {}
    media_map: dict[str, int | None] = {}
    skipped_media_existing = 0
    for media_item in media_payload:
        if cancellation_token is not None:
            cancellation_token.raise_if_cancelled()
        media_uuid = str(media_item["uuid"])
        existing_by_uuid = session.exec(
            select(Media).where(Media.uuid == media_item["uuid"])
        ).first()
        if existing_by_uuid is not None:
            if existing_by_uuid.is_metadata != media_item["is_metadata"]:
                raise HTTPException(
                    status_code=409,
                    detail=f"Media UUID {media_uuid} already exists with different metadata mode",
                )
            if not media_item["is_metadata"]:
                existing_source = _resolve_media_source(session, existing_by_uuid)
                if _hash_file(existing_source) != media_item["bundle_sha256"]:
                    raise HTTPException(
                        status_code=409,
                        detail=f"Media UUID {media_uuid} already exists with different binary content",
                    )
            result.skipped_counts.media += 1
            skipped_media_existing += 1
            if not media_item["is_metadata"]:
                result.skipped_counts.media_files += 1
            if existing_by_uuid.media_type == "audio":
                result.skipped_counts.audio += 1
            else:
                result.skipped_counts.photos += 1
            if _ensure_media_collection_link(
                session,
                media_id=existing_by_uuid.media_id,
                collection_id=collection.collection_id,
                added_by=current_user.user_id,
            ):
                result.created_counts.media_links += 1
            else:
                result.skipped_counts.media_links += 1
            media_map[media_uuid] = existing_by_uuid.media_id
            continue

        audio_setting_id = None
        if media_item.get("audio_setting"):
            audio = media_item["audio_setting"]
            audio_setting = AudioSetting(
                recording_gain_db=audio.get("recording_gain_db"),
                sampling_rate_hz=audio["sampling_rate_hz"],
                bit_depth=audio.get("bit_depth"),
                channel_num=audio.get("channel_num"),
                duration_s=audio["duration_s"],
                file_metadata=audio.get("file_metadata"),
            )
            session.add(audio_setting)
            session.flush()
            audio_setting_id = audio_setting.audio_setting_id

        photo_setting_id = None
        if media_item.get("photo_setting"):
            photo = media_item["photo_setting"]
            photo_setting = PhotoSetting(
                exposure_ms=photo.get("exposure_ms"),
                aperture=photo.get("aperture"),
                iso=photo.get("iso"),
            )
            session.add(photo_setting)
            session.flush()
            photo_setting_id = photo_setting.photo_setting_id

        site_id = None
        if media_item.get("site_uuid"):
            site_id = site_map.get(str(media_item["site_uuid"]))
        sensor_id = (
            sensor_map.get(media_item["sensor_id"])
            if media_item.get("sensor_id") is not None
            else None
        )
        raw_license_name = media_item.get("license_name")
        trimmed_license = raw_license_name.strip() if isinstance(raw_license_name, str) else ""
        if trimmed_license:
            license_id = license_map.get(trimmed_license.casefold())
            if license_id is None:
                missing_licenses[trimmed_license] = missing_licenses.get(trimmed_license, 0) + 1
        else:
            license_id = None

        target_path = None
        final_filename = None
        if not media_item["is_metadata"]:
            if created_files is None:
                created_files = []
            target_path, final_filename = _copy_bundle_media_file(
                extracted_root,
                media_item["bundle_path"],
                collection.collection_id,
                media_item,
                created_files,
            )

        media = Media(
            uuid=media_item["uuid"],
            media_type=media_item["media_type"],
            is_metadata=media_item.get("is_metadata", False),
            directory=media_item.get("directory"),
            filename=final_filename,
            name=media_item.get("name"),
            medium=media_item.get("medium"),
            duty_cycle_recording=media_item.get("duty_cycle_recording"),
            duty_cycle_period=media_item.get("duty_cycle_period"),
            note=media_item.get("note"),
            date_time=_as_datetime(media_item.get("date_time")),
            size_b=media_item.get("size_b"),
            md5_hash=media_item.get("md5_hash"),
            doi=media_item.get("doi"),
            uploader_id=mapped_user(media_item.get("uploader_id")),
            creator_id=mapped_user(media_item.get("creator_id")),
            site_id=site_id,
            sensor_id=sensor_id,
            license_id=license_id,
            audio_setting_id=audio_setting_id,
            photo_setting_id=photo_setting_id,
            storage_collection_id=collection.collection_id if target_path is not None else None,
            creation_date=_as_datetime(media_item.get("creation_date")) or datetime.now(UTC).replace(tzinfo=None),
        )
        session.add(media)
        session.flush()
        _ensure_media_collection_link(
            session,
            media_id=media.media_id,
            collection_id=collection.collection_id,
            added_by=current_user.user_id,
        )
        if target_path is not None:
            preview_result = generate_media_previews(
                session,
                media=media,
                collection_id=collection.collection_id,
                source_path=target_path,
            )
            created_files.extend(preview_result.created_paths)
            result.created_counts.previews += preview_result.created_count
            for warning in preview_result.warnings:
                result.warnings.append(
                    DataImportWarning(
                        resource_type="preview",
                        identifier=media_uuid,
                        message=warning,
                    )
                )
        media_map[media_uuid] = media.media_id
        result.created_counts.media += 1
        result.created_counts.media_links += 1
        if not media.is_metadata:
            result.created_counts.media_files += 1
        if media.media_type == "audio":
            result.created_counts.audio += 1
        else:
            result.created_counts.photos += 1

    for missing_name, count in sorted(missing_licenses.items()):
        result.warnings.append(
            DataImportWarning(
                resource_type="media",
                identifier="",
                message=f"Referenced license '{missing_name}' does not exist in target instance; field imported as null for {count} media item(s).",
            )
        )
    if skipped_media_existing > 0:
        result.warnings.append(
            DataImportWarning(
                resource_type="media",
                identifier="",
                message=f"{skipped_media_existing} media item(s) already exist in this database and were skipped to prevent duplicate records.",
            )
        )

    annotation_map: dict[str, int] = {}
    skipped_annotations_existing = 0
    for annotation_item in annotations_payload:
        if cancellation_token is not None:
            cancellation_token.raise_if_cancelled()
        media_id = media_map.get(str(annotation_item.get("media_uuid")))
        if media_id is None:
            result.skipped_counts.annotations += 1
            result.warnings.append(
                DataImportWarning(
                    resource_type="annotation",
                    identifier=str(annotation_item.get("uuid")),
                    message="Target media was skipped; annotation not imported.",
                )
            )
            continue
        media = session.get(Media, media_id)
        if media is None:
            continue
        existing_annotation = session.exec(
            select(Annotation).where(Annotation.uuid == annotation_item["uuid"])
        ).first()
        if existing_annotation is not None:
            result.skipped_counts.annotations += 1
            annotation_map[str(annotation_item["uuid"])] = existing_annotation.annotation_id
            skipped_annotations_existing += 1
            continue
        mapped_sound_id = (
            sound_map.get(annotation_item["sound_id"])
            if annotation_item.get("sound_id") is not None
            else None
        )
        mapped_taxon_id = (
            taxon_map.get(annotation_item["taxon_id"])
            if annotation_item.get("taxon_id") is not None
            else None
        )
        annotation = Annotation(
            uuid=annotation_item["uuid"],
            sound_id=mapped_sound_id,
            object_type=annotation_item.get("object_type"),
            media_id=media_id,
            creator_id=mapped_user(annotation_item.get("creator_id")),
            taxon_id=mapped_taxon_id,
            creator_type=annotation_item.get("creator_type"),
            confidence=annotation_item.get("confidence"),
            min_x=annotation_item["min_x"],
            max_x=annotation_item["max_x"],
            min_y=annotation_item["min_y"],
            max_y=annotation_item["max_y"],
            uncertain=annotation_item.get("uncertain"),
            sound_distance_m=annotation_item.get("sound_distance_m"),
            distance_not_estimable=annotation_item.get("distance_not_estimable"),
            individual_num=annotation_item.get("individual_num", 1),
            animal_sound_type=annotation_item.get("animal_sound_type"),
            reference=bool(annotation_item.get("reference", False)),
            comments=annotation_item.get("comments"),
        )
        normalized = _normalize_annotation_fields(media.media_type, annotation.model_dump())
        annotation.sqlmodel_update(normalized)
        session.add(annotation)
        session.flush()
        annotation_map[str(annotation.uuid)] = annotation.annotation_id
        result.created_counts.annotations += 1

    if skipped_annotations_existing > 0:
        result.warnings.append(
            DataImportWarning(
                resource_type="annotation",
                identifier="",
                message=f"{skipped_annotations_existing} annotation(s) already exist in this database and were skipped to prevent duplicate records.",
            )
        )

    status_by_name = {
        status.name: status.annotation_review_status_id
        for status in session.exec(select(AnnotationReviewStatus)).all()
    }
    for review_item in reviews_payload:
        if cancellation_token is not None:
            cancellation_token.raise_if_cancelled()
        annotation_id = annotation_map.get(str(review_item.get("annotation_uuid")))
        if annotation_id is None:
            result.skipped_counts.reviews += 1
            continue
        status_id = status_by_name.get(review_item.get("status_name"))
        if status_id is None:
            result.skipped_counts.reviews += 1
            result.warnings.append(
                DataImportWarning(
                    resource_type="review",
                    identifier=str(review_item.get("annotation_uuid")),
                    message="Referenced review status does not exist; review skipped.",
                )
            )
            continue
        reviewer_id = mapped_user(review_item.get("reviewer_id"))
        existing_review = session.exec(
            select(AnnotationReview).where(
                AnnotationReview.annotation_id == annotation_id,
                AnnotationReview.reviewer_id == reviewer_id,
            )
        ).first()
        if existing_review is not None:
            result.skipped_counts.reviews += 1
            continue
        mapped_review_taxon_id = (
            taxon_map.get(review_item["taxon_id"])
            if review_item.get("taxon_id") is not None
            else None
        )
        review = AnnotationReview(
            annotation_id=annotation_id,
            reviewer_id=reviewer_id,
            annotation_review_status_id=status_id,
            taxon_id=mapped_review_taxon_id,
            note=review_item.get("note"),
        )
        session.add(review)
        session.flush()
        result.created_counts.reviews += 1

    for label_item in labels_payload:
        if cancellation_token is not None:
            cancellation_token.raise_if_cancelled()
        media_id = media_map.get(str(label_item.get("media_uuid")))
        label_name = (label_item.get("label_name") or "").strip()
        if media_id is None or not label_name:
            result.skipped_counts.label_links += 1
            continue
        label_user_id = mapped_user(label_item.get("user_id"))
        label = label_repository.get_public_by_name(session, label_name)
        if label is None:
            label = label_repository.get_by_creator_and_name(
                session,
                label_user_id,
                label_name,
            )
        if label is None:
            label = Label(name=label_name, creator_id=label_user_id)
            session.add(label)
            session.flush()
            result.created_counts.labels += 1
        else:
            result.skipped_counts.labels += 1
        existing_link = session.exec(
            select(LabelMedia).where(
                LabelMedia.media_id == media_id,
                LabelMedia.user_id == label_user_id,
                LabelMedia.label_id == label.label_id,
            )
        ).first()
        if existing_link is not None:
            result.skipped_counts.label_links += 1
            continue
        session.add(
            LabelMedia(
                media_id=media_id,
                user_id=label_user_id,
                label_id=label.label_id,
            )
        )
        session.flush()
        result.created_counts.label_links += 1

    if cancellation_token is not None:
        cancellation_token.raise_if_cancelled()
    if commit:
        session.commit()
    else:
        session.flush()
    return result


def import_collection_bundle_from_file_upload(
    session: Session,
    *,
    project_id: int,
    file_upload: FileUpload,
    uploader: User,
    batch_id: str,
    cancellation_token: CancellationToken | None = None,
    queue_id: int | None = None,
    defer_cleanup: bool = False,
) -> DataImportSummary:
    project = session.get(Project, project_id)
    if project is None:
        raise HTTPException(status_code=404, detail="Project not found")

    if not permission_service.is_admin(uploader):
        raise HTTPException(status_code=403, detail="Uploader no longer has administrator permission")

    if not file_upload.filename.lower().endswith(".zip"):
        raise HTTPException(status_code=400, detail="Offline import file must be a .zip bundle")

    zip_path = media_root() / file_upload.path
    if not zip_path.is_file():
        raise HTTPException(status_code=400, detail="Uploaded bundle file is missing")

    created_files: list[Path] = []
    try:
        if cancellation_token is not None:
            cancellation_token.raise_if_cancelled()
        archive = zipfile.ZipFile(zip_path)
    except zipfile.BadZipFile as exc:
        raise HTTPException(status_code=400, detail="Invalid offline bundle zip file") from exc

    extract_root = _offline_import_temp_dir(batch_id)
    if extract_root.exists():
        shutil.rmtree(extract_root)
    extract_root.mkdir(parents=True, exist_ok=True)
    committed = False

    try:
        with archive:
            manifest, checksums, signature_verified = _verify_bundle(archive, session=session)
            _extract_archive(archive, extract_root)

        collection_payload = _load_json_file(extract_root / "data" / "collection.json")
        sites_payload = _load_json_file(extract_root / "data" / "sites.json")
        media_payload = _load_json_file(extract_root / "data" / "media.json")
        annotations_payload = _load_json_file(extract_root / "data" / "annotations.json")
        reviews_payload = _load_json_file(extract_root / "data" / "reviews.json")
        labels_payload = _load_json_file(extract_root / "data" / "labels.json")
        taxa_payload = _load_json_file(extract_root / "data" / "taxa.json")
        sensors_payload = _load_json_file(extract_root / "data" / "sensors.json")
        users_payload = _load_json_file(extract_root / "data" / "users.json")
        sound_classifications_payload = _load_json_file(
            extract_root / "data" / "sound_classifications.json"
        )
        payloads = _validate_bundle_payloads(
            manifest=manifest,
            checksums=checksums,
            collection_payload=collection_payload,
            sites_payload=sites_payload,
            media_payload=media_payload,
            annotations_payload=annotations_payload,
            reviews_payload=reviews_payload,
            labels_payload=labels_payload,
            taxa_payload=taxa_payload,
            sensors_payload=sensors_payload,
            users_payload=users_payload,
            sound_classifications_payload=sound_classifications_payload,
        )

        result = _import_bundle_payloads(
            session,
            project_id=project_id,
            current_user=uploader,
            manifest=manifest,
            collection_payload=payloads["collection"],
            sites_payload=payloads["sites"],
            media_payload=payloads["media"],
            annotations_payload=payloads["annotations"],
            reviews_payload=payloads["reviews"],
            labels_payload=payloads["labels"],
            taxa_payload=payloads["taxa"],
            sensors_payload=payloads["sensors"],
            users_payload=payloads["users"],
            sound_classifications_payload=payloads["sound_classifications"],
            extracted_root=extract_root,
            cancellation_token=cancellation_token,
            created_files=created_files,
            commit=queue_id is None,
        )
        if queue_id is None:
            committed = True
        result.signature_verified = signature_verified
        if not signature_verified:
            if manifest.get("signature_algorithm") == SIGNATURE_ALGORITHM:
                result.warnings.append(
                    DataImportWarning(
                        resource_type="bundle",
                        identifier=str(manifest.get("collection_uuid", "")),
                        message="Bundle imported without signature verification because this server has no Federation secret configured.",
                    )
                )
            else:
                result.warnings.append(
                    DataImportWarning(
                        resource_type="bundle",
                        identifier=str(manifest.get("collection_uuid", "")),
                        message="Unsigned bundle imported. Data integrity verified via checksums.",
                    )
                )
        if queue_id is not None:
            queue = session.exec(
                select(Queue).where(Queue.queue_id == queue_id).with_for_update()
            ).first()
            if queue is None:
                raise RuntimeError("Queue not found")
            if queue.status == QueueStatus.ERROR and queue.error == TASK_CANCELLED_MESSAGE:
                if cancellation_token is not None:
                    cancellation_token.cancel()
                raise TaskCancelledError("Task cancellation requested")
            file_upload.status = 3
            file_upload.error = None
            file_upload.path = ""
            queue.status = QueueStatus.COMPLETED
            queue.completed = 1
            queue.total = 1
            queue.error = None
            queue.stop_time = datetime.now(UTC).replace(tzinfo=None)
            session.add(file_upload)
            session.add(queue)
            session.commit()
            committed = True
        if not defer_cleanup:
            cleanup_offline_import_artifacts(batch_id=batch_id, zip_path=zip_path)
        return result
    except Exception:
        if not committed:
            session.rollback()
            for target in reversed(created_files):
                target.unlink(missing_ok=True)
        raise
    finally:
        if not (defer_cleanup and committed) and extract_root.exists():
            try:
                shutil.rmtree(extract_root)
            except OSError:
                logger.warning("Failed to remove offline import temp directory: %s", extract_root, exc_info=True)
