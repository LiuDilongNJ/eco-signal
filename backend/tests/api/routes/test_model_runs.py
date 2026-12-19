"""Tests for Model Runs API endpoints and linked annotation provenance."""

from datetime import UTC, datetime, timedelta

import pytest
import sqlalchemy as sa
from fastapi.testclient import TestClient
from sqlalchemy.exc import IntegrityError
from sqlmodel import Session, select

from app.core.config import settings
from app.core.security import create_access_token
from app.enums import QueueStatus
from app.models import Collection, Permission, Role, Task, UserPermission
from app.models.annotation import Annotation, AnnotationReview, AnnotationReviewStatus
from app.models.media import AudioSetting, Media, MediaCollection
from app.models.model_run import ModelRun
from app.models.project import Project, ProjectCollection
from app.models.system import MLModel, Queue
from app.models.taxon import SoundClassification
from app.models.user import User
from app.repositories import model_run_repository
from tests.utils.csv import read_csv_dict_rows
from tests.utils.utils import random_lower_string

MODEL_RUNS_URL = f"{settings.API_V1_STR}/model-runs"
ANNOTATIONS_URL = f"{settings.API_V1_STR}/annotations"


def _create_user(db: Session, *, role_name: str = "User") -> User:
    role = db.exec(select(Role).where(Role.name == role_name)).one()
    user = User(
        role_id=role.role_id,
        username=f"mr_{random_lower_string()[:8]}",
        password="hashed",
        name="Model Run Tester",
        email=f"{random_lower_string()[:8]}@modelrun.test",
        active=True,
    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user


def _auth_headers(user: User) -> dict[str, str]:
    token = create_access_token(user.user_id, expires_delta=timedelta(minutes=30))
    return {"Authorization": f"Bearer {token}"}


def _grant_permission(
    db: Session,
    user: User,
    project: Project,
    permission_name: str,
    collection: Collection | None = None,
) -> None:
    perm = db.exec(select(Permission).where(Permission.name == permission_name)).one()
    db.add(
        UserPermission(
            user_id=user.user_id,
            project_id=project.project_id,
            collection_id=collection.collection_id if collection else None,
            permission_id=perm.permission_id,
        )
    )
    db.commit()


def _create_project_media(
    db: Session,
    creator_id: int,
    *,
    public_project: bool = False,
    public_access: bool = False,
    public_tags: bool = False,
) -> tuple[Project, Collection, Media, SoundClassification]:
    sound = db.get(SoundClassification, 1)
    if sound is None:
        sound = SoundClassification(sound_id=1, sound_type="animal", soundscape_component="biophony")
        db.add(sound)
        db.commit()
        db.refresh(sound)

    project = Project(
        name=f"proj_{random_lower_string()[:8]}",
        url="https://example.com",
        creator_id=creator_id,
        public=public_project,
    )
    db.add(project)
    db.commit()
    db.refresh(project)

    collection = Collection(
        name=f"col_{random_lower_string()[:8]}",
        creator_id=creator_id,
        public_access=public_access,
        public_tags=public_tags,
    )
    db.add(collection)
    db.commit()
    db.refresh(collection)

    db.add(ProjectCollection(project_id=project.project_id, collection_id=collection.collection_id))

    audio_setting = AudioSetting(
        sampling_rate_hz=16000,
        bit_depth=16,
        channel_num=1,
        duration_s=10.0,
    )
    db.add(audio_setting)
    db.commit()
    db.refresh(audio_setting)

    media = Media(
        media_type="audio",
        filename=f"{random_lower_string()[:8]}.wav",
        directory=1,
        audio_setting_id=audio_setting.audio_setting_id,
        uploader_id=creator_id,
    )
    db.add(media)
    db.commit()
    db.refresh(media)

    db.add(
        MediaCollection(
            media_id=media.media_id,
            collection_id=collection.collection_id,
            added_by=creator_id,
        )
    )
    db.commit()
    return project, collection, media, sound


def _create_model(db: Session, name: str = "BirdNET-Analyzer") -> MLModel:
    existing = db.exec(select(MLModel).where(MLModel.name == name)).first()
    if existing is not None:
        return existing
    model = MLModel(name=name, description="AI detection model", source="birdnet")
    db.add(model)
    db.commit()
    db.refresh(model)
    return model


def _create_run(
    db: Session,
    *,
    user_id: int,
    project_id: int | None,
    model_id: int | None = None,
    model_name: str = "roi_detector",
    model_version: str | None = "1.0.0",
    status: str = "completed",
    parameters: dict | None = None,
    media_count: int = 1,
    queue_id: int | None = None,
    error: str | None = None,
    started_at: datetime | None = None,
    ended_at: datetime | None = None,
) -> ModelRun:
    now = datetime.now(UTC)
    run = ModelRun(
        model_id=model_id,
        model_name=model_name,
        model_version=model_version,
        user_id=user_id,
        project_id=project_id,
        queue_id=queue_id,
        parameters=parameters if parameters is not None else {"confidence_threshold": 0.25},
        status=status,
        media_count=media_count,
        started_at=started_at or now,
        ended_at=ended_at or now,
        created_at=now,
        error=error,
    )
    db.add(run)
    db.commit()
    db.refresh(run)
    return run


def _create_annotation(
    db: Session,
    *,
    media: Media,
    creator_id: int,
    sound_id: int,
    model_run_id: int | None = None,
    creator_type: str = "model",
) -> Annotation:
    ann = Annotation(
        media_id=media.media_id,
        min_x=1.0,
        max_x=2.0,
        min_y=100.0,
        max_y=1000.0,
        sound_id=sound_id,
        creator_id=creator_id,
        creator_type=creator_type,
        model_run_id=model_run_id,
        confidence=0.88,
        creation_date=datetime.now(UTC),
    )
    db.add(ann)
    db.commit()
    db.refresh(ann)
    return ann


def test_list_model_runs_scopes_and_filters(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    db: Session,
) -> None:
    user_a = _create_user(db)
    user_b = _create_user(db)
    manager = _create_user(db)
    project_a, _col_a, media_a, sound = _create_project_media(db, user_a.user_id)
    project_b, _col_b, _media_b, _ = _create_project_media(db, user_b.user_id)
    _grant_permission(db, manager, project_a, "project:write")

    ml_model = _create_model(db, "BirdNET-Analyzer")
    run_a = _create_run(
        db,
        user_id=user_a.user_id,
        project_id=project_a.project_id,
        model_id=ml_model.model_id,
        model_name="BirdNET-Analyzer",
        model_version="2.4",
        parameters={"min_conf": 0.42, "species": "Turdus"},
        media_count=3,
        status="completed",
    )
    run_b = _create_run(
        db,
        user_id=user_b.user_id,
        project_id=project_b.project_id,
        model_name="roi_detector",
        model_version="1.2",
        parameters={"threshold": 5},
        media_count=1,
        status="error",
        error="Clip too short",
    )
    _create_annotation(db, media=media_a, creator_id=user_a.user_id, sound_id=sound.sound_id, model_run_id=run_a.model_run_id)
    _create_annotation(db, media=media_a, creator_id=user_a.user_id, sound_id=sound.sound_id, model_run_id=run_a.model_run_id)

    # Normal user without project:write only sees their own runs
    res_user_a = client.get(
        f"{MODEL_RUNS_URL}?project_id={project_a.project_id}",
        headers=_auth_headers(user_a),
    )
    assert res_user_a.status_code == 200
    items_a = res_user_a.json()["data"]
    assert [r["model_run_id"] for r in items_a] == [run_a.model_run_id]
    assert items_a[0]["annotation_count"] == 2
    assert items_a[0]["capabilities"]["delete"] is False

    run_empty = _create_run(
        db,
        user_id=user_a.user_id,
        project_id=project_a.project_id,
        model_name="template_matching",
        model_version="1.0",
        status="completed",
    )
    res_empty = client.get(
        f"{MODEL_RUNS_URL}?project_id={project_a.project_id}&model_run_id={run_empty.model_run_id}",
        headers=_auth_headers(user_a),
    )
    assert res_empty.status_code == 200
    assert res_empty.json()["data"][0]["capabilities"]["delete"] is True

    # Project A manager sees runs in Project A even if created by user_a
    res_manager = client.get(
        f"{MODEL_RUNS_URL}?project_id={project_a.project_id}&order_by=annotation_count&order_dir=desc",
        headers=_auth_headers(manager),
    )
    assert res_manager.status_code == 200
    assert [r["model_run_id"] for r in res_manager.json()["data"]] == [
        run_a.model_run_id,
        run_empty.model_run_id,
    ]

    # Admin filters by parameters text, annotation_count range, status, username, error
    res_param = client.get(
        f"{MODEL_RUNS_URL}?parameters=Turdus&annotation_count=2,5",
        headers=superuser_token_headers,
    )
    assert res_param.status_code == 200
    assert [r["model_run_id"] for r in res_param.json()["data"]] == [run_a.model_run_id]

    res_err = client.get(
        f"{MODEL_RUNS_URL}?status=error&username={user_b.username}&error=short",
        headers=superuser_token_headers,
    )
    assert res_err.status_code == 200
    assert [r["model_run_id"] for r in res_err.json()["data"]] == [run_b.model_run_id]


def test_get_model_run_permissions_and_public_tags(
    client: TestClient,
    db: Session,
) -> None:
    owner = _create_user(db)
    reviewer = _create_user(db)
    outsider = _create_user(db)
    other_manager = _create_user(db)

    project_a, col_a, media_a, sound = _create_project_media(db, owner.user_id)
    project_b, _col_b, _media_b, _ = _create_project_media(db, other_manager.user_id)
    _grant_permission(db, other_manager, project_b, "project:write")
    _grant_permission(db, reviewer, project_a, "annotation:read", collection=col_a)

    run = _create_run(db, user_id=owner.user_id, project_id=project_a.project_id)
    _create_annotation(
        db,
        media=media_a,
        creator_id=owner.user_id,
        sound_id=sound.sound_id,
        model_run_id=run.model_run_id,
    )

    # Not found -> 404
    assert client.get(f"{MODEL_RUNS_URL}/99999999", headers=_auth_headers(owner)).status_code == 404

    # Outsider -> 403
    assert client.get(
        f"{MODEL_RUNS_URL}/{run.model_run_id}?project_id={project_a.project_id}",
        headers=_auth_headers(outsider),
    ).status_code == 403

    # Manager of Project B passing ?project_id=B MUST still be 403 on Project A run
    assert client.get(
        f"{MODEL_RUNS_URL}/{run.model_run_id}?project_id={project_b.project_id}",
        headers=_auth_headers(other_manager),
    ).status_code == 403

    # Reviewer with annotation:read on col_a can view run provenance
    res_reviewer = client.get(
        f"{MODEL_RUNS_URL}/{run.model_run_id}?project_id={project_a.project_id}",
        headers=_auth_headers(reviewer),
    )
    assert res_reviewer.status_code == 200
    assert res_reviewer.json()["data"]["model_run_id"] == run.model_run_id
    assert res_reviewer.json()["data"]["capabilities"]["delete"] is False

    # Anonymous viewer can read run provenance when project is public & collection has public_tags=True
    pub_proj, _pub_col, pub_media, _ = _create_project_media(
        db, owner.user_id, public_project=True, public_access=True, public_tags=True
    )
    pub_run = _create_run(db, user_id=owner.user_id, project_id=pub_proj.project_id)
    _create_annotation(
        db,
        media=pub_media,
        creator_id=owner.user_id,
        sound_id=sound.sound_id,
        model_run_id=pub_run.model_run_id,
    )
    res_anon = client.get(f"{MODEL_RUNS_URL}/{pub_run.model_run_id}?project_id={pub_proj.project_id}")
    assert res_anon.status_code == 200
    assert res_anon.json()["data"]["model_run_id"] == pub_run.model_run_id


def test_export_model_runs_csv(
    client: TestClient,
    db: Session,
) -> None:
    user_a = _create_user(db)
    user_b = _create_user(db)
    project_a, _col, _media, _ = _create_project_media(db, user_a.user_id)
    run_a = _create_run(
        db,
        user_id=user_a.user_id,
        project_id=project_a.project_id,
        parameters={"overlap": 0.5, "sensitivity": 1.0},
    )
    run_b = _create_run(db, user_id=user_b.user_id, project_id=project_a.project_id)

    res = client.get(
        f"{MODEL_RUNS_URL}/exports?project_id={project_a.project_id}",
        headers=_auth_headers(user_a),
    )
    assert res.status_code == 200
    rows = read_csv_dict_rows(res.text)
    exported_ids = {int(r["model_run_id"]) for r in rows}
    assert run_a.model_run_id in exported_ids
    assert run_b.model_run_id not in exported_ids
    filtered = client.get(
        f"{MODEL_RUNS_URL}/exports",
        params={"project_id": project_a.project_id, "model_run_id": run_b.model_run_id},
        headers=_auth_headers(user_a),
    )
    assert filtered.status_code == 200
    assert read_csv_dict_rows(filtered.text) == []


def test_delete_model_run_blocked_then_allowed_after_annotation_cleanup(
    client: TestClient,
    db: Session,
) -> None:
    owner = _create_user(db)
    outsider = _create_user(db)
    other_manager = _create_user(db)
    project_a, col_a, media_a, sound = _create_project_media(db, owner.user_id)
    project_b, _col_b, _media_b, _ = _create_project_media(db, other_manager.user_id)
    _grant_permission(db, other_manager, project_b, "project:write")
    _grant_permission(db, owner, project_a, "annotation:write", collection=col_a)

    run = _create_run(db, user_id=owner.user_id, project_id=project_a.project_id)
    ann = _create_annotation(
        db,
        media=media_a,
        creator_id=owner.user_id,
        sound_id=sound.sound_id,
        model_run_id=run.model_run_id,
    )

    status_row = db.exec(select(AnnotationReviewStatus)).first()
    if status_row is None:
        status_row = AnnotationReviewStatus(name="approved")
        db.add(status_row)
        db.commit()
        db.refresh(status_row)

    review = AnnotationReview(
        annotation_id=ann.annotation_id,
        reviewer_id=owner.user_id,
        annotation_review_status_id=status_row.annotation_review_status_id,
    )
    task = Task(
        type="review",
        status="pending",
        assigner_id=owner.user_id,
        assignee_id=owner.user_id,
        annotation_id=ann.annotation_id,
        media_id=media_a.media_id,
    )
    db.add(review)
    db.add(task)
    db.commit()

    # 1. Batch delete blocked while linked annotation exists
    blocked_res = client.request(
        "DELETE",
        f"{MODEL_RUNS_URL}?project_id={project_a.project_id}",
        json={"model_run_ids": [run.model_run_id, 9999999]},
        headers=_auth_headers(owner),
    )
    assert blocked_res.status_code == 200
    payload = blocked_res.json()["data"]
    assert payload["deleted_ids"] == []
    assert payload["blocked_ids"] == [run.model_run_id]
    assert "1 linked annotation" in payload["blocked_reasons"][str(run.model_run_id)]
    assert 9999999 in payload["unavailable_ids"]

    # Cross-project manager cannot delete or preview annotations
    assert (
        client.request(
            "DELETE",
            f"{MODEL_RUNS_URL}?project_id={project_b.project_id}",
            json={"model_run_ids": [run.model_run_id]},
            headers=_auth_headers(other_manager),
        ).json()["data"]["unavailable_ids"]
        == [run.model_run_id]
    )
    assert (
        client.post(
            f"{MODEL_RUNS_URL}/annotation-deletion-previews?project_id={project_a.project_id}",
            json={"model_run_ids": [run.model_run_id]},
            headers=_auth_headers(outsider),
        ).status_code
        == 403
    )

    # DB-level ON DELETE RESTRICT enforces the invariant even below the service layer
    with db.begin_nested() as nested:
        with pytest.raises(IntegrityError):
            db.execute(sa.delete(ModelRun).where(ModelRun.model_run_id == run.model_run_id))
        nested.rollback()

    # 2. Preview linked annotation deletion impact
    preview_res = client.post(
        f"{MODEL_RUNS_URL}/annotation-deletion-previews?project_id={project_a.project_id}",
        json={"model_run_ids": [run.model_run_id]},
        headers=_auth_headers(owner),
    )
    assert preview_res.status_code == 200
    assert preview_res.json()["data"] == {
        "annotation_count": 1,
        "review_count": 1,
        "task_count": 1,
    }

    # 3. Delete all annotations from the model run
    del_ann_res = client.delete(
        f"{MODEL_RUNS_URL}/{run.model_run_id}/annotations?project_id={project_a.project_id}",
        headers=_auth_headers(owner),
    )
    assert del_ann_res.status_code == 200
    assert del_ann_res.json()["data"] == {"deleted_count": 1}

    # Idempotent empty cleanup returns 0
    del_ann_empty = client.delete(
        f"{MODEL_RUNS_URL}/{run.model_run_id}/annotations?project_id={project_a.project_id}",
        headers=_auth_headers(owner),
    )
    assert del_ann_empty.status_code == 200
    assert del_ann_empty.json()["data"] == {"deleted_count": 0}

    # 4. Now deleting the model run succeeds
    ok_res = client.request(
        "DELETE",
        f"{MODEL_RUNS_URL}?project_id={project_a.project_id}",
        json={"model_run_ids": [run.model_run_id]},
        headers=_auth_headers(owner),
    )
    assert ok_res.status_code == 200
    assert ok_res.json()["data"]["deleted_ids"] == [run.model_run_id]


def test_queue_deletion_preserves_model_run_with_null_queue_id(db: Session) -> None:
    user = _create_user(db)
    project, _col, _media, _ = _create_project_media(db, user.user_id)
    queue = Queue(type="birdnet", user_id=user.user_id, status=QueueStatus.COMPLETED, total=1, completed=1)
    db.add(queue)
    db.commit()
    db.refresh(queue)

    run = _create_run(
        db,
        user_id=user.user_id,
        project_id=project.project_id,
        queue_id=queue.queue_id,
        parameters={"min_conf": 0.25},
    )

    db.delete(queue)
    db.commit()

    db.expire_all()
    preserved = db.get(ModelRun, run.model_run_id)
    assert preserved is not None
    assert preserved.queue_id is None
    assert preserved.parameters == {"min_conf": 0.25}


def test_annotations_list_and_export_filter_by_model_run_id(
    client: TestClient,
    db: Session,
) -> None:
    owner = _create_user(db)
    project, col, media, sound = _create_project_media(db, owner.user_id)
    _grant_permission(db, owner, project, "annotation:read", collection=col)

    run_1 = _create_run(db, user_id=owner.user_id, project_id=project.project_id)
    run_2 = _create_run(db, user_id=owner.user_id, project_id=project.project_id)
    ann_1 = _create_annotation(db, media=media, creator_id=owner.user_id, sound_id=sound.sound_id, model_run_id=run_1.model_run_id)
    _create_annotation(db, media=media, creator_id=owner.user_id, sound_id=sound.sound_id, model_run_id=run_2.model_run_id)

    res = client.get(
        f"{ANNOTATIONS_URL}?project_id={project.project_id}&model_run_id={run_1.model_run_id}",
        headers=_auth_headers(owner),
    )
    assert res.status_code == 200
    data = res.json()["data"]
    assert [row["annotation_id"] for row in data] == [ann_1.annotation_id]
    assert data[0]["model_run_id"] == run_1.model_run_id

    exp = client.get(
        f"{ANNOTATIONS_URL}/exports?project_id={project.project_id}&model_run_id={run_1.model_run_id}",
        headers=_auth_headers(owner),
    )
    assert exp.status_code == 200
    csv_rows = read_csv_dict_rows(exp.text)
    assert [int(r["annotation_id"]) for r in csv_rows] == [ann_1.annotation_id]


def test_model_run_repository_lifecycle_and_edge_cases(
    client: TestClient,
    db: Session,
) -> None:
    user = _create_user(db)
    project_a, _col_a, media_a, sound = _create_project_media(db, user.user_id)
    project_b, _col_b, _media_b, _ = _create_project_media(db, user.user_id)

    # create_run(commit=False) and lifecycle transitions
    run = model_run_repository.create_run(
        db,
        model_id=None,
        model_name="roi_detector",
        model_version="1.0.0",
        user_id=user.user_id,
        project_id=project_a.project_id,
        queue_id=None,
        parameters={"th": 0.2},
        media_count=1,
        commit=False,
    )
    now = datetime.now(UTC)
    model_run_repository.mark_running(db, run.model_run_id, started_at=now, commit=True)
    model_run_repository.mark_pending(db, run.model_run_id, commit=True)
    model_run_repository.mark_finished(db, run.model_run_id, status="completed", ended_at=now, commit=True)
    assert db.get(ModelRun, run.model_run_id).status == "completed"

    # Missing IDs no-op cleanly
    model_run_repository.mark_running(db, 9999999, started_at=now, commit=False)
    model_run_repository.mark_pending(db, 9999999, commit=False)
    model_run_repository.mark_finished(db, 9999999, status="error", ended_at=now, commit=False)

    # Empty list helpers
    assert model_run_repository.count_linked_annotations(db, []) == {}
    assert model_run_repository.get_linked_annotation_ids(db, []) == []
    assert model_run_repository.get_linked_media_and_creators(db, []) == []
    assert model_run_repository.delete_by_ids(db, [], commit=False) == 0

    # Cross-project preview returns 400 when media does not belong to project_id
    _create_annotation(db, media=media_a, creator_id=user.user_id, sound_id=sound.sound_id, model_run_id=run.model_run_id)
    mismatch_res = client.post(
        f"{MODEL_RUNS_URL}/annotation-deletion-previews?project_id={project_b.project_id}",
        json={"model_run_ids": [run.model_run_id]},
        headers=_auth_headers(user),
    )
    assert mismatch_res.status_code == 400

    # Empty preview after 404 check
    assert (
        client.post(
            f"{MODEL_RUNS_URL}/annotation-deletion-previews?project_id={project_a.project_id}",
            json={"model_run_ids": [9999999]},
            headers=_auth_headers(user),
        ).status_code
        == 404
    )

