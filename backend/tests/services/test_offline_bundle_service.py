import errno
import hashlib
import json
import stat
import tempfile
import uuid
import zipfile
from io import BytesIO
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest
from fastapi import HTTPException
from PIL import Image
from sqlmodel import Session, select

from app.core.config import settings
from app.enums import QueueStatus
from app.models import (
    Annotation,
    AnnotationReview,
    AnnotationReviewStatus,
    AudioSetting,
    Camera,
    CameraLens,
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
    RecorderMicrophone,
    Role,
    Sensor,
    Setting,
    Site,
    SiteCollection,
    SoundClassification,
    Taxon,
    User,
)
from app.schemas.data_import import DataImportSummary
from app.services import offline_bundle_service


def _write_media_file(collection_id: int, directory: int, filename: str, content: bytes) -> Path:
    target = Path(settings.MEDIA_ROOT) / "sounds" / str(collection_id) / str(directory)
    target.mkdir(parents=True, exist_ok=True)
    path = target / filename
    path.write_bytes(content)
    return path


def _seed_exportable_collection(db: Session) -> Collection:
    sound = SoundClassification(soundscape_component="Biophony", sound_type="Bird")
    review_status = AnnotationReviewStatus(name="approved")
    collection = Collection(name=f"Offline {uuid.uuid4().hex[:6]}", creator_id=1)
    site = Site(name=f"Site {uuid.uuid4().hex[:6]}", creator_id=1, longitude=1.2, latitude=3.4)
    db.add(sound)
    db.add(review_status)
    db.add(collection)
    db.add(site)
    db.flush()
    db.add(SiteCollection(site_id=site.site_id, collection_id=collection.collection_id))

    content = b"offline-bundle-audio"
    _write_media_file(collection.collection_id, 7, "clip.wav", content)
    audio_setting = AudioSetting(sampling_rate_hz=48000, duration_s=2.5, channel_num=1)
    db.add(audio_setting)
    db.flush()
    media = Media(
        media_type="audio",
        directory=7,
        filename="clip.wav",
        name="clip.wav",
        size_b=len(content),
        md5_hash=hashlib.md5(content).hexdigest(),
        uploader_id=1,
        creator_id=1,
        site_id=site.site_id,
        audio_setting_id=audio_setting.audio_setting_id,
    )
    db.add(media)
    db.flush()
    db.add(MediaCollection(media_id=media.media_id, collection_id=collection.collection_id, added_by=1))

    annotation = Annotation(
        media_id=media.media_id,
        creator_id=1,
        sound_id=sound.sound_id,
        min_x=0.0,
        max_x=1.0,
        min_y=0.0,
        max_y=1000.0,
        reference=False,
    )
    db.add(annotation)
    db.flush()
    db.add(
        AnnotationReview(
            annotation_id=annotation.annotation_id,
            reviewer_id=1,
            annotation_review_status_id=review_status.annotation_review_status_id,
            note="looks good",
        )
    )
    label = Label(name="checked", creator_id=1)
    db.add(label)
    db.flush()
    db.add(LabelMedia(media_id=media.media_id, user_id=1, label_id=label.label_id))
    db.commit()
    db.refresh(collection)
    return collection


def _build_bundle_bytes(
    *,
    sound_id: int,
    review_status_name: str,
    collection_uuid: str | None = None,
    collection_creator_id: int = 1,
    site_creator_id: int = 1,
    media_uploader_id: int = 1,
    media_creator_id: int = 1,
    annotation_creator_id: int = 1,
    reviewer_id: int = 1,
    sensor_id: int | None = None,
    license_name: str | None = None,
    taxon_id: int | None = None,
    review_taxon_id: int | None = None,
    realm_id: int | None = None,
    biome_id: int | None = None,
    functional_type_id: int | None = None,
    sound_component: str | None = "Biophony",
    sound_type: str | None = "Bird",
    taxa: list[dict] | None = None,
    sensors: list[dict] | None = None,
    users: list[dict] | None = None,
    sound_classifications: list[dict] | None = None,
    label_assignments: list[tuple[int, str]] | None = None,
    federation_secret: str = "",
) -> bytes:
    collection_uuid = collection_uuid or str(uuid.uuid4())
    site_uuid = str(uuid.uuid4())
    media_uuid = str(uuid.uuid4())
    annotation_uuid = str(uuid.uuid4())
    media_bytes = b"field-audio"
    media_md5 = hashlib.md5(media_bytes).hexdigest()
    media_sha256 = hashlib.sha256(media_bytes).hexdigest()
    media_bundle_path = f"media/sounds/{media_uuid}/clip.wav"
    resolved_labels = label_assignments if label_assignments is not None else [(1, "checked")]
    labels = [
        {"media_uuid": media_uuid, "user_id": user_id, "label_name": label_name}
        for user_id, label_name in resolved_labels
    ]

    if taxa is None:
        resolved_taxon_ids = []
        for tid in (taxon_id, review_taxon_id):
            if tid is not None and tid not in resolved_taxon_ids:
                resolved_taxon_ids.append(tid)
        taxa = [
            {
                "taxon_id": tid,
                "col_species_id": f"COL-SP-{tid}",
                "cached_scientific_name": f"Taxon {tid}",
                "taxonomy_source": "CatalogueOfLife-XR",
            }
            for tid in resolved_taxon_ids
        ]

    if sensors is None:
        if sensor_id is not None:
            sensors = [
                {
                    "sensor_id": sensor_id,
                    "uuid": str(uuid.uuid4()),
                    "name": f"Sensor {sensor_id}",
                    "sensor_type": "audio",
                    "recorder": {
                        "uuid": str(uuid.uuid4()),
                        "name": "Recorder",
                        "version": "1.0",
                        "brand": "Acme",
                    },
                    "microphone": {
                        "uuid": str(uuid.uuid4()),
                        "name": "Microphone",
                        "sensitivity": -38,
                    },
                    "camera": None,
                    "lens": None,
                }
            ]
        else:
            sensors = []

    if users is None:
        seen_user_ids: list[int] = []
        for uid in (
            [collection_creator_id, site_creator_id, media_uploader_id, media_creator_id, annotation_creator_id, reviewer_id]
            + [uid for uid, _ in resolved_labels]
        ):
            if uid not in seen_user_ids:
                seen_user_ids.append(uid)
        users = [
            {
                "user_id": uid,
                "username": "admin" if uid == 1 else f"user-{uid}",
                "email": settings.FIRST_SUPERUSER if uid == 1 else f"missing-{uid}@example.invalid",
            }
            for uid in seen_user_ids
        ]

    if sound_classifications is None:
        sound_classifications = [
            {
                "sound_id": sound_id,
                "soundscape_component": sound_component,
                "sound_type": sound_type,
            }
        ]

    files = {
        "data/collection.json": json.dumps(
            {
                "uuid": collection_uuid,
                "name": "Imported Collection",
                "public_access": False,
                "public_tags": False,
                "creator_id": collection_creator_id,
            },
            separators=(",", ":"),
        ).encode("utf-8"),
        "data/sites.json": json.dumps(
            [
                {
                    "uuid": site_uuid,
                    "name": "Imported Site",
                    "longitude": 12.3,
                    "latitude": 45.6,
                    "realm_id": realm_id,
                    "biome_id": biome_id,
                    "functional_type_id": functional_type_id,
                    "creator_id": site_creator_id,
                }
            ],
            separators=(",", ":"),
        ).encode("utf-8"),
        "data/media.json": json.dumps(
            [
                {
                    "uuid": media_uuid,
                    "media_type": "audio",
                    "is_metadata": False,
                    "directory": 7,
                    "filename": "clip.wav",
                    "name": "clip.wav",
                    "size_b": len(media_bytes),
                    "md5_hash": media_md5,
                    "uploader_id": media_uploader_id,
                    "creator_id": media_creator_id,
                    "site_uuid": site_uuid,
                    "license_name": license_name,
                    "sensor_id": sensor_id,
                    "audio_setting": {
                        "sampling_rate_hz": 44100,
                        "duration_s": 1.5,
                        "channel_num": 1,
                    },
                    "bundle_path": media_bundle_path,
                    "bundle_sha256": media_sha256,
                }
            ],
            separators=(",", ":"),
        ).encode("utf-8"),
        "data/annotations.json": json.dumps(
            [
                {
                    "uuid": annotation_uuid,
                    "media_uuid": media_uuid,
                    "sound_id": sound_id,
                    "creator_id": annotation_creator_id,
                    "taxon_id": taxon_id,
                    "min_x": 0.0,
                    "max_x": 1.0,
                    "min_y": 0.0,
                    "max_y": 1000.0,
                }
            ],
            separators=(",", ":"),
        ).encode("utf-8"),
        "data/reviews.json": json.dumps(
            [
                {
                    "annotation_uuid": annotation_uuid,
                    "reviewer_id": reviewer_id,
                    "status_name": review_status_name,
                    "taxon_id": review_taxon_id,
                    "note": "approved",
                }
            ],
            separators=(",", ":"),
        ).encode("utf-8"),
        "data/labels.json": json.dumps(
            labels,
            separators=(",", ":"),
        ).encode("utf-8"),
        "data/taxa.json": json.dumps(taxa, separators=(",", ":")).encode("utf-8"),
        "data/sensors.json": json.dumps(sensors, separators=(",", ":")).encode("utf-8"),
        "data/users.json": json.dumps(users, separators=(",", ":")).encode("utf-8"),
        "data/sound_classifications.json": json.dumps(
            sound_classifications, separators=(",", ":")
        ).encode("utf-8"),
        media_bundle_path: media_bytes,
    }
    checksums = {path: hashlib.sha256(content).hexdigest() for path, content in files.items()}
    manifest = {
        "schema": offline_bundle_service.BUNDLE_SCHEMA,
        "exported_at": "2026-05-17 12:00:00",
        "collection_id": 999,
        "collection_uuid": collection_uuid,
        "includes_media": True,
        "hash_algorithm": "sha256",
        "signature_algorithm": offline_bundle_service.SIGNATURE_ALGORITHM,
        "counts": {
            "sites": 1,
            "media": 1,
            "audio": 1,
            "photos": 0,
            "media_files": 1,
            "annotations": 1,
            "reviews": 1,
            "labels": len(labels),
            "taxa": len(taxa),
            "sensors": len(sensors),
            "users": len(users),
            "sound_classifications": len(sound_classifications),
        },
        "warnings": [],
    }
    signature = offline_bundle_service._compute_signature(manifest, checksums, secret=federation_secret)

    stream = BytesIO()
    with zipfile.ZipFile(stream, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path, content in files.items():
            archive.writestr(path, content)
        archive.writestr("checksums.json", json.dumps(checksums, separators=(",", ":")).encode("utf-8"))
        archive.writestr("manifest.json", json.dumps(manifest, separators=(",", ":")).encode("utf-8"))
        archive.writestr("manifest.sig", signature.encode("utf-8"))
    return stream.getvalue()


def _seed_import_context(db: Session) -> tuple[SoundClassification, AnnotationReviewStatus, Project, User]:
    sound = SoundClassification(soundscape_component="Biophony", sound_type="Bird")
    status = AnnotationReviewStatus(name=f"approved-{uuid.uuid4().hex[:6]}")
    project = Project(
        name=f"Project {uuid.uuid4().hex[:6]}",
        url=f"https://{uuid.uuid4().hex[:6]}.example",
        creator_id=1,
    )
    db.add(sound)
    db.add(status)
    db.add(project)
    db.commit()
    db.refresh(project)
    uploader = db.get(User, 1)
    assert uploader is not None
    return sound, status, project, uploader


def _import_bundle_bytes(
    db: Session,
    *,
    project: Project,
    uploader: User,
    bundle_bytes: bytes,
) -> DataImportSummary:
    batch_id = uuid.uuid4()
    relative_bundle_path = Path("tmp") / "pending" / str(uploader.user_id) / f"{batch_id}.zip"
    bundle_path = Path(settings.MEDIA_ROOT) / relative_bundle_path
    bundle_path.parent.mkdir(parents=True, exist_ok=True)
    bundle_path.write_bytes(bundle_bytes)
    file_upload = FileUpload(
        batch_id=batch_id,
        path=relative_bundle_path.as_posix(),
        filename="bundle.zip",
        name="bundle.zip",
        directory=1,
        uploader_id=uploader.user_id,
        status=1,
    )
    db.add(file_upload)
    db.commit()
    db.refresh(file_upload)
    return offline_bundle_service.import_collection_bundle_from_file_upload(
        db,
        project_id=project.project_id,
        file_upload=file_upload,
        uploader=uploader,
        batch_id=str(batch_id),
    )


def _create_user(db: Session, *, role_id: int) -> User:
    user = User(
        username=f"bundle-{uuid.uuid4().hex[:8]}",
        name="Bundle User",
        email=f"bundle-{uuid.uuid4().hex[:8]}@example.com",
        password="test-password",
        role_id=role_id,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _photo_bytes() -> bytes:
    stream = BytesIO()
    Image.new("RGB", (8, 6), color=(20, 80, 140)).save(stream, format="PNG")
    return stream.getvalue()


def _build_media_only_bundle(
    media_specs: list[dict],
    *,
    collection_uuid: str | None = None,
    federation_secret: str = "",
) -> bytes:
    collection_uuid = collection_uuid or str(uuid.uuid4())
    files: dict[str, bytes] = {
        "data/collection.json": json.dumps(
            {
                "uuid": collection_uuid,
                "name": "Media Bundle",
                "public_access": False,
                "public_tags": False,
                "creator_id": 1,
            },
            separators=(",", ":"),
        ).encode(),
        "data/sites.json": b"[]",
        "data/annotations.json": b"[]",
        "data/reviews.json": b"[]",
        "data/labels.json": b"[]",
        "data/taxa.json": b"[]",
        "data/sensors.json": b"[]",
        "data/users.json": json.dumps(
            [{"user_id": 1, "username": "admin", "email": settings.FIRST_SUPERUSER}],
            separators=(",", ":"),
        ).encode(),
        "data/sound_classifications.json": b"[]",
    }
    media_payload = []
    for spec in media_specs:
        media_uuid = str(spec.get("uuid") or uuid.uuid4())
        media_type = spec["media_type"]
        is_metadata = spec.get("is_metadata", False)
        filename = spec.get("filename")
        content = spec.get("content")
        if not is_metadata:
            assert filename is not None
            assert content is not None
            media_root_name = "sounds" if media_type == "audio" else "images"
            bundle_path = f"media/{media_root_name}/{media_uuid}/{filename}"
        else:
            bundle_path = None
        item = {
            "uuid": media_uuid,
            "media_type": media_type,
            "is_metadata": is_metadata,
            "directory": None if is_metadata else spec.get("directory", 5),
            "filename": filename,
            "name": spec.get("name", filename or f"metadata-{media_uuid}"),
            "size_b": None if is_metadata else len(content),
            "md5_hash": None if is_metadata else hashlib.md5(content).hexdigest(),
            "uploader_id": 1,
            "creator_id": 1,
            "audio_setting": (
                {"sampling_rate_hz": 44100, "duration_s": 1.0, "channel_num": 1}
                if media_type == "audio"
                else None
            ),
            "photo_setting": (
                {"exposure_ms": 5.0, "aperture": 2.8, "iso": 100}
                if media_type == "photo"
                else None
            ),
            "bundle_path": bundle_path,
            "bundle_sha256": None if is_metadata else hashlib.sha256(content).hexdigest(),
        }
        media_payload.append(item)
        if bundle_path is not None:
            files[bundle_path] = content
    files["data/media.json"] = json.dumps(media_payload, separators=(",", ":")).encode()

    checksums = {path: hashlib.sha256(content).hexdigest() for path, content in files.items()}
    audio_count = sum(spec["media_type"] == "audio" for spec in media_specs)
    photo_count = sum(spec["media_type"] == "photo" for spec in media_specs)
    manifest = {
        "schema": offline_bundle_service.BUNDLE_SCHEMA,
        "exported_at": "2026-07-23 12:00:00",
        "collection_id": 999,
        "collection_uuid": collection_uuid,
        "includes_media": True,
        "hash_algorithm": "sha256",
        "signature_algorithm": offline_bundle_service.SIGNATURE_ALGORITHM,
        "counts": {
            "sites": 0,
            "media": len(media_specs),
            "audio": audio_count,
            "photos": photo_count,
            "media_files": sum(not spec.get("is_metadata", False) for spec in media_specs),
            "annotations": 0,
            "reviews": 0,
            "labels": 0,
            "taxa": 0,
            "sensors": 0,
            "users": 1,
            "sound_classifications": 0,
        },
        "warnings": [],
    }
    stream = BytesIO()
    with zipfile.ZipFile(stream, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path, content in files.items():
            archive.writestr(path, content)
        archive.writestr("checksums.json", json.dumps(checksums, separators=(",", ":")))
        archive.writestr("manifest.json", json.dumps(manifest, separators=(",", ":")))
        archive.writestr(
            "manifest.sig",
            offline_bundle_service._compute_signature(manifest, checksums, secret=federation_secret),
        )
    return stream.getvalue()


def _create_import_upload(
    db: Session,
    *,
    uploader: User,
    filename: str,
    content: bytes,
) -> FileUpload:
    relative_path = Path("tmp") / "pending" / str(uploader.user_id) / filename
    bundle_path = Path(settings.MEDIA_ROOT) / relative_path
    bundle_path.parent.mkdir(parents=True, exist_ok=True)
    bundle_path.write_bytes(content)
    upload = FileUpload(
        batch_id=uuid.uuid4(),
        path=relative_path.as_posix(),
        filename=filename,
        name=filename,
        directory=1,
        uploader_id=uploader.user_id,
        status=1,
    )
    db.add(upload)
    db.commit()
    db.refresh(upload)
    return upload


def _rewrite_bundle(
    content: bytes,
    *,
    manifest_update=None,
    checksums_update=None,
) -> bytes:
    with zipfile.ZipFile(BytesIO(content)) as source:
        files = {
            name: source.read(name)
            for name in source.namelist()
            if name not in {"manifest.json", "checksums.json", "manifest.sig"}
        }
        manifest = json.loads(source.read("manifest.json"))
        checksums = json.loads(source.read("checksums.json"))
    if manifest_update:
        manifest_update(manifest)
    if checksums_update:
        checksums_update(checksums)
    stream = BytesIO()
    with zipfile.ZipFile(stream, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for name, payload in files.items():
            archive.writestr(name, payload)
        archive.writestr("manifest.json", json.dumps(manifest, separators=(",", ":")))
        archive.writestr("checksums.json", json.dumps(checksums, separators=(",", ":")))
        archive.writestr(
            "manifest.sig",
            offline_bundle_service._compute_signature(manifest, checksums),
        )
    return stream.getvalue()


def test_export_collection_bundle_missing_collection(db: Session) -> None:
    with pytest.raises(HTTPException) as exc_info:
        offline_bundle_service.export_collection_bundle(
            db,
            999999,
            output_path=Path("/tmp/missing-collection.zip"),
        )
    assert exc_info.value.status_code == 404


def test_verify_bundle_rejects_suspicious_compression_ratio(tmp_path: Path) -> None:
    path = tmp_path / "ratio.zip"
    with zipfile.ZipFile(path, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("large.txt", b"0" * 1024 * 1024)

    with zipfile.ZipFile(path) as archive, pytest.raises(HTTPException, match="compression ratio"):
        offline_bundle_service._verify_bundle(archive)


def test_verify_bundle_rejects_symbolic_link(tmp_path: Path) -> None:
    path = tmp_path / "symlink.zip"
    info = zipfile.ZipInfo("link")
    info.create_system = 3
    info.external_attr = (stat.S_IFLNK | 0o777) << 16
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr(info, "target")

    with zipfile.ZipFile(path) as archive, pytest.raises(HTTPException, match="Symbolic link"):
        offline_bundle_service._verify_bundle(archive)


def test_verify_bundle_rejects_duplicate_members(tmp_path: Path) -> None:
    path = tmp_path / "duplicate.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("manifest.json", b"{}")
        with pytest.warns(UserWarning, match="Duplicate name"):
            archive.writestr("manifest.json", b"{}")

    with zipfile.ZipFile(path) as archive, pytest.raises(HTTPException, match="duplicate"):
        offline_bundle_service._verify_bundle(archive)


def test_verify_bundle_rejects_unsupported_schema(tmp_path: Path) -> None:
    content = _rewrite_bundle(
        _build_media_only_bundle(
            [{"media_type": "photo", "filename": "image.png", "content": _photo_bytes()}]
        ),
        manifest_update=lambda manifest: manifest.update(schema="unsupported-bundle"),
    )
    path = tmp_path / "old-schema.zip"
    path.write_bytes(content)

    with zipfile.ZipFile(path) as archive, pytest.raises(HTTPException, match="manifest"):
        offline_bundle_service._verify_bundle(archive)


def test_verify_bundle_rejects_incomplete_checksum_coverage(tmp_path: Path) -> None:
    content = _rewrite_bundle(
        _build_media_only_bundle(
            [{"media_type": "photo", "filename": "image.png", "content": _photo_bytes()}]
        ),
        checksums_update=lambda checksums: checksums.pop("data/media.json"),
    )
    path = tmp_path / "checksums.zip"
    path.write_bytes(content)

    with zipfile.ZipFile(path) as archive, pytest.raises(HTTPException, match="checksum list"):
        offline_bundle_service._verify_bundle(archive)


def test_bundle_json_helpers_reject_invalid_inputs(tmp_path: Path) -> None:
    assert offline_bundle_service._json_default(uuid.uuid4())
    with pytest.raises(TypeError):
        offline_bundle_service._json_default(object())
    with pytest.raises(HTTPException, match="Unsafe bundle path"):
        offline_bundle_service._safe_bundle_member("../outside")
    assert offline_bundle_service._is_uuid("not-a-uuid") is False

    with pytest.raises(HTTPException, match="unsupported type"):
        offline_bundle_service._resolve_media_source(
            MagicMock(),
            Media(media_type="video", uploader_id=1, creator_id=1),
        )
    with pytest.raises(HTTPException, match="no storage path"):
        offline_bundle_service._resolve_media_source(
            MagicMock(),
            Media(media_type="audio", uploader_id=1, creator_id=1),
        )

    missing = tmp_path / "missing.json"
    with pytest.raises(HTTPException, match="Missing required"):
        offline_bundle_service._load_json_file(missing)
    invalid = tmp_path / "invalid.json"
    invalid.write_text("{")
    with pytest.raises(HTTPException, match="Invalid JSON"):
        offline_bundle_service._load_json_file(invalid)

    archive_path = tmp_path / "json.zip"
    with zipfile.ZipFile(archive_path, "w") as archive:
        archive.writestr("invalid.json", b"{")
    with zipfile.ZipFile(archive_path) as archive:
        with pytest.raises(HTTPException, match="Missing required"):
            offline_bundle_service._load_json(archive, "missing.json")
        with pytest.raises(HTTPException, match="Invalid JSON"):
            offline_bundle_service._load_json(archive, "invalid.json")
        with pytest.raises(HTTPException, match="Missing bundle payload"):
            offline_bundle_service._hash_archive_member(archive, "missing.bin")


def test_verify_bundle_rejects_missing_signature_and_bad_integrity(tmp_path: Path) -> None:
    secret = "test-secret"
    content = _build_media_only_bundle(
        [{"media_type": "photo", "filename": "image.png", "content": _photo_bytes()}],
        federation_secret=secret,
    )
    with zipfile.ZipFile(BytesIO(content)) as source:
        members = {
            name: source.read(name)
            for name in source.namelist()
            if name != "manifest.sig"
        }
    missing_signature = tmp_path / "missing-signature.zip"
    with zipfile.ZipFile(missing_signature, "w") as archive:
        for name, payload in members.items():
            archive.writestr(name, payload)
    with zipfile.ZipFile(missing_signature) as archive, pytest.raises(
        HTTPException, match="manifest.sig"
    ):
        offline_bundle_service._verify_bundle(archive, federation_secret=secret)

    bad_signature = tmp_path / "bad-signature.zip"
    with zipfile.ZipFile(BytesIO(content)) as source, zipfile.ZipFile(bad_signature, "w") as archive:
        for name in source.namelist():
            archive.writestr(name, b"0" * 64 if name == "manifest.sig" else source.read(name))
    with zipfile.ZipFile(bad_signature) as archive, pytest.raises(
        HTTPException, match="signature verification"
    ):
        offline_bundle_service._verify_bundle(archive, federation_secret=secret)

    bad_checksum = tmp_path / "bad-checksum.zip"
    with zipfile.ZipFile(BytesIO(content)) as source, zipfile.ZipFile(bad_checksum, "w") as archive:
        for name in source.namelist():
            payload = source.read(name)
            if name.startswith("media/"):
                payload += b"changed"
            archive.writestr(name, payload)
    with zipfile.ZipFile(bad_checksum) as archive, pytest.raises(
        HTTPException, match="Checksum mismatch"
    ):
        offline_bundle_service._verify_bundle(archive, federation_secret=secret)


def test_verify_bundle_with_matching_federation_secret() -> None:
    secret = "cluster-secret-42"
    content = _build_media_only_bundle(
        [{"media_type": "photo", "filename": "image.png", "content": _photo_bytes()}],
        federation_secret=secret,
    )
    with zipfile.ZipFile(BytesIO(content)) as archive:
        manifest, checksums, verified = offline_bundle_service._verify_bundle(
            archive, federation_secret=secret
        )
    assert verified is True
    assert manifest["signature_algorithm"] == "hmac-sha256"


def test_verify_bundle_graceful_degradation_without_secret() -> None:
    secret = "cluster-secret-42"
    content = _build_media_only_bundle(
        [{"media_type": "photo", "filename": "image.png", "content": _photo_bytes()}],
        federation_secret=secret,
    )
    with zipfile.ZipFile(BytesIO(content)) as archive:
        manifest, checksums, verified = offline_bundle_service._verify_bundle(
            archive, federation_secret=None
        )
    assert verified is False


def test_verify_bundle_mismatched_secret_error_message() -> None:
    content = _build_media_only_bundle(
        [{"media_type": "photo", "filename": "image.png", "content": _photo_bytes()}],
        federation_secret="secret-origin",
    )
    with zipfile.ZipFile(BytesIO(content)) as archive:
        with pytest.raises(HTTPException) as exc_info:
            offline_bundle_service._verify_bundle(archive, federation_secret="secret-target")
    assert exc_info.value.status_code == 400
    assert "Federation secret" in exc_info.value.detail
    assert "Settings > Server" in exc_info.value.detail


def test_export_and_import_with_database_federation_setting(tmp_path: Path, db: Session) -> None:
    setting = Setting(name="network_federation_secret", value="shared-node-key", group="server")
    db.add(setting)
    db.commit()

    collection = _seed_exportable_collection(db)
    output_path = tmp_path / f"export-{collection.collection_id}.zip"
    offline_bundle_service.export_collection_bundle(
        db,
        collection.collection_id,
        output_path=output_path,
    )

    # Verify bundle directly using DB session
    with zipfile.ZipFile(output_path) as archive:
        manifest_data = json.loads(archive.read("manifest.json"))
        assert manifest_data["signature_algorithm"] == "hmac-sha256"
        _, _, verified = offline_bundle_service._verify_bundle(archive, session=db)
    assert verified is True

    # When federation secret is removed from DB, it should degrade gracefully
    db.delete(setting)
    db.commit()
    with zipfile.ZipFile(output_path) as archive:
        _, _, unverified = offline_bundle_service._verify_bundle(archive, session=db)
    assert unverified is False

    # When federation secret differs in DB, it should raise 400
    mismatched = Setting(name="network_federation_secret", value="different-node-key", group="server")
    db.add(mismatched)
    db.commit()
    with zipfile.ZipFile(output_path) as archive:
        with pytest.raises(HTTPException) as exc_info:
            offline_bundle_service._verify_bundle(archive, session=db)
    assert exc_info.value.status_code == 400
    assert "Federation secret" in exc_info.value.detail

    db.delete(mismatched)
    db.commit()


def test_verify_bundle_rejects_unsafe_member_and_invalid_checksums(
    tmp_path: Path,
) -> None:
    unsafe = tmp_path / "unsafe.zip"
    with zipfile.ZipFile(unsafe, "w") as archive:
        archive.writestr("scripts/run.sh", b"echo")
    with zipfile.ZipFile(unsafe) as archive, pytest.raises(HTTPException, match="unsafe_archive"):
        offline_bundle_service._verify_bundle(archive)

    content = _rewrite_bundle(
        _build_media_only_bundle(
            [{"media_type": "photo", "filename": "image.png", "content": _photo_bytes()}]
        ),
        checksums_update=lambda checksums: checksums.update({"data/media.json": "bad"}),
    )
    invalid = tmp_path / "invalid-checksums.zip"
    invalid.write_bytes(content)
    with zipfile.ZipFile(invalid) as archive, pytest.raises(
        HTTPException, match="Invalid offline bundle checksums"
    ):
        offline_bundle_service._verify_bundle(archive)


def test_validate_bundle_payloads_rejects_manifest_and_media_mismatches() -> None:
    content = _build_media_only_bundle(
        [{"media_type": "photo", "filename": "image.png", "content": _photo_bytes()}]
    )
    with zipfile.ZipFile(BytesIO(content)) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        checksums = json.loads(archive.read("checksums.json"))
        collection = json.loads(archive.read("data/collection.json"))
        media = json.loads(archive.read("data/media.json"))
        users = json.loads(archive.read("data/users.json"))

    arguments = {
        "manifest": manifest,
        "checksums": checksums,
        "collection_payload": collection,
        "sites_payload": [],
        "media_payload": media,
        "annotations_payload": [],
        "reviews_payload": [],
        "labels_payload": [],
        "taxa_payload": [],
        "sensors_payload": [],
        "users_payload": users,
        "sound_classifications_payload": [],
    }
    with pytest.raises(HTTPException, match="Collection UUID"):
        offline_bundle_service._validate_bundle_payloads(
            **{**arguments, "collection_payload": {**collection, "uuid": str(uuid.uuid4())}}
        )
    with pytest.raises(HTTPException, match="item counts"):
        offline_bundle_service._validate_bundle_payloads(
            **{**arguments, "manifest": {**manifest, "counts": {**manifest["counts"], "photos": 2}}}
        )
    with pytest.raises(HTTPException, match="media files"):
        offline_bundle_service._validate_bundle_payloads(
            **{
                **arguments,
                "checksums": {
                    **checksums,
                    f"media/images/{uuid.uuid4()}/extra.png": "0" * 64,
                },
            }
        )
    with pytest.raises(HTTPException, match="Media checksum"):
        offline_bundle_service._validate_bundle_payloads(
            **{
                **arguments,
                "media_payload": [{**media[0], "bundle_sha256": "0" * 64}],
            }
        )
    with pytest.raises(HTTPException, match="Invalid offline bundle data"):
        offline_bundle_service._validate_bundle_payloads(
            **{
                **arguments,
                "media_payload": [{**media[0], "media_type": "video"}],
            }
        )


def test_extract_archive_requires_reserved_disk_space(tmp_path: Path, monkeypatch) -> None:
    path = tmp_path / "bundle.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("media/sounds/00000000-0000-0000-0000-000000000001/a.wav", b"x" * 1000)
    monkeypatch.setattr(settings, "STORAGE_MIN_FREE_PERCENT", 5.0)
    disk_usage = SimpleNamespace(total=10_000, free=1_499)
    monkeypatch.setattr("app.services.storage_service.shutil.disk_usage", lambda _path: disk_usage)

    with zipfile.ZipFile(path) as archive, pytest.raises(HTTPException) as exc_info:
        offline_bundle_service._extract_archive(archive, tmp_path)

    assert exc_info.value.status_code == 507


def test_export_collection_bundle_includes_media(tmp_path: Path, db: Session) -> None:
    collection = _seed_exportable_collection(db)
    output_path = tmp_path / f"collection-{collection.collection_id}-export.zip"

    result = offline_bundle_service.export_collection_bundle(
        db,
        collection.collection_id,
        output_path=output_path,
    )

    assert Path(result["output_path"]) == output_path
    assert output_path.exists()

    with zipfile.ZipFile(output_path) as archive:
        names = set(archive.namelist())
        assert "manifest.json" in names
        assert "checksums.json" in names
        assert "manifest.sig" in names
        assert "data/collection.json" in names
        assert "data/sites.json" in names
        assert "data/media.json" in names
        assert "data/annotations.json" in names
        assert "data/reviews.json" in names
        assert "data/labels.json" in names
        assert "data/taxa.json" in names
        assert "data/sensors.json" in names
        assert "data/users.json" in names
        assert "data/sound_classifications.json" in names
        assert any(name.startswith("media/") for name in names)
        manifest = json.loads(archive.read("manifest.json"))
        assert manifest["includes_media"] is True


def test_export_collection_bundle_includes_public_and_private_label_assignments(tmp_path: Path, db: Session) -> None:
    collection = _seed_exportable_collection(db)
    media = db.exec(
        select(Media)
        .join(MediaCollection, MediaCollection.media_id == Media.media_id)
        .where(MediaCollection.collection_id == collection.collection_id)
    ).one()
    public_label = Label(name=f"Public {uuid.uuid4().hex[:6]}", creator_id=1, type="public")
    db.add(public_label)
    db.flush()
    db.add(LabelMedia(media_id=media.media_id, user_id=1, label_id=public_label.label_id))
    db.commit()

    output_path = tmp_path / f"collection-{collection.collection_id}-export.zip"
    offline_bundle_service.export_collection_bundle(
        db,
        collection.collection_id,
        output_path=output_path,
    )

    with zipfile.ZipFile(output_path) as archive:
        labels = json.loads(archive.read("data/labels.json"))

    assert labels == [
        {"media_uuid": str(media.uuid), "user_id": 1, "label_name": "checked"},
        {"media_uuid": str(media.uuid), "user_id": 1, "label_name": public_label.name},
    ]


def test_import_collection_bundle_reuses_public_label_for_existing_association_user(db: Session) -> None:
    sound, status, project, uploader = _seed_import_context(db)
    original_user = _create_user(db, role_id=uploader.role_id)
    public_label = Label(name=f"Shared {uuid.uuid4().hex[:6]}", creator_id=uploader.user_id, type="public")
    db.add(public_label)
    db.commit()

    result = _import_bundle_bytes(
        db,
        project=project,
        uploader=uploader,
        bundle_bytes=_build_bundle_bytes(
            sound_id=sound.sound_id,
            review_status_name=status.name,
            users=[
                {"user_id": 1, "username": uploader.username, "email": uploader.email},
                {"user_id": original_user.user_id, "username": original_user.username, "email": original_user.email},
            ],
            label_assignments=[(original_user.user_id, public_label.name.lower())],
        ),
    )

    link = db.exec(select(LabelMedia).where(LabelMedia.label_id == public_label.label_id)).one()
    assert result.created_counts.labels == 0
    assert link.user_id == original_user.user_id


def test_import_collection_bundle_reuses_private_label_for_existing_association_user(db: Session) -> None:
    sound, status, project, uploader = _seed_import_context(db)
    original_user = _create_user(db, role_id=uploader.role_id)
    private_label = Label(name=f"Private {uuid.uuid4().hex[:6]}", creator_id=original_user.user_id)
    db.add(private_label)
    db.commit()

    result = _import_bundle_bytes(
        db,
        project=project,
        uploader=uploader,
        bundle_bytes=_build_bundle_bytes(
            sound_id=sound.sound_id,
            review_status_name=status.name,
            users=[
                {"user_id": 1, "username": uploader.username, "email": uploader.email},
                {"user_id": original_user.user_id, "username": original_user.username, "email": original_user.email},
            ],
            label_assignments=[(original_user.user_id, private_label.name.upper())],
        ),
    )

    link = db.exec(select(LabelMedia).where(LabelMedia.label_id == private_label.label_id)).one()
    assert result.created_counts.labels == 0
    assert link.user_id == original_user.user_id


def test_import_collection_bundle_creates_private_label_for_existing_association_user(db: Session) -> None:
    sound, status, project, uploader = _seed_import_context(db)
    original_user = _create_user(db, role_id=uploader.role_id)
    label_name = f"Created {uuid.uuid4().hex[:6]}"

    _import_bundle_bytes(
        db,
        project=project,
        uploader=uploader,
        bundle_bytes=_build_bundle_bytes(
            sound_id=sound.sound_id,
            review_status_name=status.name,
            users=[
                {"user_id": 1, "username": uploader.username, "email": uploader.email},
                {"user_id": original_user.user_id, "username": original_user.username, "email": original_user.email},
            ],
            label_assignments=[(original_user.user_id, label_name)],
        ),
    )

    label = db.exec(select(Label).where(Label.name == label_name)).one()
    link = db.exec(select(LabelMedia).where(LabelMedia.label_id == label.label_id)).one()
    assert label.creator_id == original_user.user_id
    assert label.type == "private"
    assert link.user_id == original_user.user_id


def test_import_collection_bundle_falls_back_to_current_user_and_is_idempotent(db: Session) -> None:
    sound, status, project, uploader = _seed_import_context(db)
    label_name = f"Fallback {uuid.uuid4().hex[:6]}"
    bundle_bytes = _build_bundle_bytes(
        sound_id=sound.sound_id,
        review_status_name=status.name,
        label_assignments=[(999_999_999, label_name)],
    )

    first_result = _import_bundle_bytes(
        db,
        project=project,
        uploader=uploader,
        bundle_bytes=bundle_bytes,
    )
    second_result = _import_bundle_bytes(
        db,
        project=project,
        uploader=uploader,
        bundle_bytes=bundle_bytes,
    )

    label = db.exec(select(Label).where(Label.name == label_name)).one()
    links = db.exec(select(LabelMedia).where(LabelMedia.label_id == label.label_id)).all()
    assert first_result.created_counts.labels == 1
    assert any(w.resource_type == "user" and "user-999999999" in w.message for w in first_result.warnings)
    assert label.creator_id == uploader.user_id
    assert len(links) == 1
    assert links[0].user_id == uploader.user_id
    assert second_result.created_counts.labels == 0
    assert second_result.created_counts.label_links == 0
    assert second_result.skipped_counts.label_links == 1


def test_import_collection_bundle_from_file_upload_creates_records_and_deletes_zip(db: Session) -> None:
    sound = SoundClassification(soundscape_component="Biophony", sound_type="Bird")
    status = AnnotationReviewStatus(name="approved")
    project = Project(name=f"Project {uuid.uuid4().hex[:6]}", url=f"https://{uuid.uuid4().hex[:6]}.example", creator_id=1)
    db.add(sound)
    db.add(status)
    db.add(project)
    db.commit()
    db.refresh(project)

    uploader = db.get(User, 1)
    assert uploader is not None

    relative_bundle_path = Path("tmp") / "pending" / str(uploader.user_id) / "bundle.zip"
    bundle_path = Path(settings.MEDIA_ROOT) / relative_bundle_path
    bundle_path.parent.mkdir(parents=True, exist_ok=True)
    bundle_path.write_bytes(_build_bundle_bytes(sound_id=sound.sound_id, review_status_name=status.name))

    file_upload = FileUpload(
        batch_id=uuid.uuid4(),
        path=relative_bundle_path.as_posix(),
        filename="bundle.zip",
        name="bundle.zip",
        directory=1,
        uploader_id=uploader.user_id,
        status=1,
    )
    db.add(file_upload)
    db.commit()
    db.refresh(file_upload)

    result = offline_bundle_service.import_collection_bundle_from_file_upload(
        db,
        project_id=project.project_id,
        file_upload=file_upload,
        uploader=uploader,
        batch_id=str(file_upload.batch_id),
    )

    assert result.project_id == project.project_id
    assert result.created_counts.collections == 1
    assert result.created_counts.project_links == 1
    assert result.created_counts.media == 1
    assert result.created_counts.annotations == 1
    assert result.created_counts.reviews == 1
    assert result.created_counts.label_links == 1
    assert not bundle_path.exists()
    collection = db.get(Collection, result.collection_id)
    assert collection is not None
    assert db.exec(
        select(ProjectCollection).where(
            ProjectCollection.project_id == project.project_id,
            ProjectCollection.collection_id == collection.collection_id,
        )
    ).first() is not None


def test_import_collection_bundle_completes_queue_atomically(db: Session) -> None:
    sound = SoundClassification(soundscape_component="Biophony", sound_type="Bird")
    status = AnnotationReviewStatus(name="approved")
    project = Project(
        name=f"Queued {uuid.uuid4().hex[:6]}",
        url=f"https://{uuid.uuid4().hex[:6]}.example",
        creator_id=1,
    )
    queue = Queue(
        type="offline_import",
        user_id=1,
        total=1,
        status=QueueStatus.RUNNING,
    )
    db.add(sound)
    db.add(status)
    db.add(project)
    db.add(queue)
    db.commit()
    uploader = db.get(User, 1)
    assert uploader is not None
    upload = _create_import_upload(
        db,
        uploader=uploader,
        filename="queued-import.zip",
        content=_build_bundle_bytes(
            sound_id=sound.sound_id,
            review_status_name=status.name,
        ),
    )

    result = offline_bundle_service.import_collection_bundle_from_file_upload(
        db,
        project_id=project.project_id,
        file_upload=upload,
        uploader=uploader,
        batch_id=str(upload.batch_id),
        queue_id=queue.queue_id,
    )

    db.refresh(queue)
    db.refresh(upload)
    assert result.created_counts.media == 1
    assert queue.status == QueueStatus.COMPLETED
    assert queue.completed == 1
    assert upload.status == 3
    assert upload.path == ""


def test_import_collection_bundle_reuses_existing_collection_and_links_project(db: Session) -> None:
    sound = SoundClassification(soundscape_component="Biophony", sound_type="Bird")
    status = AnnotationReviewStatus(name="approved")
    project = Project(name=f"Project {uuid.uuid4().hex[:6]}", url=f"https://{uuid.uuid4().hex[:6]}.example", creator_id=1)
    existing_collection = Collection(name=f"Existing {uuid.uuid4().hex[:6]}", creator_id=1)
    db.add(sound)
    db.add(status)
    db.add(project)
    db.add(existing_collection)
    db.commit()
    db.refresh(project)
    db.refresh(existing_collection)

    uploader = db.get(User, 1)
    assert uploader is not None

    relative_bundle_path = Path("tmp") / "pending" / str(uploader.user_id) / "bundle-reuse.zip"
    bundle_path = Path(settings.MEDIA_ROOT) / relative_bundle_path
    bundle_path.parent.mkdir(parents=True, exist_ok=True)
    bundle_path.write_bytes(
        _build_bundle_bytes(
            sound_id=sound.sound_id,
            review_status_name=status.name,
            collection_uuid=str(existing_collection.uuid),
        )
    )

    file_upload = FileUpload(
        batch_id=uuid.uuid4(),
        path=relative_bundle_path.as_posix(),
        filename="bundle-reuse.zip",
        name="bundle-reuse.zip",
        directory=1,
        uploader_id=uploader.user_id,
        status=1,
    )
    db.add(file_upload)
    db.commit()
    db.refresh(file_upload)

    result = offline_bundle_service.import_collection_bundle_from_file_upload(
        db,
        project_id=project.project_id,
        file_upload=file_upload,
        uploader=uploader,
        batch_id=str(file_upload.batch_id),
    )

    assert result.collection_id == existing_collection.collection_id
    assert result.created_counts.collections == 0
    assert result.skipped_counts.collections == 1
    assert result.created_counts.project_links == 1
    assert db.exec(
        select(ProjectCollection).where(
            ProjectCollection.project_id == project.project_id,
            ProjectCollection.collection_id == existing_collection.collection_id,
        )
    ).first() is not None


def test_import_collection_bundle_creates_missing_sensor_and_nulls_missing_license(db: Session) -> None:
    sound = SoundClassification(soundscape_component="Biophony", sound_type="Bird")
    status = AnnotationReviewStatus(name="approved")
    project = Project(name=f"Project {uuid.uuid4().hex[:6]}", url=f"https://{uuid.uuid4().hex[:6]}.example", creator_id=1)
    db.add(sound)
    db.add(status)
    db.add(project)
    db.commit()
    db.refresh(project)

    uploader = db.get(User, 1)
    assert uploader is not None

    relative_bundle_path = Path("tmp") / "pending" / str(uploader.user_id) / "bundle-missing-license.zip"
    bundle_path = Path(settings.MEDIA_ROOT) / relative_bundle_path
    bundle_path.parent.mkdir(parents=True, exist_ok=True)
    bundle_path.write_bytes(
        _build_bundle_bytes(
            sound_id=sound.sound_id,
            review_status_name=status.name,
            sensor_id=999999,
            license_name="Missing License",
        )
    )

    file_upload = FileUpload(
        batch_id=uuid.uuid4(),
        path=relative_bundle_path.as_posix(),
        filename="bundle-missing-license.zip",
        name="bundle-missing-license.zip",
        directory=1,
        uploader_id=uploader.user_id,
        status=1,
    )
    db.add(file_upload)
    db.commit()
    db.refresh(file_upload)

    result = offline_bundle_service.import_collection_bundle_from_file_upload(
        db,
        project_id=project.project_id,
        file_upload=file_upload,
        uploader=uploader,
        batch_id=str(file_upload.batch_id),
    )

    media = db.exec(
        select(Media)
        .join(MediaCollection, MediaCollection.media_id == Media.media_id)
        .where(MediaCollection.collection_id == result.collection_id)
    ).first()
    assert media is not None
    assert media.sensor_id is not None
    assert media.license_id is None
    assert result.created_counts.media == 1
    assert result.created_counts.sensors == 1
    assert result.created_counts.devices == 2
    media_warnings = [warning for warning in result.warnings if warning.resource_type == "media"]
    assert len(media_warnings) == 1
    assert "Missing License" in media_warnings[0].message


def test_import_collection_bundle_supports_mixed_audio_and_photos(db: Session) -> None:
    project = Project(
        name=f"Mixed {uuid.uuid4().hex[:6]}",
        url=f"https://{uuid.uuid4().hex[:6]}.example",
        creator_id=1,
    )
    db.add(project)
    db.commit()
    uploader = db.get(User, 1)
    assert uploader is not None
    upload = _create_import_upload(
        db,
        uploader=uploader,
        filename="mixed.zip",
        content=_build_media_only_bundle(
            [
                {"media_type": "audio", "filename": "same.wav", "content": b"audio"},
                {"media_type": "photo", "filename": "same.png", "content": _photo_bytes()},
            ]
        ),
    )

    result = offline_bundle_service.import_collection_bundle_from_file_upload(
        db,
        project_id=project.project_id,
        file_upload=upload,
        uploader=uploader,
        batch_id=str(upload.batch_id),
    )

    assert result.created_counts.media == 2
    assert result.created_counts.audio == 1
    assert result.created_counts.photos == 1
    assert result.created_counts.media_files == 2
    imported = db.exec(
        select(Media)
        .join(MediaCollection, MediaCollection.media_id == Media.media_id)
        .where(MediaCollection.collection_id == result.collection_id)
    ).all()
    assert {item.media_type for item in imported} == {"audio", "photo"}
    assert next(item for item in imported if item.media_type == "photo").photo_setting_id is not None


def test_import_collection_bundle_preserves_metadata_media_without_files(db: Session) -> None:
    project = Project(
        name=f"Metadata {uuid.uuid4().hex[:6]}",
        url=f"https://{uuid.uuid4().hex[:6]}.example",
        creator_id=1,
    )
    db.add(project)
    db.commit()
    uploader = db.get(User, 1)
    assert uploader is not None
    upload = _create_import_upload(
        db,
        uploader=uploader,
        filename="metadata.zip",
        content=_build_media_only_bundle(
            [
                {"media_type": "audio", "filename": "recording.wav", "content": b"audio"},
                {"media_type": "photo", "filename": "camera.png", "content": _photo_bytes()},
                {"media_type": "audio", "is_metadata": True, "name": "audio metadata"},
                {"media_type": "photo", "is_metadata": True, "name": "photo metadata"},
            ]
        ),
    )

    result = offline_bundle_service.import_collection_bundle_from_file_upload(
        db,
        project_id=project.project_id,
        file_upload=upload,
        uploader=uploader,
        batch_id=str(upload.batch_id),
    )

    assert result.created_counts.media == 4
    assert result.created_counts.media_files == 2
    metadata_media = db.exec(
        select(Media)
        .join(MediaCollection, MediaCollection.media_id == Media.media_id)
        .where(MediaCollection.collection_id == result.collection_id, Media.is_metadata.is_(True))
    ).all()
    assert {item.media_type for item in metadata_media} == {"audio", "photo"}
    assert all(item.directory is None and item.filename is None and item.size_b is None for item in metadata_media)


def test_import_collection_bundle_never_overwrites_existing_target(db: Session) -> None:
    project = Project(
        name=f"Collision {uuid.uuid4().hex[:6]}",
        url=f"https://{uuid.uuid4().hex[:6]}.example",
        creator_id=1,
    )
    collection = Collection(name="Collision target", creator_id=1)
    db.add(project)
    db.add(collection)
    db.commit()
    original = Path(settings.MEDIA_ROOT) / "images" / str(collection.collection_id) / "5" / "camera.png"
    original.parent.mkdir(parents=True, exist_ok=True)
    original.write_bytes(b"existing")
    media_uuid = uuid.uuid4()
    uploader = db.get(User, 1)
    assert uploader is not None
    upload = _create_import_upload(
        db,
        uploader=uploader,
        filename="collision.zip",
        content=_build_media_only_bundle(
            [
                {
                    "uuid": media_uuid,
                    "media_type": "photo",
                    "filename": "camera.png",
                    "content": _photo_bytes(),
                }
            ],
            collection_uuid=str(collection.uuid),
        ),
    )

    result = offline_bundle_service.import_collection_bundle_from_file_upload(
        db,
        project_id=project.project_id,
        file_upload=upload,
        uploader=uploader,
        batch_id=str(upload.batch_id),
    )

    media = db.exec(select(Media).where(Media.uuid == media_uuid)).one()
    assert original.read_bytes() == b"existing"
    assert media.filename == f"camera__{media_uuid}.png"
    assert (
        Path(settings.MEDIA_ROOT)
        / "images"
        / str(collection.collection_id)
        / "5"
        / media.filename
    ).is_file()
    assert result.created_counts.project_links == 1


def test_import_collection_bundle_same_hash_different_uuids_creates_distinct_media(
    db: Session,
) -> None:
    project = Project(
        name=f"Identity {uuid.uuid4().hex[:6]}",
        url=f"https://{uuid.uuid4().hex[:6]}.example",
        creator_id=1,
    )
    db.add(project)
    db.commit()
    uploader = db.get(User, 1)
    assert uploader is not None
    content = _photo_bytes()
    upload = _create_import_upload(
        db,
        uploader=uploader,
        filename="identity.zip",
        content=_build_media_only_bundle(
            [
                {"media_type": "photo", "filename": "camera.png", "content": content},
                {"media_type": "photo", "filename": "camera.png", "content": content},
            ]
        ),
    )

    result = offline_bundle_service.import_collection_bundle_from_file_upload(
        db,
        project_id=project.project_id,
        file_upload=upload,
        uploader=uploader,
        batch_id=str(upload.batch_id),
    )

    media = db.exec(
        select(Media)
        .join(MediaCollection, MediaCollection.media_id == Media.media_id)
        .where(MediaCollection.collection_id == result.collection_id)
    ).all()
    assert len(media) == 2
    assert len({item.uuid for item in media}) == 2
    assert len({item.md5_hash for item in media}) == 1
    assert len({item.filename for item in media}) == 2


def test_import_collection_bundle_reuses_matching_uuid_and_links_target_collection(
    db: Session,
) -> None:
    project = Project(
        name=f"Reuse {uuid.uuid4().hex[:6]}",
        url=f"https://{uuid.uuid4().hex[:6]}.example",
        creator_id=1,
    )
    source_collection = Collection(name="Reuse source", creator_id=1)
    target_collection = Collection(name="Reuse target", creator_id=1)
    db.add(project)
    db.add(source_collection)
    db.add(target_collection)
    db.flush()
    setting = PhotoSetting()
    db.add(setting)
    db.flush()
    content = _photo_bytes()
    media = Media(
        media_type="photo",
        directory=5,
        filename="reuse.png",
        name="reuse.png",
        size_b=len(content),
        md5_hash=hashlib.md5(content).hexdigest(),
        uploader_id=1,
        creator_id=1,
        photo_setting_id=setting.photo_setting_id,
    )
    db.add(media)
    db.flush()
    db.add(
        MediaCollection(
            media_id=media.media_id,
            collection_id=source_collection.collection_id,
            added_by=1,
        )
    )
    source = (
        Path(settings.MEDIA_ROOT)
        / "images"
        / str(source_collection.collection_id)
        / "5"
        / "reuse.png"
    )
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_bytes(content)
    db.commit()
    uploader = db.get(User, 1)
    assert uploader is not None
    upload = _create_import_upload(
        db,
        uploader=uploader,
        filename="reuse-media.zip",
        content=_build_media_only_bundle(
            [
                {
                    "uuid": media.uuid,
                    "media_type": "photo",
                    "filename": "reuse.png",
                    "content": content,
                }
            ],
            collection_uuid=str(target_collection.uuid),
        ),
    )

    result = offline_bundle_service.import_collection_bundle_from_file_upload(
        db,
        project_id=project.project_id,
        file_upload=upload,
        uploader=uploader,
        batch_id=str(upload.batch_id),
    )

    assert result.skipped_counts.media == 1
    assert result.created_counts.media_links == 1
    assert db.exec(
        select(MediaCollection).where(
            MediaCollection.media_id == media.media_id,
            MediaCollection.collection_id == target_collection.collection_id,
        )
    ).first() is not None


def test_import_collection_bundle_rejects_matching_uuid_with_different_content(
    db: Session,
) -> None:
    project = Project(
        name=f"UUID conflict {uuid.uuid4().hex[:6]}",
        url=f"https://{uuid.uuid4().hex[:6]}.example",
        creator_id=1,
    )
    source_collection = Collection(name="UUID source", creator_id=1)
    target_collection = Collection(name="UUID target", creator_id=1)
    db.add(project)
    db.add(source_collection)
    db.add(target_collection)
    db.flush()
    setting = PhotoSetting()
    db.add(setting)
    db.flush()
    media = Media(
        media_type="photo",
        directory=5,
        filename="uuid.png",
        name="uuid.png",
        size_b=3,
        md5_hash=hashlib.md5(b"old").hexdigest(),
        uploader_id=1,
        creator_id=1,
        photo_setting_id=setting.photo_setting_id,
    )
    db.add(media)
    db.flush()
    db.add(
        MediaCollection(
            media_id=media.media_id,
            collection_id=source_collection.collection_id,
            added_by=1,
        )
    )
    source = (
        Path(settings.MEDIA_ROOT)
        / "images"
        / str(source_collection.collection_id)
        / "5"
        / "uuid.png"
    )
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_bytes(b"old")
    db.commit()
    media_id = media.media_id
    target_collection_id = target_collection.collection_id
    uploader = db.get(User, 1)
    assert uploader is not None
    upload = _create_import_upload(
        db,
        uploader=uploader,
        filename="uuid-conflict.zip",
        content=_build_media_only_bundle(
            [
                {
                    "uuid": media.uuid,
                    "media_type": "photo",
                    "filename": "uuid.png",
                    "content": _photo_bytes(),
                }
            ],
            collection_uuid=str(target_collection.uuid),
        ),
    )

    with pytest.raises(HTTPException, match="different binary content"):
        offline_bundle_service.import_collection_bundle_from_file_upload(
            db,
            project_id=project.project_id,
            file_upload=upload,
            uploader=uploader,
            batch_id=str(upload.batch_id),
        )

    assert db.exec(
        select(MediaCollection).where(
            MediaCollection.media_id == media_id,
            MediaCollection.collection_id == target_collection_id,
        )
    ).first() is None


def test_import_collection_bundle_rolls_back_created_files_on_error(db: Session) -> None:
    project = Project(
        name=f"Rollback {uuid.uuid4().hex[:6]}",
        url=f"https://{uuid.uuid4().hex[:6]}.example",
        creator_id=1,
    )
    collection = Collection(name="Rollback target", creator_id=1)
    db.add(project)
    db.add(collection)
    db.commit()
    media_uuid = uuid.uuid4()
    uploader = db.get(User, 1)
    assert uploader is not None
    upload = _create_import_upload(
        db,
        uploader=uploader,
        filename="rollback.zip",
        content=_build_media_only_bundle(
            [
                {
                    "uuid": media_uuid,
                    "media_type": "photo",
                    "filename": "rollback.png",
                    "content": _photo_bytes(),
                }
            ],
            collection_uuid=str(collection.uuid),
        ),
    )
    target = (
        Path(settings.MEDIA_ROOT)
        / "images"
        / str(collection.collection_id)
        / "5"
        / "rollback.png"
    )

    with (
        patch(
            "app.services.offline_bundle_service.generate_media_previews",
            side_effect=RuntimeError("preview service unavailable"),
        ),
        pytest.raises(RuntimeError, match="preview service unavailable"),
    ):
        offline_bundle_service.import_collection_bundle_from_file_upload(
            db,
            project_id=project.project_id,
            file_upload=upload,
            uploader=uploader,
            batch_id=str(upload.batch_id),
        )

    assert not target.exists()
    assert db.exec(select(Media).where(Media.uuid == media_uuid)).first() is None


def test_export_collection_bundle_resolves_linked_flac_and_uses_actual_filename(
    tmp_path: Path,
    db: Session,
) -> None:
    source_collection = Collection(name="Source", creator_id=1)
    selected_collection = Collection(name="Selected", creator_id=1)
    db.add(source_collection)
    db.add(selected_collection)
    db.flush()
    audio_setting = AudioSetting(sampling_rate_hz=48000, duration_s=1)
    db.add(audio_setting)
    db.flush()
    media = Media(
        media_type="audio",
        directory=8,
        filename="field.wav",
        name="field.wav",
        size_b=4,
        md5_hash=hashlib.md5(b"flac").hexdigest(),
        uploader_id=1,
        creator_id=1,
        audio_setting_id=audio_setting.audio_setting_id,
    )
    db.add(media)
    db.flush()
    db.add(MediaCollection(media_id=media.media_id, collection_id=source_collection.collection_id, added_by=1))
    db.add(MediaCollection(media_id=media.media_id, collection_id=selected_collection.collection_id, added_by=1))
    _write_media_file(source_collection.collection_id, 8, "field.flac", b"flac")
    db.commit()
    output = tmp_path / "linked.zip"

    result = offline_bundle_service.export_collection_bundle(
        db,
        selected_collection.collection_id,
        output_path=output,
    )

    assert result["counts"]["audio"] == 1
    with zipfile.ZipFile(output) as archive:
        payload = json.loads(archive.read("data/media.json"))
        assert payload[0]["filename"] == "field.flac"
        assert payload[0]["bundle_path"] == f"media/sounds/{media.uuid}/field.flac"
        assert payload[0]["bundle_path"] in archive.namelist()


def test_export_collection_bundle_fails_when_media_binary_is_missing(
    tmp_path: Path,
    db: Session,
) -> None:
    collection = Collection(name="Missing binary", creator_id=1)
    setting = PhotoSetting()
    db.add(collection)
    db.add(setting)
    db.flush()
    media = Media(
        media_type="photo",
        directory=9,
        filename="missing.png",
        name="missing.png",
        size_b=10,
        uploader_id=1,
        creator_id=1,
        photo_setting_id=setting.photo_setting_id,
    )
    db.add(media)
    db.flush()
    db.add(MediaCollection(media_id=media.media_id, collection_id=collection.collection_id, added_by=1))
    db.commit()

    with pytest.raises(HTTPException, match="binary file is missing"):
        offline_bundle_service.export_collection_bundle(
            db,
            collection.collection_id,
            output_path=tmp_path / "missing.zip",
        )


def test_export_collection_bundle_preserves_metadata_media_without_files(
    tmp_path: Path,
    db: Session,
) -> None:
    collection = _seed_exportable_collection(db)
    audio_metadata = Media(
        media_type="audio",
        is_metadata=True,
        name="audio metadata",
        uploader_id=1,
        creator_id=1,
        audio_setting=AudioSetting(sampling_rate_hz=44100, duration_s=0),
    )
    photo_metadata = Media(
        media_type="photo",
        is_metadata=True,
        name="photo metadata",
        uploader_id=1,
        creator_id=1,
        photo_setting=PhotoSetting(),
    )
    db.add_all([audio_metadata, photo_metadata])
    db.flush()
    db.add_all(
        [
            MediaCollection(
                media_id=audio_metadata.media_id,
                collection_id=collection.collection_id,
                added_by=1,
            ),
            MediaCollection(
                media_id=photo_metadata.media_id,
                collection_id=collection.collection_id,
                added_by=1,
            ),
        ]
    )
    db.commit()
    output = tmp_path / "metadata.zip"

    result = offline_bundle_service.export_collection_bundle(
        db,
        collection.collection_id,
        output_path=output,
    )

    assert result["counts"]["media"] == 3
    assert result["counts"]["media_files"] == 1
    with zipfile.ZipFile(output) as archive:
        media_payload = json.loads(archive.read("data/media.json"))
        metadata_payloads = [item for item in media_payload if item["is_metadata"]]
        assert len(metadata_payloads) == 2
        assert all(item["bundle_path"] is None and item["bundle_sha256"] is None for item in metadata_payloads)
        assert len([name for name in archive.namelist() if name.startswith("media/")]) == 1


def test_export_collection_bundle_prefers_exact_audio_filename_over_companion(
    tmp_path: Path,
    db: Session,
) -> None:
    collection = Collection(name=f"ExactMatch {uuid.uuid4().hex[:6]}", creator_id=1)
    setting = AudioSetting(sampling_rate_hz=48000, duration_s=1)
    db.add(collection)
    db.add(setting)
    db.flush()
    media = Media(
        media_type="audio",
        directory=10,
        filename="recording.flac",
        name="recording.flac",
        size_b=10,
        uploader_id=1,
        creator_id=1,
        audio_setting_id=setting.audio_setting_id,
    )
    db.add(media)
    db.flush()
    db.add(MediaCollection(media_id=media.media_id, collection_id=collection.collection_id, added_by=1))
    wav_path = _write_media_file(collection.collection_id, 10, "recording.wav", b"wave-companion")
    flac_path = _write_media_file(collection.collection_id, 10, "recording.flac", b"flac-exact")
    db.commit()

    output = tmp_path / "exact_match.zip"
    result = offline_bundle_service.export_collection_bundle(
        db,
        collection.collection_id,
        output_path=output,
    )

    assert result["counts"]["media"] == 1
    assert result["counts"]["media_files"] == 1
    assert wav_path.exists()
    assert flac_path.exists()
    with zipfile.ZipFile(output) as archive:
        media_records = json.loads(archive.read("data/media.json").decode("utf-8"))
        assert len(media_records) == 1
        assert media_records[0]["filename"] == "recording.flac"
        assert archive.read(media_records[0]["bundle_path"]) == b"flac-exact"


def test_resolve_media_source_audio_selection_and_ambiguity_rules(db: Session) -> None:
    col1 = Collection(name=f"ResolveCol1 {uuid.uuid4().hex[:6]}", creator_id=1)
    col2 = Collection(name=f"ResolveCol2 {uuid.uuid4().hex[:6]}", creator_id=1)
    db.add_all([col1, col2])
    db.flush()

    def _create_audio(
        filename: str,
        *,
        directory: int,
        storage_collection_id: int | None = None,
        linked_collections: list[int] | None = None,
    ) -> Media:
        setting = AudioSetting(sampling_rate_hz=48000, duration_s=1)
        db.add(setting)
        db.flush()
        media = Media(
            media_type="audio",
            directory=directory,
            filename=filename,
            name=filename,
            size_b=4,
            uploader_id=1,
            creator_id=1,
            audio_setting_id=setting.audio_setting_id,
            storage_collection_id=storage_collection_id,
        )
        db.add(media)
        db.flush()
        for cid in linked_collections or [col1.collection_id]:
            db.add(MediaCollection(media_id=media.media_id, collection_id=cid, added_by=1))
        db.flush()
        return media

    # 1. Exact match wins when same-stem companion exists.
    exact_media = _create_audio("exact.wav", directory=11)
    exact_wav = _write_media_file(col1.collection_id, 11, "exact.wav", b"wav-exact")
    _write_media_file(col1.collection_id, 11, "exact.flac", b"flac-companion")
    assert offline_bundle_service._resolve_media_source(db, exact_media) == exact_wav

    # 2. Single fallback extension resolves when exact file is absent.
    single_fallback_media = _create_audio("fallback_one.wav", directory=12)
    fallback_flac = _write_media_file(col1.collection_id, 12, "fallback_one.flac", b"flac-only")
    assert offline_bundle_service._resolve_media_source(db, single_fallback_media) == fallback_flac

    # 3. Multiple fallback extensions raise 409 when exact file is absent.
    multi_fallback_media = _create_audio("fallback_many.mp3", directory=13)
    _write_media_file(col1.collection_id, 13, "fallback_many.flac", b"flac-a")
    _write_media_file(col1.collection_id, 13, "fallback_many.wav", b"wav-b")
    with pytest.raises(HTTPException, match="multiple binary files") as exc_multi_fallback:
        offline_bundle_service._resolve_media_source(db, multi_fallback_media)
    assert exc_multi_fallback.value.status_code == 409

    # 4. Multiple linked buckets without storage_collection_id remain ambiguous (409).
    multi_bucket_media = _create_audio(
        "shared.flac",
        directory=14,
        storage_collection_id=None,
        linked_collections=[col1.collection_id, col2.collection_id],
    )
    _write_media_file(col1.collection_id, 14, "shared.flac", b"bucket-1")
    _write_media_file(col2.collection_id, 14, "shared.flac", b"bucket-2")
    with pytest.raises(HTTPException, match="multiple binary files") as exc_multi_bucket:
        offline_bundle_service._resolve_media_source(db, multi_bucket_media)
    assert exc_multi_bucket.value.status_code == 409

    # 5. Known storage_collection_id selects its bucket even when other linked buckets contain files.
    known_bucket_media = _create_audio(
        "known.flac",
        directory=15,
        storage_collection_id=col1.collection_id,
        linked_collections=[col1.collection_id, col2.collection_id],
    )
    col1_known_flac = _write_media_file(col1.collection_id, 15, "known.flac", b"bucket-1-flac")
    _write_media_file(col1.collection_id, 15, "known.wav", b"bucket-1-wav")
    _write_media_file(col2.collection_id, 15, "known.flac", b"bucket-2-flac")
    assert offline_bundle_service._resolve_media_source(db, known_bucket_media) == col1_known_flac

    # 6. Known storage_collection_id with missing exact file and multiple fallbacks raises 409.
    known_ambiguous_media = _create_audio(
        "known_missing.mp3",
        directory=16,
        storage_collection_id=col1.collection_id,
        linked_collections=[col1.collection_id, col2.collection_id],
    )
    _write_media_file(col1.collection_id, 16, "known_missing.flac", b"bucket-1-flac")
    _write_media_file(col1.collection_id, 16, "known_missing.wav", b"bucket-1-wav")
    with pytest.raises(HTTPException, match="multiple binary files") as exc_known_ambiguous:
        offline_bundle_service._resolve_media_source(db, known_ambiguous_media)
    assert exc_known_ambiguous.value.status_code == 409

    # 7. Missing binary file raises 409.
    missing_media = _create_audio("missing.flac", directory=17)
    with pytest.raises(HTTPException, match="binary file is missing") as exc_missing:
        offline_bundle_service._resolve_media_source(db, missing_media)
    assert exc_missing.value.status_code == 409


def test_export_collection_bundle_fails_when_audio_fallback_source_is_ambiguous(
    tmp_path: Path,
    db: Session,
) -> None:
    collection = Collection(name="Ambiguous audio", creator_id=1)
    setting = AudioSetting(sampling_rate_hz=48000, duration_s=1)
    db.add(collection)
    db.add(setting)
    db.flush()
    media = Media(
        media_type="audio",
        directory=10,
        filename="ambiguous.mp3",
        name="ambiguous.mp3",
        size_b=4,
        uploader_id=1,
        creator_id=1,
        audio_setting_id=setting.audio_setting_id,
    )
    db.add(media)
    db.flush()
    db.add(MediaCollection(media_id=media.media_id, collection_id=collection.collection_id, added_by=1))
    _write_media_file(collection.collection_id, 10, "ambiguous.wav", b"wave")
    _write_media_file(collection.collection_id, 10, "ambiguous.flac", b"flac")
    db.commit()

    with pytest.raises(HTTPException, match="multiple binary files"):
        offline_bundle_service.export_collection_bundle(
            db,
            collection.collection_id,
            output_path=tmp_path / "ambiguous.zip",
        )


def test_import_bundle_payloads_reports_duplicate_skip_reasons(db: Session) -> None:
    sound, status, project, uploader = _seed_import_context(db)
    bundle_bytes = _build_bundle_bytes(
        sound_id=sound.sound_id,
        review_status_name=status.name,
    )

    first_result = _import_bundle_bytes(
        db,
        project=project,
        uploader=uploader,
        bundle_bytes=bundle_bytes,
    )
    assert first_result.created_counts.collections == 1
    assert first_result.created_counts.media == 1

    # Re-import identical bundle into the same project
    second_result = _import_bundle_bytes(
        db,
        project=project,
        uploader=uploader,
        bundle_bytes=bundle_bytes,
    )
    assert second_result.created_counts.collections == 0
    assert second_result.skipped_counts.collections == 1
    assert second_result.created_counts.media == 0
    assert second_result.skipped_counts.media == 1

    warning_messages = [w.message for w in second_result.warnings]
    assert any("already exists in this database; existing collection was reused" in msg for msg in warning_messages)
    assert any("site(s) already exist in this database and were skipped" in msg for msg in warning_messages)
    assert any("media item(s) already exist in this database and were skipped" in msg for msg in warning_messages)
    assert any("annotation(s) already exist in this database and were skipped" in msg for msg in warning_messages)


def test_export_audio_with_zero_bit_depth_succeeds(db: Session, tmp_path: Path) -> None:
    collection = Collection(name=f"OfflineZeroBit {uuid.uuid4().hex[:6]}", creator_id=1)
    db.add(collection)
    db.flush()

    content = b"mp3-simulated-content"
    _write_media_file(collection.collection_id, 8, "test.mp3", content)
    audio_setting = AudioSetting(
        sampling_rate_hz=32000,
        bit_depth=0,
        channel_num=2,
        duration_s=3.06,
    )
    db.add(audio_setting)
    db.flush()

    media = Media(
        media_type="audio",
        directory=8,
        filename="test.mp3",
        name="test.mp3",
        size_b=len(content),
        md5_hash=hashlib.md5(content).hexdigest(),
        uploader_id=1,
        creator_id=1,
        audio_setting_id=audio_setting.audio_setting_id,
    )
    db.add(media)
    db.flush()
    db.add(MediaCollection(media_id=media.media_id, collection_id=collection.collection_id, added_by=1))
    db.commit()

    output_zip = tmp_path / "zero_bit_depth_export.zip"
    result = offline_bundle_service.export_collection_bundle(
        db,
        collection.collection_id,
        output_path=output_zip,
    )
    assert output_zip.exists()
    assert result["counts"]["media"] == 1

    # Verify JSON content inside zip
    with zipfile.ZipFile(output_zip, "r") as archive:
        media_records = json.loads(archive.read("data/media.json").decode("utf-8"))
        assert len(media_records) == 1
        assert media_records[0]["audio_setting"]["bit_depth"] == 0


def test_export_collection_bundle_streams_media_from_source_without_temp_copy(
    db: Session,
    tmp_path: Path,
    monkeypatch,
) -> None:
    collection = _seed_exportable_collection(db)
    export_dir = tmp_path / "exports"
    output_zip = export_dir / f"collection-{collection.collection_id}.zip"
    observed_temp_dirs: list[Path] = []
    real_temp_dir = tempfile.TemporaryDirectory

    class SpyTemporaryDirectory(real_temp_dir):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            observed_temp_dirs.append(Path(self.name))

    monkeypatch.setattr(offline_bundle_service.tempfile, "TemporaryDirectory", SpyTemporaryDirectory)
    monkeypatch.setattr(
        offline_bundle_service.shutil,
        "copy2",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(AssertionError("export should not copy media files")),
    )

    result = offline_bundle_service.export_collection_bundle(
        db,
        collection.collection_id,
        output_path=output_zip,
    )

    assert result["counts"]["media_files"] == 1
    assert len(observed_temp_dirs) == 1
    assert observed_temp_dirs[0].parent == export_dir
    with zipfile.ZipFile(output_zip) as archive:
        offline_bundle_service._verify_bundle(archive, session=db)


def test_export_collection_bundle_rejects_insufficient_disk_space(
    db: Session,
    tmp_path: Path,
    monkeypatch,
) -> None:
    collection = _seed_exportable_collection(db)
    output_zip = tmp_path / "exports" / "insufficient.zip"
    monkeypatch.setattr(settings, "STORAGE_MIN_FREE_PERCENT", 5.0)
    monkeypatch.setattr(
        "app.services.storage_service.shutil.disk_usage",
        lambda _path: SimpleNamespace(total=10_000, free=500),
    )

    with pytest.raises(HTTPException) as exc_info:
        offline_bundle_service.export_collection_bundle(
            db,
            collection.collection_id,
            output_path=output_zip,
        )

    assert exc_info.value.status_code == 507
    assert not output_zip.exists()


def test_estimate_collection_bundle_export_bytes_uses_size_b_and_file_fallback(db: Session) -> None:
    collection = Collection(name=f"Estimate {uuid.uuid4().hex[:6]}", creator_id=1)
    db.add(collection)
    db.flush()

    audio_setting_1 = AudioSetting(sampling_rate_hz=44100, bit_depth=16, channel_num=1, duration_s=1.0)
    audio_setting_2 = AudioSetting(sampling_rate_hz=44100, bit_depth=16, channel_num=1, duration_s=1.0)
    audio_setting_3 = AudioSetting(sampling_rate_hz=44100, bit_depth=16, channel_num=1, duration_s=1.0)
    db.add_all([audio_setting_1, audio_setting_2, audio_setting_3])
    db.flush()

    _write_media_file(collection.collection_id, 1, "unsized.wav", b"a" * 4000)
    sized_media = Media(
        media_type="audio",
        directory=1,
        filename="sized.wav",
        name="sized.wav",
        size_b=10_000,
        uploader_id=1,
        creator_id=1,
        storage_collection_id=collection.collection_id,
        audio_setting_id=audio_setting_1.audio_setting_id,
    )
    unsized_media = Media(
        media_type="audio",
        directory=1,
        filename="unsized.wav",
        name="unsized.wav",
        size_b=None,
        uploader_id=1,
        creator_id=1,
        storage_collection_id=collection.collection_id,
        audio_setting_id=audio_setting_2.audio_setting_id,
    )
    metadata_only = Media(
        media_type="audio",
        is_metadata=True,
        directory=1,
        filename="meta.wav",
        name="meta.wav",
        size_b=99_999,
        uploader_id=1,
        creator_id=1,
        audio_setting_id=audio_setting_3.audio_setting_id,
    )
    db.add_all([sized_media, unsized_media, metadata_only])
    db.flush()
    db.add_all(
        [
            MediaCollection(media_id=sized_media.media_id, collection_id=collection.collection_id, added_by=1),
            MediaCollection(media_id=unsized_media.media_id, collection_id=collection.collection_id, added_by=1),
            MediaCollection(media_id=metadata_only.media_id, collection_id=collection.collection_id, added_by=1),
        ]
    )
    db.commit()

    estimated = offline_bundle_service.estimate_collection_bundle_export_bytes(
        db, collection.collection_id
    )

    assert estimated == 14_000 + 64 * 1024


def test_copy_bundle_media_file_hard_links_same_fs_and_falls_back_on_exdev(
    tmp_path: Path,
    monkeypatch,
) -> None:
    media_root_dir = tmp_path / "media_root"
    extract_root = tmp_path / "extract"
    monkeypatch.setattr(offline_bundle_service, "media_root", lambda: media_root_dir)
    monkeypatch.setattr(
        "app.services.storage_service.shutil.disk_usage",
        lambda _path: SimpleNamespace(total=100_000_000, free=90_000_000),
    )

    source_file = extract_root / "media" / "sounds" / "u1" / "clip.wav"
    source_file.parent.mkdir(parents=True, exist_ok=True)
    source_file.write_bytes(b"RIFFwave")

    created: list[Path] = []
    target_path, final_name = offline_bundle_service._copy_bundle_media_file(
        extract_root,
        "media/sounds/u1/clip.wav",
        10,
        {"uuid": str(uuid.uuid4()), "media_type": "audio", "directory": 1, "filename": "clip.wav"},
        created,
    )
    assert final_name == "clip.wav"
    assert target_path.stat().st_ino == source_file.stat().st_ino
    assert created == [target_path]

    def fail_exdev(_src, _dst):
        raise OSError(errno.EXDEV, "Invalid cross-device link")

    monkeypatch.setattr(offline_bundle_service.os, "link", fail_exdev)
    fallback_created: list[Path] = []
    fallback_target, fallback_name = offline_bundle_service._copy_bundle_media_file(
        extract_root,
        "media/sounds/u1/clip.wav",
        11,
        {"uuid": str(uuid.uuid4()), "media_type": "audio", "directory": 2, "filename": "clip.wav"},
        fallback_created,
    )
    assert fallback_name == "clip.wav"
    assert fallback_target.read_bytes() == b"RIFFwave"
    assert fallback_target.stat().st_ino != source_file.stat().st_ino
    assert fallback_created == [fallback_target]


def test_import_collection_bundle_defer_cleanup_and_cleanup_error_safety(
    db: Session,
    monkeypatch,
) -> None:
    sound = SoundClassification(soundscape_component="Biophony", sound_type="Bird")
    status = AnnotationReviewStatus(name="approved")
    project = Project(
        name=f"Defer {uuid.uuid4().hex[:6]}",
        url=f"https://defer-{uuid.uuid4().hex[:6]}.example",
        creator_id=1,
    )
    db.add_all([sound, status, project])
    db.commit()
    db.refresh(project)

    uploader = db.get(User, 1)
    assert uploader is not None

    batch_id = str(uuid.uuid4())
    relative_bundle_path = Path("tmp") / "pending" / str(uploader.user_id) / f"{batch_id}.zip"
    bundle_path = Path(settings.MEDIA_ROOT) / relative_bundle_path
    bundle_path.parent.mkdir(parents=True, exist_ok=True)
    bundle_path.write_bytes(_build_bundle_bytes(sound_id=sound.sound_id, review_status_name=status.name))

    file_upload = FileUpload(
        batch_id=uuid.UUID(batch_id),
        path=relative_bundle_path.as_posix(),
        filename=f"{batch_id}.zip",
        name=f"{batch_id}.zip",
        directory=1,
        uploader_id=uploader.user_id,
        status=1,
    )
    db.add(file_upload)
    db.commit()
    db.refresh(file_upload)

    result = offline_bundle_service.import_collection_bundle_from_file_upload(
        db,
        project_id=project.project_id,
        file_upload=file_upload,
        uploader=uploader,
        batch_id=batch_id,
        defer_cleanup=True,
    )

    extract_dir = offline_bundle_service._offline_import_temp_dir(batch_id)
    assert bundle_path.exists()
    assert extract_dir.exists()

    offline_bundle_service.cleanup_offline_import_artifacts(
        batch_id=batch_id,
        zip_path=bundle_path,
    )
    assert not bundle_path.exists()
    assert not extract_dir.exists()

    # Post-commit cleanup OSError must not roll back or unlink imported media files.
    imported_media = db.exec(
        select(Media).join(MediaCollection).where(MediaCollection.collection_id == result.collection_id)
    ).first()
    assert imported_media is not None
    media_file = Path(settings.MEDIA_ROOT) / "sounds" / str(result.collection_id) / str(imported_media.directory) / imported_media.filename
    assert media_file.is_file()

    batch_id_2 = str(uuid.uuid4())
    relative_bundle_path_2 = Path("tmp") / "pending" / str(uploader.user_id) / f"{batch_id_2}.zip"
    bundle_path_2 = Path(settings.MEDIA_ROOT) / relative_bundle_path_2
    bundle_path_2.write_bytes(_build_bundle_bytes(sound_id=sound.sound_id, review_status_name=status.name))
    file_upload_2 = FileUpload(
        batch_id=uuid.UUID(batch_id_2),
        path=relative_bundle_path_2.as_posix(),
        filename=f"{batch_id_2}.zip",
        name=f"{batch_id_2}.zip",
        directory=1,
        uploader_id=uploader.user_id,
        status=1,
    )
    db.add(file_upload_2)
    db.commit()
    db.refresh(file_upload_2)

    monkeypatch.setattr(
        offline_bundle_service.shutil,
        "rmtree",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(OSError("busy")),
    )
    result_2 = offline_bundle_service.import_collection_bundle_from_file_upload(
        db,
        project_id=project.project_id,
        file_upload=file_upload_2,
        uploader=uploader,
        batch_id=batch_id_2,
    )
    imported_media_2 = db.exec(
        select(Media).join(MediaCollection).where(MediaCollection.collection_id == result_2.collection_id)
    ).first()
    assert imported_media_2 is not None
    media_file_2 = Path(settings.MEDIA_ROOT) / "sounds" / str(result_2.collection_id) / str(imported_media_2.directory) / imported_media_2.filename
    assert media_file_2.is_file()


def test_export_collection_bundle_includes_referenced_lookup_files(tmp_path: Path, db: Session) -> None:
    referenced_taxon = Taxon(
        col_species_id=f"SP-{uuid.uuid4().hex[:6]}",
        cached_scientific_name="Parus major",
        cached_common_name="Great tit",
        taxonomy_source="CatalogueOfLife-XR",
    )
    unreferenced_taxon = Taxon(
        col_species_id=f"SP-UNREF-{uuid.uuid4().hex[:6]}",
        cached_scientific_name="Unused species",
        taxonomy_source="CatalogueOfLife-XR",
    )
    recorder = Recorder(name="AudioMoth", version="1.2", brand="Open Acoustic")
    microphone = Microphone(name="MEMS", sensitivity=-38, signal_to_noise_ratio=65)
    unreferenced_recorder = Recorder(name="UnusedRec", version="1.0", brand="Other")
    lic = License(name=f"CC-BY-{uuid.uuid4().hex[:6]}", link="https://creativecommons.org/licenses/by/4.0/")
    sound = SoundClassification(soundscape_component="Biophony", sound_type=f"Song-{uuid.uuid4().hex[:4]}")
    unused_sound = SoundClassification(soundscape_component="Geophony", sound_type=f"Rain-{uuid.uuid4().hex[:4]}")
    review_status = AnnotationReviewStatus(name=f"ok-{uuid.uuid4().hex[:6]}")
    db.add_all([referenced_taxon, unreferenced_taxon, recorder, microphone, unreferenced_recorder, lic, sound, unused_sound, review_status])
    db.flush()

    sensor = Sensor(
        name="AudioMoth + MEMS",
        sensor_type="audio",
        recorder_id=recorder.recorder_id,
        microphone_id=microphone.microphone_id,
        serial_number="SN-1",
    )
    unused_sensor = Sensor(
        name="Unused Sensor",
        sensor_type="audio",
        recorder_id=unreferenced_recorder.recorder_id,
        microphone_id=microphone.microphone_id,
    )
    db.add_all([sensor, unused_sensor])
    db.flush()

    collection = Collection(name=f"ExportRefs {uuid.uuid4().hex[:6]}", creator_id=1)
    db.add(collection)
    db.flush()

    content = b"ref-audio"
    _write_media_file(collection.collection_id, 3, "ref.wav", content)
    audio_setting = AudioSetting(sampling_rate_hz=44100, duration_s=1.0, channel_num=1)
    db.add(audio_setting)
    db.flush()
    media = Media(
        media_type="audio",
        directory=3,
        filename="ref.wav",
        name="ref.wav",
        size_b=len(content),
        md5_hash=hashlib.md5(content).hexdigest(),
        uploader_id=1,
        creator_id=1,
        sensor_id=sensor.sensor_id,
        license_id=lic.license_id,
        audio_setting_id=audio_setting.audio_setting_id,
    )
    db.add(media)
    db.flush()
    db.add(MediaCollection(media_id=media.media_id, collection_id=collection.collection_id, added_by=1))
    annotation = Annotation(
        media_id=media.media_id,
        creator_id=1,
        sound_id=sound.sound_id,
        taxon_id=referenced_taxon.taxon_id,
        min_x=0.0,
        max_x=0.5,
        min_y=0.0,
        max_y=500.0,
    )
    db.add(annotation)
    db.flush()
    db.add(
        AnnotationReview(
            annotation_id=annotation.annotation_id,
            reviewer_id=1,
            annotation_review_status_id=review_status.annotation_review_status_id,
            taxon_id=referenced_taxon.taxon_id,
        )
    )
    db.commit()

    output_path = tmp_path / "export-refs.zip"
    offline_bundle_service.export_collection_bundle(db, collection.collection_id, output_path=output_path)

    with zipfile.ZipFile(output_path) as archive:
        manifest = json.loads(archive.read("manifest.json"))
        taxa = json.loads(archive.read("data/taxa.json"))
        sensors = json.loads(archive.read("data/sensors.json"))
        users = json.loads(archive.read("data/users.json"))
        sounds = json.loads(archive.read("data/sound_classifications.json"))
        media_rows = json.loads(archive.read("data/media.json"))

    assert manifest["counts"]["taxa"] == 1
    assert manifest["counts"]["sensors"] == 1
    assert manifest["counts"]["users"] == 1
    assert manifest["counts"]["sound_classifications"] == 1
    assert [t["taxon_id"] for t in taxa] == [referenced_taxon.taxon_id]
    assert [s["sensor_id"] for s in sensors] == [sensor.sensor_id]
    assert sensors[0]["recorder"]["uuid"] == str(recorder.uuid)
    assert sensors[0]["microphone"]["uuid"] == str(microphone.uuid)
    assert [u["user_id"] for u in users] == [1]
    assert [sc["sound_id"] for sc in sounds] == [sound.sound_id]
    assert media_rows[0]["license_name"] == lic.name


def test_import_bundle_maps_taxon_by_col_id_when_local_id_differs(db: Session) -> None:
    sound, status, project, uploader = _seed_import_context(db)
    wrong_species = Taxon(
        col_species_id=f"WRONG-{uuid.uuid4().hex[:6]}",
        cached_scientific_name="Wrong species",
        taxonomy_source="CatalogueOfLife-XR",
    )
    expected_species = Taxon(
        col_species_id=f"RIGHT-{uuid.uuid4().hex[:6]}",
        cached_scientific_name="Parus major",
        taxonomy_source="CatalogueOfLife-XR",
    )
    db.add_all([wrong_species, expected_species])
    db.commit()
    db.refresh(wrong_species)
    db.refresh(expected_species)

    # Bundle carries wrong_species.taxon_id as source ID, but COL ID belongs to expected_species.
    bundle_bytes = _build_bundle_bytes(
        sound_id=sound.sound_id,
        review_status_name=status.name,
        taxon_id=wrong_species.taxon_id,
        review_taxon_id=wrong_species.taxon_id,
        taxa=[
            {
                "taxon_id": wrong_species.taxon_id,
                "col_species_id": expected_species.col_species_id.lower(),
                "cached_scientific_name": "Parus major",
                "taxonomy_source": "CatalogueOfLife-XR",
            }
        ],
    )
    result = _import_bundle_bytes(db, project=project, uploader=uploader, bundle_bytes=bundle_bytes)

    annotation = db.exec(
        select(Annotation)
        .join(Media, Media.media_id == Annotation.media_id)
        .join(MediaCollection, MediaCollection.media_id == Media.media_id)
        .where(MediaCollection.collection_id == result.collection_id)
    ).one()
    review = db.exec(select(AnnotationReview).where(AnnotationReview.annotation_id == annotation.annotation_id)).one()
    assert annotation.taxon_id == expected_species.taxon_id
    assert review.taxon_id == expected_species.taxon_id
    assert result.skipped_counts.taxa == 1
    assert result.created_counts.taxa == 0


def test_import_bundle_creates_missing_taxon(db: Session) -> None:
    sound, status, project, uploader = _seed_import_context(db)
    col_id = f"NEWSP-{uuid.uuid4().hex[:6]}"
    bundle_bytes = _build_bundle_bytes(
        sound_id=sound.sound_id,
        review_status_name=status.name,
        taxon_id=501,
        taxa=[
            {
                "taxon_id": 501,
                "col_species_id": col_id,
                "col_genus_id": "GEN1",
                "cached_scientific_name": "Erithacus rubecula",
                "cached_common_name": "European robin",
                "taxonomy_source": "CatalogueOfLife-XR",
            }
        ],
    )
    result = _import_bundle_bytes(db, project=project, uploader=uploader, bundle_bytes=bundle_bytes)

    created_taxon = db.exec(select(Taxon).where(Taxon.col_species_id == col_id)).one()
    annotation = db.exec(
        select(Annotation)
        .join(Media, Media.media_id == Annotation.media_id)
        .join(MediaCollection, MediaCollection.media_id == Media.media_id)
        .where(MediaCollection.collection_id == result.collection_id)
    ).one()
    assert annotation.taxon_id == created_taxon.taxon_id
    assert created_taxon.cached_scientific_name == "Erithacus rubecula"
    assert created_taxon.cached_common_name == "European robin"
    assert result.created_counts.taxa == 1


def test_import_bundle_matches_custom_taxon_by_scientific_name(db: Session) -> None:
    sound, status, project, uploader = _seed_import_context(db)
    sci_name = f"Custom Frog {uuid.uuid4().hex[:6]}"
    custom = Taxon(
        cached_scientific_name=sci_name,
        cached_common_name="Local Frog",
        taxonomy_source="custom",
    )
    db.add(custom)
    db.commit()
    db.refresh(custom)

    bundle_bytes = _build_bundle_bytes(
        sound_id=sound.sound_id,
        review_status_name=status.name,
        taxon_id=888,
        taxa=[
            {
                "taxon_id": 888,
                "cached_scientific_name": f"  {sci_name.lower()}  ",
                "cached_common_name": "Different Name",
                "taxonomy_source": "custom",
            }
        ],
    )
    result = _import_bundle_bytes(db, project=project, uploader=uploader, bundle_bytes=bundle_bytes)

    annotation = db.exec(
        select(Annotation)
        .join(Media, Media.media_id == Annotation.media_id)
        .join(MediaCollection, MediaCollection.media_id == Media.media_id)
        .where(MediaCollection.collection_id == result.collection_id)
    ).one()
    assert annotation.taxon_id == custom.taxon_id
    assert result.skipped_counts.taxa == 1
    assert result.created_counts.taxa == 0


def test_import_bundle_keeps_target_taxon_values(db: Session) -> None:
    sound, status, project, uploader = _seed_import_context(db)
    col_id = f"KEEP-{uuid.uuid4().hex[:6]}"
    existing = Taxon(
        col_species_id=col_id,
        cached_scientific_name="Original name",
        cached_common_name="Target common name",
        taxonomy_source="CatalogueOfLife-XR",
    )
    db.add(existing)
    db.commit()
    db.refresh(existing)

    bundle_bytes = _build_bundle_bytes(
        sound_id=sound.sound_id,
        review_status_name=status.name,
        taxon_id=77,
        taxa=[
            {
                "taxon_id": 77,
                "col_species_id": col_id,
                "cached_scientific_name": "Bundle name",
                "cached_common_name": "Bundle common name",
                "taxonomy_source": "CatalogueOfLife-XR",
            }
        ],
    )
    _import_bundle_bytes(db, project=project, uploader=uploader, bundle_bytes=bundle_bytes)

    db.refresh(existing)
    assert existing.cached_scientific_name == "Original name"
    assert existing.cached_common_name == "Target common name"


def test_import_bundle_reuses_sensor_by_uuid(db: Session) -> None:
    sound, status, project, uploader = _seed_import_context(db)
    recorder = Recorder(name="Target Rec")
    mic = Microphone(name="Target Mic")
    db.add_all([recorder, mic])
    db.flush()
    sensor = Sensor(
        name="Target Sensor",
        sensor_type="audio",
        recorder_id=recorder.recorder_id,
        microphone_id=mic.microphone_id,
        description="keep me",
    )
    db.add(sensor)
    db.commit()
    db.refresh(sensor)

    bundle_bytes = _build_bundle_bytes(
        sound_id=sound.sound_id,
        review_status_name=status.name,
        sensor_id=999,
        sensors=[
            {
                "sensor_id": 999,
                "uuid": str(sensor.uuid),
                "name": "Bundle Sensor Name",
                "sensor_type": "audio",
                "description": "overwrite attempt",
                "recorder": {"uuid": str(recorder.uuid), "name": "Target Rec"},
                "microphone": {"uuid": str(mic.uuid), "name": "Target Mic"},
                "camera": None,
                "lens": None,
            }
        ],
    )
    result = _import_bundle_bytes(db, project=project, uploader=uploader, bundle_bytes=bundle_bytes)

    db.refresh(sensor)
    media = db.exec(
        select(Media).join(MediaCollection).where(MediaCollection.collection_id == result.collection_id)
    ).one()
    assert media.sensor_id == sensor.sensor_id
    assert sensor.name == "Target Sensor"
    assert sensor.description == "keep me"
    assert result.skipped_counts.sensors == 1
    assert result.created_counts.sensors == 0


def test_import_bundle_matches_sensor_by_device_combination(db: Session) -> None:
    sound, status, project, uploader = _seed_import_context(db)
    recorder = Recorder(name="SM4", version="1", brand="Wildlife")
    mic = Microphone(name="Built-in")
    db.add_all([recorder, mic])
    db.flush()
    existing_sensor = Sensor(
        name="Existing Combo",
        sensor_type="audio",
        recorder_id=recorder.recorder_id,
        microphone_id=mic.microphone_id,
    )
    db.add(existing_sensor)
    db.commit()
    db.refresh(existing_sensor)

    bundle_bytes = _build_bundle_bytes(
        sound_id=sound.sound_id,
        review_status_name=status.name,
        sensor_id=55,
        sensors=[
            {
                "sensor_id": 55,
                "uuid": str(uuid.uuid4()),
                "name": "Different UUID Same Devices",
                "sensor_type": "audio",
                "recorder": {"uuid": str(recorder.uuid), "name": "SM4"},
                "microphone": {"uuid": str(mic.uuid), "name": "Built-in"},
                "camera": None,
                "lens": None,
            }
        ],
    )
    result = _import_bundle_bytes(db, project=project, uploader=uploader, bundle_bytes=bundle_bytes)

    media = db.exec(
        select(Media).join(MediaCollection).where(MediaCollection.collection_id == result.collection_id)
    ).one()
    assert media.sensor_id == existing_sensor.sensor_id
    assert result.skipped_counts.sensors == 1
    assert result.created_counts.sensors == 0


def test_import_bundle_matches_sensor_by_device_combination_and_serial_number(db: Session) -> None:
    sound, status, project, uploader = _seed_import_context(db)
    camera = Camera(name="TrapCam", brand="Bushnell")
    lens = Lens(name="50mm", focal_length="50mm")
    db.add_all([camera, lens])
    db.flush()
    existing_sensor = Sensor(
        name="Cam With Lens",
        sensor_type="photo",
        camera_id=camera.camera_id,
        lens_id=lens.lens_id,
        serial_number="SN-TARGET-01",
    )
    db.add(existing_sensor)
    db.commit()
    db.refresh(existing_sensor)

    bundle_bytes = _build_bundle_bytes(
        sound_id=sound.sound_id,
        review_status_name=status.name,
        sensor_id=66,
        sensors=[
            {
                "sensor_id": 66,
                "uuid": str(uuid.uuid4()),
                "name": "Cam Same Serial",
                "sensor_type": "photo",
                "serial_number": "SN-TARGET-01",
                "recorder": None,
                "microphone": None,
                "camera": {"uuid": str(camera.uuid), "name": "TrapCam"},
                "lens": {"uuid": str(lens.uuid), "name": "50mm"},
            }
        ],
    )
    result = _import_bundle_bytes(db, project=project, uploader=uploader, bundle_bytes=bundle_bytes)

    media = db.exec(
        select(Media).join(MediaCollection).where(MediaCollection.collection_id == result.collection_id)
    ).one()
    assert media.sensor_id == existing_sensor.sensor_id
    assert result.skipped_counts.sensors == 1
    assert result.created_counts.sensors == 0


def test_import_bundle_creates_sensor_when_serial_number_differs(db: Session) -> None:
    sound, status, project, uploader = _seed_import_context(db)
    camera = Camera(name="TrapCam", brand="Bushnell")
    lens = Lens(name="50mm", focal_length="50mm")
    db.add_all([camera, lens])
    db.flush()
    existing_sensor = Sensor(
        name="Cam With Lens",
        sensor_type="photo",
        camera_id=camera.camera_id,
        lens_id=lens.lens_id,
        serial_number="SN-TARGET-01",
    )
    db.add(existing_sensor)
    db.commit()
    db.refresh(existing_sensor)

    bundle_bytes = _build_bundle_bytes(
        sound_id=sound.sound_id,
        review_status_name=status.name,
        sensor_id=66,
        sensors=[
            {
                "sensor_id": 66,
                "uuid": str(uuid.uuid4()),
                "name": "Cam Different Serial",
                "sensor_type": "photo",
                "serial_number": "SN-BUNDLE-99",
                "recorder": None,
                "microphone": None,
                "camera": {"uuid": str(camera.uuid), "name": "TrapCam"},
                "lens": {"uuid": str(lens.uuid), "name": "50mm"},
            }
        ],
    )
    result = _import_bundle_bytes(db, project=project, uploader=uploader, bundle_bytes=bundle_bytes)

    db.refresh(existing_sensor)
    media = db.exec(
        select(Media).join(MediaCollection).where(MediaCollection.collection_id == result.collection_id)
    ).one()
    imported_sensor = db.get(Sensor, media.sensor_id)
    assert imported_sensor is not None
    assert media.sensor_id != existing_sensor.sensor_id
    assert existing_sensor.serial_number == "SN-TARGET-01"
    assert imported_sensor.serial_number == "SN-BUNDLE-99"
    assert result.created_counts.sensors == 1
    assert result.skipped_counts.sensors == 0


def test_import_bundle_creates_sensor_when_one_serial_number_is_blank(db: Session) -> None:
    sound, status, project, uploader = _seed_import_context(db)
    recorder = Recorder(name="SM4", version="1", brand="Wildlife")
    mic = Microphone(name="Built-in")
    db.add_all([recorder, mic])
    db.flush()
    existing_sensor = Sensor(
        name="Serialized Combo",
        sensor_type="audio",
        recorder_id=recorder.recorder_id,
        microphone_id=mic.microphone_id,
        serial_number="SN-TARGET-01",
    )
    db.add(existing_sensor)
    db.commit()
    db.refresh(existing_sensor)

    bundle_bytes = _build_bundle_bytes(
        sound_id=sound.sound_id,
        review_status_name=status.name,
        sensor_id=67,
        sensors=[
            {
                "sensor_id": 67,
                "uuid": str(uuid.uuid4()),
                "name": "Model Level Combo",
                "sensor_type": "audio",
                "serial_number": None,
                "recorder": {"uuid": str(recorder.uuid), "name": "SM4"},
                "microphone": {"uuid": str(mic.uuid), "name": "Built-in"},
                "camera": None,
                "lens": None,
            }
        ],
    )
    result = _import_bundle_bytes(db, project=project, uploader=uploader, bundle_bytes=bundle_bytes)

    media = db.exec(
        select(Media).join(MediaCollection).where(MediaCollection.collection_id == result.collection_id)
    ).one()
    imported_sensor = db.get(Sensor, media.sensor_id)
    assert imported_sensor is not None
    assert media.sensor_id != existing_sensor.sensor_id
    assert imported_sensor.serial_number is None
    assert result.created_counts.sensors == 1
    assert result.skipped_counts.sensors == 0


def test_import_bundle_matches_blank_and_whitespace_serial_number_sensors(db: Session) -> None:
    sound, status, project, uploader = _seed_import_context(db)
    recorder = Recorder(name="SM4", version="1", brand="Wildlife")
    mic = Microphone(name="Built-in")
    db.add_all([recorder, mic])
    db.flush()
    existing_sensor = Sensor(
        name="Empty Serial Combo",
        sensor_type="audio",
        recorder_id=recorder.recorder_id,
        microphone_id=mic.microphone_id,
        serial_number="",
    )
    db.add(existing_sensor)
    db.commit()
    db.refresh(existing_sensor)

    bundle_bytes = _build_bundle_bytes(
        sound_id=sound.sound_id,
        review_status_name=status.name,
        sensor_id=68,
        sensors=[
            {
                "sensor_id": 68,
                "uuid": str(uuid.uuid4()),
                "name": "Whitespace Serial Combo",
                "sensor_type": "audio",
                "serial_number": "  ",
                "recorder": {"uuid": str(recorder.uuid), "name": "SM4"},
                "microphone": {"uuid": str(mic.uuid), "name": "Built-in"},
                "camera": None,
                "lens": None,
            }
        ],
    )
    result = _import_bundle_bytes(db, project=project, uploader=uploader, bundle_bytes=bundle_bytes)

    media = db.exec(
        select(Media).join(MediaCollection).where(MediaCollection.collection_id == result.collection_id)
    ).one()
    assert media.sensor_id == existing_sensor.sensor_id
    assert result.skipped_counts.sensors == 1
    assert result.created_counts.sensors == 0


def test_import_bundle_creates_sensor_and_devices_by_uuid(db: Session) -> None:
    sound, status, project, uploader = _seed_import_context(db)
    existing_recorder = Recorder(name="Existing Recorder")
    db.add(existing_recorder)
    db.commit()
    db.refresh(existing_recorder)

    new_mic_uuid = uuid.uuid4()
    new_sensor_uuid = uuid.uuid4()
    bundle_bytes = _build_bundle_bytes(
        sound_id=sound.sound_id,
        review_status_name=status.name,
        sensor_id=77,
        sensors=[
            {
                "sensor_id": 77,
                "uuid": str(new_sensor_uuid),
                "name": "New Combo Sensor",
                "sensor_type": "audio",
                "recorder": {"uuid": str(existing_recorder.uuid), "name": "Ignored"},
                "microphone": {"uuid": str(new_mic_uuid), "name": "Brand New Mic", "sensitivity": -42},
                "camera": None,
                "lens": None,
            }
        ],
    )
    result = _import_bundle_bytes(db, project=project, uploader=uploader, bundle_bytes=bundle_bytes)

    created_mic = db.exec(select(Microphone).where(Microphone.uuid == new_mic_uuid)).one()
    created_sensor = db.exec(select(Sensor).where(Sensor.uuid == new_sensor_uuid)).one()
    assert created_sensor.recorder_id == existing_recorder.recorder_id
    assert created_sensor.microphone_id == created_mic.microphone_id
    assert created_mic.sensitivity == -42
    assert result.created_counts.sensors == 1
    assert result.created_counts.devices == 1
    assert result.skipped_counts.devices == 1


def test_import_bundle_maps_user_by_email(db: Session) -> None:
    sound, status, project, uploader = _seed_import_context(db)
    target_user = _create_user(db, role_id=uploader.role_id)
    other_user = _create_user(db, role_id=uploader.role_id)

    # Source user_id belongs to other_user locally, but email belongs to target_user.
    bundle_bytes = _build_bundle_bytes(
        sound_id=sound.sound_id,
        review_status_name=status.name,
        collection_creator_id=other_user.user_id,
        site_creator_id=other_user.user_id,
        media_uploader_id=other_user.user_id,
        media_creator_id=other_user.user_id,
        annotation_creator_id=other_user.user_id,
        reviewer_id=other_user.user_id,
        users=[
            {
                "user_id": other_user.user_id,
                "username": "remote-name",
                "email": target_user.email.upper(),
            }
        ],
        label_assignments=[(other_user.user_id, f"lbl-{uuid.uuid4().hex[:6]}")],
    )
    result = _import_bundle_bytes(db, project=project, uploader=uploader, bundle_bytes=bundle_bytes)

    collection = db.get(Collection, result.collection_id)
    media = db.exec(select(Media).join(MediaCollection).where(MediaCollection.collection_id == result.collection_id)).one()
    annotation = db.exec(select(Annotation).where(Annotation.media_id == media.media_id)).one()
    review = db.exec(select(AnnotationReview).where(AnnotationReview.annotation_id == annotation.annotation_id)).one()
    assert collection is not None and collection.creator_id == target_user.user_id
    assert media.creator_id == target_user.user_id
    assert media.uploader_id == target_user.user_id
    assert annotation.creator_id == target_user.user_id
    assert review.reviewer_id == target_user.user_id


def test_import_bundle_falls_back_to_importer_when_email_ambiguous_or_missing(db: Session) -> None:
    sound, status, project, uploader = _seed_import_context(db)
    shared_email = f"dup-{uuid.uuid4().hex[:6]}@example.com"
    u1 = User(username=f"dup1-{uuid.uuid4().hex[:6]}", name="D1", email=shared_email, password="x", role_id=uploader.role_id)
    u2 = User(username=f"dup2-{uuid.uuid4().hex[:6]}", name="D2", email=shared_email, password="x", role_id=uploader.role_id)
    db.add_all([u1, u2])
    db.commit()

    bundle_bytes = _build_bundle_bytes(
        sound_id=sound.sound_id,
        review_status_name=status.name,
        collection_creator_id=701,
        annotation_creator_id=702,
        users=[
            {"user_id": 1, "username": uploader.username, "email": uploader.email},
            {"user_id": 701, "username": "dup-user", "email": shared_email},
            {"user_id": 702, "username": "ghost-user", "email": "nobody@example.invalid"},
        ],
    )
    result = _import_bundle_bytes(db, project=project, uploader=uploader, bundle_bytes=bundle_bytes)

    collection = db.get(Collection, result.collection_id)
    annotation = db.exec(
        select(Annotation)
        .join(Media, Media.media_id == Annotation.media_id)
        .join(MediaCollection, MediaCollection.media_id == Media.media_id)
        .where(MediaCollection.collection_id == result.collection_id)
    ).one()
    assert collection is not None and collection.creator_id == uploader.user_id
    assert annotation.creator_id == uploader.user_id
    user_warnings = [w for w in result.warnings if w.resource_type == "user"]
    assert len(user_warnings) == 1
    assert "dup-user" in user_warnings[0].message
    assert "ghost-user" in user_warnings[0].message


def test_import_bundle_maps_sound_classification_by_fields(db: Session) -> None:
    wrong_sound, status, project, uploader = _seed_import_context(db)
    target_sound = SoundClassification(
        soundscape_component="Anthrophony",
        sound_type=f"Engine-{uuid.uuid4().hex[:4]}",
    )
    db.add(target_sound)
    db.commit()
    db.refresh(target_sound)

    bundle_bytes = _build_bundle_bytes(
        sound_id=wrong_sound.sound_id,
        review_status_name=status.name,
        sound_classifications=[
            {
                "sound_id": wrong_sound.sound_id,
                "soundscape_component": "anthrophony",
                "sound_type": target_sound.sound_type.lower(),
            }
        ],
    )
    result = _import_bundle_bytes(db, project=project, uploader=uploader, bundle_bytes=bundle_bytes)

    annotation = db.exec(
        select(Annotation)
        .join(Media, Media.media_id == Annotation.media_id)
        .join(MediaCollection, MediaCollection.media_id == Media.media_id)
        .where(MediaCollection.collection_id == result.collection_id)
    ).one()
    assert annotation.sound_id == target_sound.sound_id
    assert result.skipped_counts.sound_classifications == 1
    assert result.created_counts.sound_classifications == 0


def test_import_bundle_creates_missing_sound_classification(db: Session) -> None:
    _sound, status, project, uploader = _seed_import_context(db)
    unique_type = f"Whale-{uuid.uuid4().hex[:6]}"
    bundle_bytes = _build_bundle_bytes(
        sound_id=424242,
        review_status_name=status.name,
        sound_classifications=[
            {
                "sound_id": 424242,
                "soundscape_component": "Biophony",
                "sound_type": unique_type,
            }
        ],
    )
    result = _import_bundle_bytes(db, project=project, uploader=uploader, bundle_bytes=bundle_bytes)

    created_sc = db.exec(select(SoundClassification).where(SoundClassification.sound_type == unique_type)).one()
    annotation = db.exec(
        select(Annotation)
        .join(Media, Media.media_id == Annotation.media_id)
        .join(MediaCollection, MediaCollection.media_id == Media.media_id)
        .where(MediaCollection.collection_id == result.collection_id)
    ).one()
    assert annotation.sound_id == created_sc.sound_id
    assert result.created_counts.annotations == 1
    assert result.created_counts.sound_classifications == 1


def test_import_bundle_matches_license_by_name(db: Session) -> None:
    sound, status, project, uploader = _seed_import_context(db)
    lic = License(name=f"CC0-{uuid.uuid4().hex[:6]}", link="https://creativecommons.org/publicdomain/zero/1.0/")
    db.add(lic)
    db.commit()
    db.refresh(lic)

    bundle_bytes = _build_bundle_bytes(
        sound_id=sound.sound_id,
        review_status_name=status.name,
        license_name=lic.name.lower(),
    )
    result = _import_bundle_bytes(db, project=project, uploader=uploader, bundle_bytes=bundle_bytes)

    media = db.exec(
        select(Media).join(MediaCollection).where(MediaCollection.collection_id == result.collection_id)
    ).one()
    assert media.license_id == lic.license_id


def test_import_bundle_nulls_missing_iucn_get_with_warning(db: Session) -> None:
    sound, status, project, uploader = _seed_import_context(db)
    realm = IucnGet(pid=0, name=f"Realm-{uuid.uuid4().hex[:6]}", level=1)
    db.add(realm)
    db.commit()
    db.refresh(realm)

    bundle_bytes = _build_bundle_bytes(
        sound_id=sound.sound_id,
        review_status_name=status.name,
        realm_id=realm.iucn_get_id,
        biome_id=999991,
        functional_type_id=999992,
    )
    result = _import_bundle_bytes(db, project=project, uploader=uploader, bundle_bytes=bundle_bytes)

    site = db.exec(
        select(Site).join(SiteCollection).where(SiteCollection.collection_id == result.collection_id)
    ).one()
    assert site.realm_id == realm.iucn_get_id
    assert site.biome_id is None
    assert site.functional_type_id is None
    site_warnings = [w for w in result.warnings if w.resource_type == "site"]
    assert len(site_warnings) == 2
    assert any("biome_id=999991" in w.message for w in site_warnings)
    assert any("functional_type_id=999992" in w.message for w in site_warnings)


@pytest.mark.parametrize(
    ("patch_fn", "error_pattern"),
    [
        (
            lambda data: data["annotations"][0].__setitem__("taxon_id", 9999),
            "unknown taxon",
        ),
        (
            lambda data: data["media"][0].__setitem__("sensor_id", 9999),
            "unknown sensor",
        ),
        (
            lambda data: data["collection"].__setitem__("creator_id", 9999),
            "unknown user",
        ),
        (
            lambda data: data["annotations"][0].__setitem__("sound_id", 9999),
            "unknown sound_classification",
        ),
        (
            lambda data: (
                data["taxa"].extend([
                    {"taxon_id": 1, "col_species_id": "A"},
                    {"taxon_id": 1, "col_species_id": "B"},
                ]),
                data["manifest"]["counts"].__setitem__("taxa", 2),
            ),
            "Duplicate taxon_id",
        ),
    ],
)
def test_validate_bundle_payloads_rejects_unknown_references(patch_fn, error_pattern: str) -> None:
    content = _build_bundle_bytes(sound_id=1, review_status_name="approved")
    with zipfile.ZipFile(BytesIO(content)) as archive:
        data = {
            "manifest": json.loads(archive.read("manifest.json")),
            "checksums": json.loads(archive.read("checksums.json")),
            "collection": json.loads(archive.read("data/collection.json")),
            "sites": json.loads(archive.read("data/sites.json")),
            "media": json.loads(archive.read("data/media.json")),
            "annotations": json.loads(archive.read("data/annotations.json")),
            "reviews": json.loads(archive.read("data/reviews.json")),
            "labels": json.loads(archive.read("data/labels.json")),
            "taxa": json.loads(archive.read("data/taxa.json")),
            "sensors": json.loads(archive.read("data/sensors.json")),
            "users": json.loads(archive.read("data/users.json")),
            "sound_classifications": json.loads(archive.read("data/sound_classifications.json")),
        }

    patch_fn(data)
    with pytest.raises(HTTPException, match=error_pattern):
        offline_bundle_service._validate_bundle_payloads(
            manifest=data["manifest"],
            checksums=data["checksums"],
            collection_payload=data["collection"],
            sites_payload=data["sites"],
            media_payload=data["media"],
            annotations_payload=data["annotations"],
            reviews_payload=data["reviews"],
            labels_payload=data["labels"],
            taxa_payload=data["taxa"],
            sensors_payload=data["sensors"],
            users_payload=data["users"],
            sound_classifications_payload=data["sound_classifications"],
        )


def test_import_bundle_requires_lookup_files(db: Session) -> None:
    sound, status, project, uploader = _seed_import_context(db)
    content = _build_bundle_bytes(sound_id=sound.sound_id, review_status_name=status.name)
    with zipfile.ZipFile(BytesIO(content)) as src:
        files = {n: src.read(n) for n in src.namelist() if n not in {"data/taxa.json", "manifest.json", "checksums.json", "manifest.sig"}}
        manifest = json.loads(src.read("manifest.json"))
        checksums = {k: v for k, v in json.loads(src.read("checksums.json")).items() if k != "data/taxa.json"}
    stream = BytesIO()
    with zipfile.ZipFile(stream, "w", compression=zipfile.ZIP_DEFLATED) as dst:
        for name, raw in files.items():
            dst.writestr(name, raw)
        dst.writestr("checksums.json", json.dumps(checksums, separators=(",", ":")))
        dst.writestr("manifest.json", json.dumps(manifest, separators=(",", ":")))
        dst.writestr("manifest.sig", offline_bundle_service._compute_signature(manifest, checksums))

    with pytest.raises(HTTPException, match="Missing required bundle file: taxa.json"):
        _import_bundle_bytes(db, project=project, uploader=uploader, bundle_bytes=stream.getvalue())


def test_import_bundle_rejects_non_admin_uploader(db: Session) -> None:
    sound, status, project, uploader = _seed_import_context(db)
    user_role = db.exec(select(Role).where(Role.name == "User")).one()
    non_admin = _create_user(db, role_id=user_role.role_id)
    bundle_bytes = _build_bundle_bytes(sound_id=sound.sound_id, review_status_name=status.name)

    with pytest.raises(HTTPException, match="administrator permission"):
        _import_bundle_bytes(db, project=project, uploader=non_admin, bundle_bytes=bundle_bytes)


def test_export_then_import_round_trip_preserves_taxa_and_sensors(tmp_path: Path, db: Session) -> None:
    taxon = Taxon(
        col_species_id=f"ROUND-{uuid.uuid4().hex[:6]}",
        cached_scientific_name="Turdus merula",
        taxonomy_source="CatalogueOfLife-XR",
    )
    recorder = Recorder(name="RoundRec")
    mic = Microphone(name="RoundMic")
    sound = SoundClassification(soundscape_component="Biophony", sound_type=f"Call-{uuid.uuid4().hex[:4]}")
    status = AnnotationReviewStatus(name=f"rt-{uuid.uuid4().hex[:6]}")
    project = Project(name=f"RT {uuid.uuid4().hex[:6]}", url=f"https://rt-{uuid.uuid4().hex[:6]}.example", creator_id=1)
    db.add_all([taxon, recorder, mic, sound, status, project])
    db.flush()

    sensor = Sensor(
        name="RoundSensor",
        sensor_type="audio",
        recorder_id=recorder.recorder_id,
        microphone_id=mic.microphone_id,
    )
    collection = Collection(name=f"RoundCol {uuid.uuid4().hex[:6]}", creator_id=1)
    db.add_all([sensor, collection])
    db.flush()

    content = b"round-trip-audio"
    _write_media_file(collection.collection_id, 2, "rt.wav", content)
    audio_setting = AudioSetting(sampling_rate_hz=44100, duration_s=1.0, channel_num=1)
    db.add(audio_setting)
    db.flush()
    media = Media(
        media_type="audio",
        directory=2,
        filename="rt.wav",
        name="rt.wav",
        size_b=len(content),
        md5_hash=hashlib.md5(content).hexdigest(),
        uploader_id=1,
        creator_id=1,
        sensor_id=sensor.sensor_id,
        audio_setting_id=audio_setting.audio_setting_id,
    )
    db.add(media)
    db.flush()
    db.add(MediaCollection(media_id=media.media_id, collection_id=collection.collection_id, added_by=1))
    annotation = Annotation(
        media_id=media.media_id,
        creator_id=1,
        sound_id=sound.sound_id,
        taxon_id=taxon.taxon_id,
        min_x=0.0,
        max_x=0.5,
        min_y=0.0,
        max_y=500.0,
    )
    db.add(annotation)
    db.commit()

    bundle_path = tmp_path / "round-trip.zip"
    offline_bundle_service.export_collection_bundle(db, collection.collection_id, output_path=bundle_path)

    uploader = db.get(User, 1)
    assert uploader is not None
    result = _import_bundle_bytes(
        db,
        project=project,
        uploader=uploader,
        bundle_bytes=bundle_path.read_bytes(),
    )

    assert result.skipped_counts.taxa == 1
    assert result.skipped_counts.sensors == 1
    assert result.skipped_counts.sound_classifications == 1
    assert result.created_counts.taxa == 0
    assert result.created_counts.sensors == 0
    assert result.created_counts.sound_classifications == 0


def test_import_bundle_aggregates_repeated_missing_license_and_iucn_warnings(
    db: Session,
    tmp_path: Path,
) -> None:
    sound, _status, project, uploader = _seed_import_context(db)
    site_1_uuid = str(uuid.uuid4())
    site_2_uuid = str(uuid.uuid4())
    m1_uuid = str(uuid.uuid4())
    m2_uuid = str(uuid.uuid4())
    col_uuid = str(uuid.uuid4())
    result = offline_bundle_service._import_bundle_payloads(
        db,
        project_id=project.project_id,
        current_user=uploader,
        manifest={"collection_uuid": col_uuid},
        collection_payload={"uuid": col_uuid, "name": "Aggregated Warnings"},
        sites_payload=[
            {"uuid": site_1_uuid, "name": "S1", "biome_id": 888881},
            {"uuid": site_2_uuid, "name": "S2", "biome_id": 888881},
        ],
        media_payload=[
            {
                "uuid": m1_uuid,
                "media_type": "audio",
                "is_metadata": True,
                "license_name": "Shared-Missing-Lic",
            },
            {
                "uuid": m2_uuid,
                "media_type": "audio",
                "is_metadata": True,
                "license_name": "Shared-Missing-Lic",
            },
        ],
        annotations_payload=[],
        reviews_payload=[],
        labels_payload=[],
        taxa_payload=[],
        sensors_payload=[],
        users_payload=[],
        sound_classifications_payload=[
            {"sound_id": sound.sound_id, "soundscape_component": sound.soundscape_component, "sound_type": sound.sound_type}
        ],
        extracted_root=tmp_path,
        commit=False,
    )

    site_warnings = [w for w in result.warnings if w.resource_type == "site"]
    media_warnings = [w for w in result.warnings if w.resource_type == "media"]
    assert len(site_warnings) == 1
    assert "biome_id=888881" in site_warnings[0].message and "2 site(s)" in site_warnings[0].message
    assert len(media_warnings) == 1
    assert "Shared-Missing-Lic" in media_warnings[0].message and "2 media item(s)" in media_warnings[0].message


def test_import_bundle_deduplicates_shared_device_counts_across_sensors(
    db: Session,
    tmp_path: Path,
) -> None:
    _sound, _status, project, uploader = _seed_import_context(db)
    shared_recorder = Recorder(name="SharedRec")
    db.add(shared_recorder)
    db.flush()
    mic_1_uuid = uuid.uuid4()
    mic_2_uuid = uuid.uuid4()
    col_uuid = str(uuid.uuid4())
    result = offline_bundle_service._import_bundle_payloads(
        db,
        project_id=project.project_id,
        current_user=uploader,
        manifest={"collection_uuid": col_uuid},
        collection_payload={"uuid": col_uuid, "name": "Dedup Devices"},
        sites_payload=[],
        media_payload=[],
        annotations_payload=[],
        reviews_payload=[],
        labels_payload=[],
        taxa_payload=[],
        sensors_payload=[
            {
                "sensor_id": 1,
                "uuid": uuid.uuid4(),
                "name": "S1",
                "sensor_type": "audio",
                "recorder": {"uuid": shared_recorder.uuid, "name": "SharedRec"},
                "microphone": {"uuid": mic_1_uuid, "name": "Mic1"},
                "camera": None,
                "lens": None,
            },
            {
                "sensor_id": 2,
                "uuid": uuid.uuid4(),
                "name": "S2",
                "sensor_type": "audio",
                "recorder": {"uuid": shared_recorder.uuid, "name": "SharedRec"},
                "microphone": {"uuid": mic_2_uuid, "name": "Mic2"},
                "camera": None,
                "lens": None,
            },
        ],
        users_payload=[],
        sound_classifications_payload=[],
        extracted_root=tmp_path,
        commit=False,
    )

    assert result.created_counts.sensors == 2
    assert result.created_counts.devices == 2
    assert result.skipped_counts.devices == 1


def test_import_bundle_creates_missing_device_associations_and_preserves_existing_notes(
    db: Session,
    tmp_path: Path,
) -> None:
    _sound, _status, project, uploader = _seed_import_context(db)
    existing_rec = Recorder(name=f"AssocExistingRec-{uuid.uuid4().hex[:6]}")
    existing_mic = Microphone(name=f"AssocExistingMic-{uuid.uuid4().hex[:6]}")
    db.add_all([existing_rec, existing_mic])
    db.flush()
    db.add(
        RecorderMicrophone(
            recorder_id=existing_rec.recorder_id,
            microphone_id=existing_mic.microphone_id,
            notes="Keep existing bundle note",
        )
    )
    db.flush()

    new_rec_uuid = uuid.uuid4()
    new_mic_uuid = uuid.uuid4()
    new_cam_uuid = uuid.uuid4()
    new_lens_uuid = uuid.uuid4()
    col_uuid = str(uuid.uuid4())

    result = offline_bundle_service._import_bundle_payloads(
        db,
        project_id=project.project_id,
        current_user=uploader,
        manifest={"collection_uuid": col_uuid},
        collection_payload={"uuid": col_uuid, "name": "Device Associations Bundle"},
        sites_payload=[],
        media_payload=[],
        annotations_payload=[],
        reviews_payload=[],
        labels_payload=[],
        taxa_payload=[],
        sensors_payload=[
            {
                "sensor_id": 1,
                "uuid": uuid.uuid4(),
                "name": "ExistingPairSensor",
                "sensor_type": "audio",
                "recorder": {"uuid": existing_rec.uuid, "name": existing_rec.name},
                "microphone": {"uuid": existing_mic.uuid, "name": existing_mic.name},
                "camera": None,
                "lens": None,
            },
            {
                "sensor_id": 2,
                "uuid": uuid.uuid4(),
                "name": "NewAudioSensorA",
                "sensor_type": "audio",
                "serial_number": "SN-A",
                "recorder": {"uuid": new_rec_uuid, "name": f"NewRec-{uuid.uuid4().hex[:6]}"},
                "microphone": {"uuid": new_mic_uuid, "name": f"NewMic-{uuid.uuid4().hex[:6]}"},
                "camera": None,
                "lens": None,
            },
            {
                "sensor_id": 3,
                "uuid": uuid.uuid4(),
                "name": "NewAudioSensorB",
                "sensor_type": "audio",
                "serial_number": "SN-B",
                "recorder": {"uuid": new_rec_uuid, "name": f"NewRec-{uuid.uuid4().hex[:6]}"},
                "microphone": {"uuid": new_mic_uuid, "name": f"NewMic-{uuid.uuid4().hex[:6]}"},
                "camera": None,
                "lens": None,
            },
            {
                "sensor_id": 4,
                "uuid": uuid.uuid4(),
                "name": "NewPhotoSensor",
                "sensor_type": "photo",
                "recorder": None,
                "microphone": None,
                "camera": {"uuid": new_cam_uuid, "name": f"NewCam-{uuid.uuid4().hex[:6]}"},
                "lens": {"uuid": new_lens_uuid, "name": f"NewLens-{uuid.uuid4().hex[:6]}"},
            },
        ],
        users_payload=[],
        sound_classifications_payload=[],
        extracted_root=tmp_path,
        commit=False,
    )

    assert result.created_counts.sensors == 4

    existing_link = db.get(RecorderMicrophone, (existing_rec.recorder_id, existing_mic.microphone_id))
    assert existing_link is not None
    assert existing_link.notes == "Keep existing bundle note"

    new_rec = db.exec(select(Recorder).where(Recorder.uuid == new_rec_uuid)).one()
    new_mic = db.exec(select(Microphone).where(Microphone.uuid == new_mic_uuid)).one()
    new_audio_link = db.get(RecorderMicrophone, (new_rec.recorder_id, new_mic.microphone_id))
    assert new_audio_link is not None
    assert new_audio_link.notes is None

    new_cam = db.exec(select(Camera).where(Camera.uuid == new_cam_uuid)).one()
    new_lens = db.exec(select(Lens).where(Lens.uuid == new_lens_uuid)).one()
    new_photo_link = db.get(CameraLens, (new_cam.camera_id, new_lens.lens_id))
    assert new_photo_link is not None
    assert new_photo_link.notes is None


def test_export_collection_bundle_rejects_unidentifiable_taxon(
    tmp_path: Path,
    db: Session,
) -> None:
    dirty_taxon = Taxon(cached_scientific_name=None, taxonomy_source="CatalogueOfLife-XR")
    sound = SoundClassification(soundscape_component="Biophony", sound_type=f"Dirty-{uuid.uuid4().hex[:4]}")
    collection = Collection(name=f"DirtyTaxon {uuid.uuid4().hex[:6]}", creator_id=1)
    db.add_all([dirty_taxon, sound, collection])
    db.flush()

    media = Media(media_type="audio", is_metadata=True, name="meta.wav", uploader_id=1, creator_id=1)
    db.add(media)
    db.flush()
    db.add(MediaCollection(media_id=media.media_id, collection_id=collection.collection_id, added_by=1))
    db.add(
        Annotation(
            media_id=media.media_id,
            creator_id=1,
            sound_id=sound.sound_id,
            taxon_id=dirty_taxon.taxon_id,
            min_x=0.0,
            max_x=0.5,
            min_y=0.0,
            max_y=500.0,
        )
    )
    db.commit()

    with pytest.raises(HTTPException, match="cannot be exported"):
        offline_bundle_service.export_collection_bundle(
            db,
            collection.collection_id,
            output_path=tmp_path / "dirty.zip",
        )


def test_import_bundle_treats_no_col_id_taxon_with_scientific_name_as_custom(db: Session) -> None:
    sound, status, project, uploader = _seed_import_context(db)
    sci_name = f"Legacy Custom {uuid.uuid4().hex[:6]}"
    bundle_bytes = _build_bundle_bytes(
        sound_id=sound.sound_id,
        review_status_name=status.name,
        taxon_id=321,
        taxa=[
            {
                "taxon_id": 321,
                "cached_scientific_name": sci_name,
                "taxonomy_source": "CatalogueOfLife",
            }
        ],
    )
    result = _import_bundle_bytes(db, project=project, uploader=uploader, bundle_bytes=bundle_bytes)

    created = db.exec(select(Taxon).where(Taxon.cached_scientific_name == sci_name)).one()
    assert created.taxonomy_source == "custom"
    assert result.created_counts.taxa == 1





