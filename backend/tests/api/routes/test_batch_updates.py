"""Integration tests for batch PATCH endpoints."""

from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.core.config import settings
from app.core.security import create_access_token
from app.models import (
    Annotation,
    AnnotationReview,
    AnnotationReviewStatus,
    Camera,
    Collection,
    CollectionContributor,
    CollectionTaxon,
    IucnGet,
    Lens,
    Media,
    MediaCollection,
    Permission,
    Project,
    ProjectCollection,
    Role,
    Sensor,
    Site,
    SiteCollection,
    SoundClassification,
    Task,
    Taxon,
    User,
    UserPermission,
)
from app.models.media import AudioSetting, PhotoSetting
from tests.utils.utils import random_lower_string


def _auth_headers(user: User) -> dict[str, str]:
    token = create_access_token(user.user_id, expires_delta=timedelta(minutes=30))
    return {"Authorization": f"Bearer {token}"}


def _create_user(db: Session, *, role_name: str = "User") -> User:
    role = db.exec(select(Role).where(Role.name == role_name)).one()
    user = User(
        role_id=role.role_id,
        username=f"bu_{random_lower_string()[:8]}",
        password="hashed",
        name="Batch Tester",
        email=f"{random_lower_string()[:8]}@batch.test",
        active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _grant_perm(
    db: Session,
    user: User,
    project: Project,
    perm_name: str,
    collection: Collection | None = None,
) -> None:
    perm = db.exec(select(Permission).where(Permission.name == perm_name)).one()
    db.add(
        UserPermission(
            user_id=user.user_id,
            project_id=project.project_id,
            collection_id=collection.collection_id if collection else None,
            permission_id=perm.permission_id,
        )
    )
    db.commit()


def _create_project_with_collection(
    db: Session,
    creator: User,
    *,
    public_project: bool = False,
    public_collection: bool = False,
) -> tuple[Project, Collection]:
    project = Project(
        name=f"proj_{random_lower_string()[:8]}",
        url="https://example.com",
        creator_id=creator.user_id,
        public=public_project,
    )
    db.add(project)
    db.commit()
    db.refresh(project)

    collection = Collection(
        name=f"col_{random_lower_string()[:8]}",
        creator_id=creator.user_id,
        public_access=public_collection,
    )
    db.add(collection)
    db.commit()
    db.refresh(collection)

    db.add(ProjectCollection(project_id=project.project_id, collection_id=collection.collection_id))
    db.commit()
    return project, collection


def _create_audio_media(
    db: Session,
    creator: User,
    collection: Collection,
    *,
    is_metadata: bool = False,
    medium: str | None = "Air",
    note: str | None = "initial note",
    media_type: str = "audio",
) -> Media:
    audio_setting_id: int | None = None
    photo_setting_id: int | None = None
    if media_type == "audio":
        audio_setting = AudioSetting(
            sampling_rate_hz=16000,
            bit_depth=16,
            channel_num=1,
            duration_s=5.0,
        )
        db.add(audio_setting)
        db.commit()
        db.refresh(audio_setting)
        audio_setting_id = audio_setting.audio_setting_id
    elif media_type == "photo":
        photo_setting = PhotoSetting(
            exposure_ms=10.0,
            aperture=2.8,
            iso=100,
        )
        db.add(photo_setting)
        db.commit()
        db.refresh(photo_setting)
        photo_setting_id = photo_setting.photo_setting_id

    media = Media(
        media_type=media_type,
        is_metadata=is_metadata,
        filename=f"{random_lower_string()[:8]}.wav",
        directory=1,
        medium=medium,
        note=note,
        audio_setting_id=audio_setting_id,
        photo_setting_id=photo_setting_id,
        uploader_id=creator.user_id,
        creator_id=creator.user_id,
    )
    db.add(media)
    db.commit()
    db.refresh(media)
    db.add(
        MediaCollection(
            media_id=media.media_id,
            collection_id=collection.collection_id,
            added_by=creator.user_id,
        )
    )
    db.commit()
    return media


def test_batch_update_media_preserves_untouched_and_is_atomic(
    client: TestClient,
    db: Session,
) -> None:
    user = _create_user(db)
    project, col_rw = _create_project_with_collection(db, user)
    col_ro = Collection(name=f"col_ro_{random_lower_string()[:6]}", creator_id=user.user_id)
    db.add(col_ro)
    db.commit()
    db.refresh(col_ro)
    db.add(ProjectCollection(project_id=project.project_id, collection_id=col_ro.collection_id))
    db.commit()

    _grant_perm(db, user, project, "media:write", collection=col_rw)
    _grant_perm(db, user, project, "media:read", collection=col_ro)

    m1 = _create_audio_media(db, user, col_rw, is_metadata=True, medium="Air", note="keep1")
    m2 = _create_audio_media(db, user, col_rw, is_metadata=True, medium="Water", note="keep2")
    m_ro = _create_audio_media(db, user, col_ro, is_metadata=True, medium="Air", note="ro")
    photo = _create_audio_media(db, user, col_rw, media_type="photo", medium=None, note="pic")

    cam = Camera(name=f"cam_dev_{random_lower_string()[:6]}")
    lens = Lens(name=f"lens_dev_{random_lower_string()[:6]}")
    db.add_all([cam, lens])
    db.commit()
    db.refresh(cam)
    db.refresh(lens)
    photo_sensor = Sensor(
        name=f"cam_{random_lower_string()[:6]}",
        sensor_type="photo",
        camera_id=cam.camera_id,
        lens_id=lens.lens_id,
    )
    db.add(photo_sensor)
    db.commit()
    db.refresh(photo_sensor)

    url = f"{settings.API_V1_STR}/media?project_id={project.project_id}"

    # Empty updates -> 422
    assert (
        client.patch(url, json={"media_ids": [m1.media_id], "updates": {}}, headers=_auth_headers(user)).status_code
        == 422
    )

    # Unauthorized row mixed in -> 403 and m1 stays untouched
    r_forbidden = client.patch(
        url,
        json={"media_ids": [m1.media_id, m_ro.media_id], "updates": {"note": "rolled back"}},
        headers=_auth_headers(user),
    )
    assert r_forbidden.status_code == 403
    db.refresh(m1)
    assert m1.note == "keep1"

    # Missing ID mixed in -> 404 and m1 stays untouched
    r_missing = client.patch(
        url,
        json={"media_ids": [m1.media_id, 99999999], "updates": {"note": "rolled back"}},
        headers=_auth_headers(user),
    )
    assert r_missing.status_code == 404
    db.refresh(m1)
    assert m1.note == "keep1"

    # Photo in batch rejects audio-only fields -> 422
    assert (
        client.patch(
            url,
            json={"media_ids": [m1.media_id, photo.media_id], "updates": {"recording_gain_db": 12}},
            headers=_auth_headers(user),
        ).status_code
        == 422
    )

    # Sensor type mismatch -> 422 and rollback
    assert (
        client.patch(
            url,
            json={"media_ids": [m1.media_id], "updates": {"sensor_id": photo_sensor.sensor_id, "doi": "10.1/x"}},
            headers=_auth_headers(user),
        ).status_code
        == 422
    )
    # Non-nullable single-edit required fields reject explicit null -> 422
    assert (
        client.patch(
            url,
            json={"media_ids": [m1.media_id], "updates": {"sensor_id": None}},
            headers=_auth_headers(user),
        ).status_code
        == 422
    )
    assert (
        client.patch(
            url,
            json={"media_ids": [m1.media_id], "updates": {"recording_gain_db": None}},
            headers=_auth_headers(user),
        ).status_code
        == 422
    )
    # Non-existent site_id / license_id -> 422 and rollback
    assert (
        client.patch(
            url,
            json={"media_ids": [m1.media_id], "updates": {"site_id": 99999999}},
            headers=_auth_headers(user),
        ).status_code
        == 422
    )
    assert (
        client.patch(
            url,
            json={"media_ids": [m1.media_id], "updates": {"license_id": 99999999}},
            headers=_auth_headers(user),
        ).status_code
        == 422
    )
    db.refresh(m1)
    assert m1.doi is None

    # Valid batch update sets medium & clears note cleanly while preserving existing fields
    r_ok = client.patch(
        url,
        json={
            "media_ids": [m1.media_id, m2.media_id],
            "updates": {"medium": "Air", "note": None, "sampling_rate_hz": 48000},
        },
        headers=_auth_headers(user),
    )
    assert r_ok.status_code == 200
    assert r_ok.json()["data"] == {"updated_count": 2}
    db.refresh(m1)
    db.refresh(m2)
    assert m1.medium == "Air" and m2.medium == "Air"
    assert m1.note is None and m2.note is None
    assert m1.audio_setting.sampling_rate_hz == 48000
    assert m2.audio_setting.sampling_rate_hz == 48000

    # Non-metadata audio file rejects technical audio setting change -> 422
    file_audio = _create_audio_media(db, user, col_rw, is_metadata=False)
    assert (
        client.patch(
            url,
            json={"media_ids": [file_audio.media_id], "updates": {"sampling_rate_hz": 44100}},
            headers=_auth_headers(user),
        ).status_code
        == 422
    )


def test_batch_update_annotations_and_mixed_media_rules(
    client: TestClient,
    db: Session,
) -> None:
    user = _create_user(db)
    other = _create_user(db)
    project, col = _create_project_with_collection(db, user)
    _grant_perm(db, user, project, "annotation:write_own", collection=col)

    sound = db.exec(select(SoundClassification)).first()
    if sound is None:
        sound = SoundClassification(sound_id=1, sound_type="animal", soundscape_component="biophony")
        db.add(sound)
        db.commit()
        db.refresh(sound)

    taxon = Taxon(
        scientific_name=f"Turdus_{random_lower_string()[:6]}",
        common_name="Thrush",
        genus="Turdus",
    )
    db.add(taxon)
    db.commit()
    db.refresh(taxon)

    audio = _create_audio_media(db, user, col)
    photo = _create_audio_media(db, user, col, media_type="photo")

    ann_1 = Annotation(
        media_id=audio.media_id,
        min_x=1.0,
        max_x=2.0,
        min_y=100.0,
        max_y=1000.0,
        sound_id=sound.sound_id,
        sound_distance_m=15,
        distance_not_estimable=False,
        creator_id=user.user_id,
        creator_type="user",
        creation_date=datetime.now(UTC),
    )
    ann_other = Annotation(
        media_id=audio.media_id,
        min_x=3.0,
        max_x=4.0,
        min_y=100.0,
        max_y=1000.0,
        sound_id=sound.sound_id,
        creator_id=other.user_id,
        creator_type="user",
        creation_date=datetime.now(UTC),
    )
    ann_photo = Annotation(
        media_id=photo.media_id,
        object_type="organism",
        min_x=10.0,
        max_x=20.0,
        min_y=10.0,
        max_y=20.0,
        creator_id=user.user_id,
        creator_type="user",
        creation_date=datetime.now(UTC),
    )
    db.add_all([ann_1, ann_other, ann_photo])
    db.commit()
    db.refresh(ann_1)
    db.refresh(ann_other)
    db.refresh(ann_photo)

    url = f"{settings.API_V1_STR}/annotations?project_id={project.project_id}"

    # Missing edit permission on ann_other -> 403 and ann_1 untouched
    assert (
        client.patch(
            url,
            json={"annotation_ids": [ann_1.annotation_id, ann_other.annotation_id], "updates": {"comments": "no"}},
            headers=_auth_headers(user),
        ).status_code
        == 403
    )
    db.refresh(ann_1)
    assert ann_1.comments is None

    # Grant full annotation:write -> photo in mixed batch rejects audio-only sound_id (422)
    _grant_perm(db, user, project, "annotation:write", collection=col)
    assert (
        client.patch(
            url,
            json={"annotation_ids": [ann_1.annotation_id, ann_photo.annotation_id], "updates": {"sound_id": sound.sound_id}},
            headers=_auth_headers(user),
        ).status_code
        == 422
    )

    # Non-nullable boolean field reference=None rejects with 422 (no 500 NotNullViolation)
    assert (
        client.patch(
            url,
            json={"annotation_ids": [ann_1.annotation_id, ann_photo.annotation_id], "updates": {"reference": None}},
            headers=_auth_headers(user),
        ).status_code
        == 422
    )
    db.refresh(ann_1)
    assert ann_1.reference is False

    # Common fields work across mixed audio + photo annotations
    r_mixed = client.patch(
        url,
        json={
            "annotation_ids": [ann_1.annotation_id, ann_photo.annotation_id],
            "updates": {"taxon_id": taxon.taxon_id, "uncertain": True, "reference": True},
        },
        headers=_auth_headers(user),
    )
    assert r_mixed.status_code == 200
    assert r_mixed.json()["data"] == {"updated_count": 2}

    # Audio-only update with distance_not_estimable=True clears sound_distance_m
    r_audio = client.patch(
        url,
        json={
            "annotation_ids": [ann_1.annotation_id, ann_other.annotation_id],
            "updates": {"distance_not_estimable": True, "comments": "batch-checked"},
        },
        headers=_auth_headers(user),
    )
    assert r_audio.status_code == 200
    db.refresh(ann_1)
    db.refresh(ann_other)
    assert ann_1.sound_distance_m is None
    assert ann_1.distance_not_estimable is True
    assert ann_1.taxon_id == taxon.taxon_id
    assert ann_other.comments == "batch-checked"


def test_batch_update_sites_geo_and_iucn_rules(
    client: TestClient,
    db: Session,
) -> None:
    user = _create_user(db)
    project, col = _create_project_with_collection(db, user)
    _grant_perm(db, user, project, "site:write", collection=col)

    realm = IucnGet(pid=0, name=f"Realm_{random_lower_string()[:5]}", level=1)
    db.add(realm)
    db.commit()
    db.refresh(realm)
    biome = IucnGet(pid=realm.iucn_get_id, name=f"Biome_{random_lower_string()[:5]}", level=2)
    db.add(biome)
    db.commit()
    db.refresh(biome)

    site_adm = Site(name=f"site_a_{random_lower_string()[:5]}", creator_id=user.user_id)
    site_coords = Site(
        name=f"site_c_{random_lower_string()[:5]}",
        creator_id=user.user_id,
        longitude=10.5,
        latitude=20.5,
    )
    db.add_all([site_adm, site_coords])
    db.commit()
    db.refresh(site_adm)
    db.refresh(site_coords)
    db.add_all([
        SiteCollection(site_id=site_adm.site_id, collection_id=col.collection_id),
        SiteCollection(site_id=site_coords.site_id, collection_id=col.collection_id),
    ])
    db.commit()

    url = f"{settings.API_V1_STR}/sites?project_id={project.project_id}"

    # Missing required project_id -> 422
    assert (
        client.patch(
            f"{settings.API_V1_STR}/sites",
            json={"site_ids": [site_adm.site_id], "updates": {"topography_m": 10.0}},
            headers=_auth_headers(user),
        ).status_code
        == 422
    )

    # User without site:write in this project -> 403 and sites unchanged
    outsider = _create_user(db)
    _grant_perm(db, outsider, project, "site:read", collection=col)
    assert (
        client.patch(
            url,
            json={"site_ids": [site_adm.site_id, site_coords.site_id], "updates": {"topography_m": 99.0}},
            headers=_auth_headers(outsider),
        ).status_code
        == 403
    )
    db.refresh(site_adm)
    assert site_adm.topography_m is None

    # Administrative region update rejected if any selected site has coordinates -> 422
    assert (
        client.patch(
            url,
            json={"site_ids": [site_adm.site_id, site_coords.site_id], "updates": {"iho_id": 1}},
            headers=_auth_headers(user),
        ).status_code
        == 422
    )

    # IUCN biome updates derive realm_id cleanly across both sites
    r_ok = client.patch(
        url,
        json={
            "site_ids": [site_adm.site_id, site_coords.site_id],
            "updates": {"biome_id": biome.iucn_get_id, "topography_m": 250.0},
        },
        headers=_auth_headers(user),
    )
    assert r_ok.status_code == 200
    assert r_ok.json()["data"] == {"updated_count": 2}
    db.refresh(site_adm)
    db.refresh(site_coords)
    assert site_adm.realm_id == realm.iucn_get_id
    assert site_coords.biome_id == biome.iucn_get_id
    assert site_adm.topography_m == 250.0


def test_batch_update_reviews_updates_status_and_marks_tasks(
    client: TestClient,
    db: Session,
) -> None:
    reviewer = _create_user(db)
    project, col = _create_project_with_collection(db, reviewer)
    _grant_perm(db, reviewer, project, "review:write_own", collection=col)

    corrected = db.exec(
        select(AnnotationReviewStatus).where(AnnotationReviewStatus.name == "Corrected")
    ).first()
    if corrected is None:
        corrected = AnnotationReviewStatus(name="Corrected")
        db.add(corrected)
        db.commit()
        db.refresh(corrected)

    accepted = db.exec(
        select(AnnotationReviewStatus).where(AnnotationReviewStatus.name == "Accepted")
    ).first()
    if accepted is None:
        accepted = AnnotationReviewStatus(name="Accepted")
        db.add(accepted)
        db.commit()
        db.refresh(accepted)

    sound = db.exec(select(SoundClassification)).first()
    if sound is None:
        sound = SoundClassification(sound_id=1, sound_type="animal", soundscape_component="biophony")
        db.add(sound)
        db.commit()
        db.refresh(sound)

    taxon = Taxon(
        scientific_name=f"Parus_{random_lower_string()[:6]}",
        common_name="Tit",
        genus="Parus",
    )
    db.add(taxon)
    db.commit()
    db.refresh(taxon)

    audio = _create_audio_media(db, reviewer, col)
    ann_1 = Annotation(
        media_id=audio.media_id,
        min_x=0.0,
        max_x=1.0,
        min_y=10.0,
        max_y=100.0,
        sound_id=sound.sound_id,
        creator_id=reviewer.user_id,
        creator_type="user",
    )
    ann_2 = Annotation(
        media_id=audio.media_id,
        min_x=2.0,
        max_x=3.0,
        min_y=10.0,
        max_y=100.0,
        sound_id=sound.sound_id,
        creator_id=reviewer.user_id,
        creator_type="user",
    )
    db.add_all([ann_1, ann_2])
    db.commit()
    db.refresh(ann_1)
    db.refresh(ann_2)

    rv_1 = AnnotationReview(
        annotation_id=ann_1.annotation_id,
        reviewer_id=reviewer.user_id,
        annotation_review_status_id=corrected.annotation_review_status_id,
        taxon_id=taxon.taxon_id,
    )
    rv_2 = AnnotationReview(
        annotation_id=ann_2.annotation_id,
        reviewer_id=reviewer.user_id,
        annotation_review_status_id=corrected.annotation_review_status_id,
        taxon_id=taxon.taxon_id,
    )
    other_reviewer = _create_user(db)
    rv_other = AnnotationReview(
        annotation_id=ann_1.annotation_id,
        reviewer_id=other_reviewer.user_id,
        annotation_review_status_id=corrected.annotation_review_status_id,
        taxon_id=taxon.taxon_id,
        note="keep-other",
    )
    task_1 = Task(
        type="annotation",
        status="assigned",
        assigner_id=reviewer.user_id,
        assignee_id=reviewer.user_id,
        annotation_id=ann_1.annotation_id,
        media_id=audio.media_id,
    )
    db.add_all([rv_1, rv_2, rv_other, task_1])
    db.commit()

    url = f"{settings.API_V1_STR}/reviews?project_id={project.project_id}"

    # Reviewer with review:write_own cannot edit another reviewer's review -> 403 and own review stays untouched
    assert (
        client.patch(
            url,
            json={
                "items": [
                    {"annotation_id": ann_1.annotation_id, "reviewer_id": reviewer.user_id},
                    {"annotation_id": ann_1.annotation_id, "reviewer_id": other_reviewer.user_id},
                ],
                "updates": {"note": "hijacked"},
            },
            headers=_auth_headers(reviewer),
        ).status_code
        == 403
    )
    db.refresh(rv_1)
    assert rv_1.note is None
    db.refresh(rv_other)
    assert rv_other.note == "keep-other"
    r_ok = client.patch(
        url,
        json={
            "items": [
                {"annotation_id": ann_1.annotation_id, "reviewer_id": reviewer.user_id},
                {"annotation_id": ann_2.annotation_id, "reviewer_id": reviewer.user_id},
            ],
            "updates": {
                "annotation_review_status_id": accepted.annotation_review_status_id,
                "note": "Verified ok",
            },
        },
        headers=_auth_headers(reviewer),
    )
    assert r_ok.status_code == 200
    assert r_ok.json()["data"] == {"updated_count": 2}
    db.refresh(rv_1)
    db.refresh(rv_2)
    db.refresh(task_1)
    assert rv_1.annotation_review_status_id == accepted.annotation_review_status_id
    assert rv_1.taxon_id is None
    assert rv_2.note == "Verified ok"
    assert task_1.status == "reviewed"


def test_batch_update_collections_projects_and_users(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    db: Session,
) -> None:
    manager = _create_user(db)
    target_user = _create_user(db)
    project_pub, col_1 = _create_project_with_collection(db, manager, public_project=True)
    _project_priv, col_2 = _create_project_with_collection(db, manager, public_project=False)

    _grant_perm(db, manager, project_pub, "project:write")
    _grant_perm(db, manager, _project_priv, "collection:write", collection=col_2)
    _grant_perm(db, target_user, project_pub, "collection:read", collection=col_1)

    # Non-manager and out-of-scope manager blocked from collections batch update -> 403
    assert (
        client.patch(
            f"{settings.API_V1_STR}/collections",
            json={"collection_ids": [col_1.collection_id], "updates": {"doi": "10.0/x"}},
            headers=_auth_headers(target_user),
        ).status_code
        == 403
    )
    other_manager = _create_user(db)
    _project_other, col_other = _create_project_with_collection(db, other_manager, public_project=False)
    _grant_perm(db, other_manager, _project_other, "collection:write", collection=col_other)
    assert (
        client.patch(
            f"{settings.API_V1_STR}/collections",
            json={"collection_ids": [col_1.collection_id], "updates": {"doi": "10.0/y"}},
            headers=_auth_headers(other_manager),
        ).status_code
        == 403
    )

    # 1. Collections: blocked when setting public_access=True in a private project
    assert (
        client.patch(
            f"{settings.API_V1_STR}/collections",
            json={"collection_ids": [col_1.collection_id, col_2.collection_id], "updates": {"public_access": True}},
            headers=_auth_headers(manager),
        ).status_code
        == 400
    )

    r_col = client.patch(
        f"{settings.API_V1_STR}/collections",
        json={"collection_ids": [col_1.collection_id, col_2.collection_id], "updates": {"public_tags": True, "doi": "10.2/c"}},
        headers=_auth_headers(manager),
    )
    assert r_col.status_code == 200
    assert r_col.json()["data"] == {"updated_count": 2}
    db.refresh(col_1)
    db.refresh(col_2)
    assert col_1.public_tags is True and col_2.doi == "10.2/c"

    # 2. Projects: non-writer rejected (403); writer can update; private blocked if public collection exists (400)
    col_1.public_access = True
    db.add(col_1)
    db.commit()

    assert (
        client.patch(
            f"{settings.API_V1_STR}/projects",
            json={"project_ids": [project_pub.project_id, _project_priv.project_id], "updates": {"doi": "10.3/p"}},
            headers=_auth_headers(manager),
        ).status_code
        == 403
    )

    assert (
        client.patch(
            f"{settings.API_V1_STR}/projects",
            json={"project_ids": [project_pub.project_id], "updates": {"public": False}},
            headers=_auth_headers(manager),
        ).status_code
        == 400
    )

    r_proj = client.patch(
        f"{settings.API_V1_STR}/projects",
        json={"project_ids": [project_pub.project_id], "updates": {"doi": "https://doi.org/10.5/p"}},
        headers=_auth_headers(manager),
    )
    assert r_proj.status_code == 200
    db.refresh(project_pub)
    assert project_pub.doi == "https://doi.org/10.5/p"

    # 3. Users: manager updates target_user, cannot deactivate self (400)
    r_user_self = client.patch(
        f"{settings.API_V1_STR}/users",
        json={"user_ids": [manager.user_id], "updates": {"active": False}},
        headers=superuser_token_headers,
    )
    assert r_user_self.status_code == 200  # superuser deactivating manager succeeds
    db.refresh(manager)
    assert manager.active is False
    manager.active = True
    db.add(manager)
    db.commit()

    superuser = db.exec(select(User).where(User.username == settings.FIRST_SUPERUSER)).one()

    r_self_block = client.patch(
        f"{settings.API_V1_STR}/users",
        json={"user_ids": [superuser.user_id], "updates": {"active": False}},
        headers=superuser_token_headers,
    )
    assert r_self_block.status_code == 400

    # Non-admin manager cannot edit admin, out-of-scope user, or themselves -> 403
    out_of_scope_user = _create_user(db)
    assert (
        client.patch(
            f"{settings.API_V1_STR}/users",
            json={"user_ids": [superuser.user_id], "updates": {"color": "#222222"}},
            headers=_auth_headers(manager),
        ).status_code
        == 403
    )
    assert (
        client.patch(
            f"{settings.API_V1_STR}/users",
            json={"user_ids": [out_of_scope_user.user_id], "updates": {"color": "#222222"}},
            headers=_auth_headers(manager),
        ).status_code
        == 403
    )
    assert (
        client.patch(
            f"{settings.API_V1_STR}/users",
            json={"user_ids": [manager.user_id], "updates": {"color": "#222222"}},
            headers=_auth_headers(manager),
        ).status_code
        == 403
    )

    r_user = client.patch(
        f"{settings.API_V1_STR}/users",
        json={"user_ids": [target_user.user_id], "updates": {"color": "#11aa22"}},
        headers=_auth_headers(manager),
    )
    assert r_user.status_code == 200
    assert r_user.json()["data"] == {"updated_count": 1}
    db.refresh(target_user)
    assert target_user.color == "#11AA22"


COLLECTIONS = f"{settings.API_V1_STR}/collections"


def test_collection_creator_change_preserves_permissions_and_attribution(client: TestClient, db: Session):
    manager, candidate = _create_user(db), _create_user(db)
    project, collection = _create_project_with_collection(db, manager)
    _grant_perm(db, manager, project, "collection:write", collection)
    _grant_perm(db, candidate, project, "media:read")
    cid = collection.collection_id
    taxon = CollectionTaxon(collection_id=cid, col_taxon_id="test", asserted_by=manager.user_id)
    contributor = CollectionContributor(collection_id=cid, user_id=manager.user_id, contribution_role="Recorder")
    db.add_all([taxon, contributor])
    db.commit()
    created, asserted = collection.creation_date, taxon.asserted_at
    headers = _auth_headers(manager)
    path = f"{COLLECTIONS}/{cid}"
    params = {"project_id": project.project_id}
    response = client.patch(path, headers=headers, params=params, json={"creator_id": candidate.user_id})
    assert response.status_code == 200, response.text
    db.refresh(collection)
    db.refresh(taxon)
    db.refresh(contributor)
    assert collection.creator_id == candidate.user_id
    assert collection.creation_date == created
    assert (taxon.asserted_by, taxon.asserted_at) == (manager.user_id, asserted)
    assert contributor.contribution_role == "Recorder"
    assert client.get(path, headers=headers).json()["data"]["creator_name"] == candidate.name
    assert client.patch(path, headers=_auth_headers(candidate), json={"creator_id": manager.user_id}).status_code == 403


def test_collection_creator_options_do_not_cross_project_paths(client: TestClient, db: Session):
    manager, outsider = _create_user(db), _create_user(db)
    project, collection = _create_project_with_collection(db, manager, public_project=True, public_collection=True)
    other, another = _create_project_with_collection(db, manager, public_project=True)
    cid = collection.collection_id
    db.add(ProjectCollection(project_id=other.project_id, collection_id=cid))
    _grant_perm(db, manager, project, "project:write")
    _grant_perm(db, outsider, other, "collection:read", collection)
    _grant_perm(db, outsider, project, "project:read")
    _grant_perm(db, manager, other, "collection:write", another)
    headers = _auth_headers(manager)
    params = {"collection_ids": str(cid)}
    path = f"{COLLECTIONS}/creator-options"
    options = client.get(path, headers=headers, params=params).json()["data"]
    assert manager.user_id in {u["user_id"] for u in options}
    assert outsider.user_id not in {u["user_id"] for u in options}
    assert client.get(path, headers=headers, params={**params, "project_id": other.project_id}).status_code == 403
    assert client.patch(
        f"{COLLECTIONS}/{cid}", headers=headers, json={"creator_id": outsider.user_id}
    ).status_code == 422
    assert client.patch(
        f"{COLLECTIONS}/{another.collection_id}", headers=headers, params={"project_id": project.project_id},
        json={"creator_id": manager.user_id},
    ).status_code == 400


def test_collection_creator_batch_requires_common_candidate(client: TestClient, db: Session):
    manager, candidate, partial = _create_user(db), _create_user(db), _create_user(db)
    first, a = _create_project_with_collection(db, manager)
    second, b = _create_project_with_collection(db, manager)
    _grant_perm(db, manager, first, "project:write")
    _grant_perm(db, manager, second, "collection:write", b)
    _grant_perm(db, candidate, first, "collection:read", a)
    _grant_perm(db, candidate, second, "site:read", b)
    _grant_perm(db, partial, second, "collection:read", b)
    headers = _auth_headers(manager)
    ids = [a.collection_id, b.collection_id, a.collection_id]
    result = client.get(
        f"{COLLECTIONS}/creator-options", headers=headers, params={"collection_ids": ",".join(map(str, ids))}
    )
    assert result.status_code == 200
    options = [u["user_id"] for u in result.json()["data"]]
    assert candidate.user_id in options and partial.user_id not in options
    failed = client.patch(COLLECTIONS, headers=headers, json={
        "collection_ids": ids, "updates": {"creator_id": partial.user_id, "description": "Wrong"},
    })
    assert failed.status_code == 422
    for record in (a, b):
        db.refresh(record)
        assert record.creator_id == manager.user_id and record.description != "Wrong"
    saved = client.patch(COLLECTIONS, headers=headers, json={
        "collection_ids": ids, "updates": {"creator_id": candidate.user_id},
    })
    assert saved.json()["data"] == {"updated_count": 2}
    for record in (a, b):
        db.refresh(record)
        assert record.creator_id == candidate.user_id


def test_collection_creator_rechecks_active_status_and_preserves_inactive_credit(
    client: TestClient, db: Session, superuser_token_headers: dict[str, str],
):
    owner = _create_user(db)
    project, collection = _create_project_with_collection(db, owner)
    _grant_perm(db, owner, project, "collection:read", collection)
    path = f"{COLLECTIONS}/{collection.collection_id}"
    params = {"collection_ids": str(collection.collection_id), "project_id": project.project_id}
    headers = superuser_token_headers
    options = client.get(f"{COLLECTIONS}/creator-options", params=params, headers=headers).json()["data"]
    assert owner.user_id in {u["user_id"] for u in options}
    owner.active = False
    db.add(owner)
    db.commit()
    options = client.get(f"{COLLECTIONS}/creator-options", params=params, headers=headers).json()["data"]
    assert owner.user_id not in {u["user_id"] for u in options}
    assert client.patch(path, headers=headers, json={"description": "Updated"}).status_code == 200
    assert client.get(path, headers=headers).json()["data"]["creator_name"] == owner.name
    assert client.patch(path, headers=headers, json={"creator_id": owner.user_id}).status_code == 422
    admin = _create_user(db, role_name=settings.ADMIN_ROLE_NAME)
    assert client.patch(path, headers=headers, json={"creator_id": admin.user_id}).status_code == 200


@pytest.mark.parametrize("creator_id", [None, True, 0, -1, 999999999])
def test_collection_creator_rejects_invalid_id(
    client: TestClient, db: Session, superuser_token_headers: dict[str, str], creator_id: int | None,
):
    owner = _create_user(db)
    _, collection = _create_project_with_collection(db, owner)
    response = client.patch(
        f"{COLLECTIONS}/{collection.collection_id}", headers=superuser_token_headers, json={"creator_id": creator_id}
    )
    assert response.status_code == 422
    db.refresh(collection)
    assert collection.creator_id == owner.user_id


def test_collection_creator_requires_more_than_media_write(client: TestClient, db: Session):
    user = _create_user(db)
    project, collection = _create_project_with_collection(db, user, public_project=True, public_collection=True)
    _grant_perm(db, user, project, "media:write", collection)
    response = client.get(
        f"{COLLECTIONS}/creator-options", headers=_auth_headers(user), params={"collection_ids": collection.collection_id},
    )
    assert response.status_code == 403
