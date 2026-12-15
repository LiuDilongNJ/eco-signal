import json
import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.api.deps import get_redis_client
from app.core.config import settings
from app.core.task_cancellation import TASK_CANCELLED_MESSAGE
from app.enums import QueueStatus
from app.main import app
from app.models import Permission, Project, Queue, UserPermission
from app.repositories import user_repository
from app.schemas import UserCreate
from tests.utils.user import user_authentication_headers
from tests.utils.utils import random_email, random_lower_string


class FakeRedis:
    def __init__(self):
        self.store: dict[str, str] = {}
        self.sets: dict[str, set[str]] = {}

    async def set(self, key, value, ex=None):
        self.store[key] = value

    async def get(self, key):
        return self.store.get(key)

    async def delete(self, key):
        self.store.pop(key, None)
        self.sets.pop(key, None)

    async def sadd(self, key, value):
        self.sets.setdefault(key, set()).add(value)

    async def smembers(self, key):
        return self.sets.get(key, set())

    async def expire(self, key, ex):
        return True

    async def exists(self, key):
        return int(key in self.store or key in self.sets)

    async def eval(self, *_args, **_kwargs):
        return 1


async def _fake_redis_dependency(redis: FakeRedis):
    yield redis


def _override_redis(redis: FakeRedis):
    async def _dep():
        yield redis

    return _dep


def _create_project(db: Session) -> Project:
    project = Project(
        name=f"Import Project {uuid.uuid4().hex[:6]}",
        url=f"https://import-{uuid.uuid4().hex[:6]}.example",
        creator_id=1,
    )
    db.add(project)
    db.commit()
    db.refresh(project)
    return project


def _create_plain_user(
    db: Session,
    client: TestClient,
    *,
    project_id: int | None = None,
) -> dict[str, str]:
    user_in = UserCreate(
        username=random_lower_string()[:20],
        name="Import User",
        email=random_email(),
        password="testpassword123",
    )
    user = user_repository.create(session=db, obj_in=user_in)
    if project_id is not None:
        permission = db.exec(select(Permission).where(Permission.name == "project:write")).one()
        db.add(
            UserPermission(
                user_id=user.user_id,
                project_id=project_id,
                permission_id=permission.permission_id,
            )
        )
        db.commit()
    return user_authentication_headers(
        client=client,
        username=user.username,
        password="testpassword123",
    )


def test_create_data_import_rejects_missing_project(
    client: TestClient,
    superuser_token_headers: dict[str, str],
) -> None:
    redis = FakeRedis()
    app.dependency_overrides[get_redis_client] = _override_redis(redis)
    try:
        response = client.post(
            f"{settings.API_V1_STR}/data-imports",
            headers=superuser_token_headers,
            json={"project_id": 999999},
        )
    finally:
        app.dependency_overrides.pop(get_redis_client, None)

    assert response.status_code == 404
    assert (
        response.json().get("detail") == "Project not found"
        or response.json().get("message") == "Project not found"
    )


def test_create_data_import_rejects_non_admin_even_with_project_write(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    db: Session,
) -> None:
    project = _create_project(db)
    headers = _create_plain_user(db, client, project_id=project.project_id)
    redis = FakeRedis()
    app.dependency_overrides[get_redis_client] = _override_redis(redis)
    try:
        create_resp = client.post(
            f"{settings.API_V1_STR}/data-imports",
            headers=headers,
            json={"project_id": project.project_id},
        )
        admin_create = client.post(
            f"{settings.API_V1_STR}/data-imports",
            headers=superuser_token_headers,
            json={"project_id": project.project_id},
        )
        batch_id = admin_create.json()["data"]["batch_id"]
        get_resp = client.get(
            f"{settings.API_V1_STR}/data-imports/{batch_id}",
            headers=headers,
        )
    finally:
        app.dependency_overrides.pop(get_redis_client, None)

    assert create_resp.status_code == 403
    assert get_resp.status_code == 403


def test_create_data_import_returns_batch_id(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    db: Session,
) -> None:
    project = _create_project(db)
    redis = FakeRedis()
    app.dependency_overrides[get_redis_client] = _override_redis(redis)
    try:
        response = client.post(
            f"{settings.API_V1_STR}/data-imports",
            headers=superuser_token_headers,
            json={"project_id": project.project_id},
        )
    finally:
        app.dependency_overrides.pop(get_redis_client, None)

    assert response.status_code == 200
    payload = response.json()["data"]
    assert payload["project_id"] == project.project_id
    assert payload["status"] == "uploading"
    assert len(payload["batch_id"]) == 36


def test_get_data_import_returns_status(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    db: Session,
) -> None:
    project = _create_project(db)
    redis = FakeRedis()
    app.dependency_overrides[get_redis_client] = _override_redis(redis)
    try:
        create_response = client.post(
            f"{settings.API_V1_STR}/data-imports",
            headers=superuser_token_headers,
            json={"project_id": project.project_id},
        )
        batch_id = create_response.json()["data"]["batch_id"]

        response = client.get(
            f"{settings.API_V1_STR}/data-imports/{batch_id}",
            headers=superuser_token_headers,
        )
    finally:
        app.dependency_overrides.pop(get_redis_client, None)

    assert response.status_code == 200
    payload = response.json()["data"]
    assert payload["batch_id"] == batch_id
    assert payload["project_id"] == project.project_id
    assert payload["status"] == "uploading"


def test_get_data_import_returns_queue_id_when_queued(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    db: Session,
) -> None:
    project = _create_project(db)
    redis = FakeRedis()
    batch_id = "offline-batch"
    redis.store[f"offline-import:{batch_id}"] = (
        '{"batch_id":"offline-batch","project_id":%d,"uploader_id":1,'
        '"file_upload_id":22,"queue_id":33,"status":"queued","error":null,'
        '"summary_json":null,"cleanup_after":null,'
        '"creation_date":"2026-05-18 10:00:00","update_date":"2026-05-18 10:01:00"}'
    ) % project.project_id
    app.dependency_overrides[get_redis_client] = _override_redis(redis)
    try:
        response = client.get(
            f"{settings.API_V1_STR}/data-imports/{batch_id}",
            headers=superuser_token_headers,
        )
    finally:
        app.dependency_overrides.pop(get_redis_client, None)

    assert response.status_code == 200
    payload = response.json()["data"]
    assert payload["queue_id"] == 33
    assert payload["file_upload_id"] == 22
    assert payload["status"] == "queued"


def test_create_data_import_rejects_insufficient_storage_for_bundle_size(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    db: Session,
    monkeypatch,
) -> None:
    project = _create_project(db)
    monkeypatch.setattr(settings, "STORAGE_MIN_FREE_PERCENT", 5.0)
    # 100 GB total, 30 GB free -> 25 GB usable after 5% (5 GB) reserve.
    # A 20 GB bundle needs ~41 GB peak (2x + 5%), so it must be rejected before upload.
    monkeypatch.setattr(
        "app.services.storage_service.shutil.disk_usage",
        lambda _path: SimpleNamespace(total=100 * 1024**3, free=30 * 1024**3),
    )
    redis = FakeRedis()
    app.dependency_overrides[get_redis_client] = _override_redis(redis)
    try:
        rejected = client.post(
            f"{settings.API_V1_STR}/data-imports",
            headers=superuser_token_headers,
            json={"project_id": project.project_id, "file_size_b": 20 * 1024**3},
        )
        allowed = client.post(
            f"{settings.API_V1_STR}/data-imports",
            headers=superuser_token_headers,
            json={"project_id": project.project_id, "file_size_b": 10 * 1024**3},
        )
    finally:
        app.dependency_overrides.pop(get_redis_client, None)

    assert rejected.status_code == 507
    assert "Insufficient disk space for collection bundle import" in rejected.json()["message"]
    assert allowed.status_code == 200


def test_create_data_import_rejects_when_free_space_below_reserve_without_size(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    db: Session,
    monkeypatch,
) -> None:
    project = _create_project(db)
    monkeypatch.setattr(settings, "STORAGE_MIN_FREE_PERCENT", 5.0)
    monkeypatch.setattr(
        "app.services.storage_service.shutil.disk_usage",
        lambda _path: SimpleNamespace(total=100_000, free=4_999),
    )
    redis = FakeRedis()
    app.dependency_overrides[get_redis_client] = _override_redis(redis)
    try:
        response = client.post(
            f"{settings.API_V1_STR}/data-imports",
            headers=superuser_token_headers,
            json={"project_id": project.project_id},
        )
    finally:
        app.dependency_overrides.pop(get_redis_client, None)

    assert response.status_code == 507


def test_get_data_import_reconciles_completed_queue_after_grace_window(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    db: Session,
) -> None:
    project = _create_project(db)
    stop_time = datetime.now(UTC).replace(tzinfo=None) - timedelta(seconds=10)
    queue = Queue(
        type="offline_import",
        user_id=1,
        total=1,
        completed=1,
        status=QueueStatus.COMPLETED,
        stop_time=stop_time,
    )
    db.add(queue)
    db.commit()
    db.refresh(queue)

    redis = FakeRedis()
    batch_id = f"reconcile-{uuid.uuid4().hex[:8]}"
    redis.store[f"offline-import:{batch_id}"] = json.dumps(
        {
            "batch_id": batch_id,
            "project_id": project.project_id,
            "uploader_id": 1,
            "file_upload_id": 22,
            "queue_id": queue.queue_id,
            "status": "running",
            "error": None,
            "summary_json": None,
            "cleanup_after": None,
            "creation_date": "2026-12-11 12:30:00",
            "update_date": "2026-12-11 12:37:00",
        }
    )
    app.dependency_overrides[get_redis_client] = _override_redis(redis)
    try:
        response = client.get(
            f"{settings.API_V1_STR}/data-imports/{batch_id}",
            headers=superuser_token_headers,
        )
    finally:
        app.dependency_overrides.pop(get_redis_client, None)

    expected_stop_time = stop_time.strftime("%Y-%m-%d %H:%M:%S")
    assert response.status_code == 200
    payload = response.json()["data"]
    assert payload["status"] == "completed"
    assert payload["error"] is None
    assert payload["update_date"] == expected_stop_time
    persisted = json.loads(redis.store[f"offline-import:{batch_id}"])
    assert persisted["status"] == "completed"
    assert persisted["update_date"] == expected_stop_time


def test_get_data_import_waits_during_completed_grace_window(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    db: Session,
) -> None:
    project = _create_project(db)
    queue = Queue(
        type="offline_import",
        user_id=1,
        total=1,
        completed=1,
        status=QueueStatus.COMPLETED,
        stop_time=datetime.now(UTC).replace(tzinfo=None) - timedelta(seconds=1),
    )
    db.add(queue)
    db.commit()
    db.refresh(queue)

    redis = FakeRedis()
    batch_id = f"grace-{uuid.uuid4().hex[:8]}"
    redis.store[f"offline-import:{batch_id}"] = json.dumps(
        {
            "batch_id": batch_id,
            "project_id": project.project_id,
            "uploader_id": 1,
            "file_upload_id": 22,
            "queue_id": queue.queue_id,
            "status": "running",
            "error": None,
            "summary_json": None,
            "cleanup_after": None,
            "creation_date": "2026-12-11 12:30:00",
            "update_date": "2026-12-11 12:37:00",
        }
    )
    app.dependency_overrides[get_redis_client] = _override_redis(redis)
    try:
        response = client.get(
            f"{settings.API_V1_STR}/data-imports/{batch_id}",
            headers=superuser_token_headers,
        )
    finally:
        app.dependency_overrides.pop(get_redis_client, None)

    assert response.status_code == 200
    assert response.json()["data"]["status"] == "running"


def test_get_data_import_reconciles_failed_and_cancelled_queue(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    db: Session,
) -> None:
    project = _create_project(db)
    failed_queue = Queue(
        type="offline_import",
        user_id=1,
        total=1,
        completed=0,
        status=QueueStatus.ERROR,
        error="Archive extraction failed",
    )
    cancelled_queue = Queue(
        type="offline_import",
        user_id=1,
        total=1,
        completed=0,
        status=QueueStatus.ERROR,
        error=TASK_CANCELLED_MESSAGE,
    )
    db.add(failed_queue)
    db.add(cancelled_queue)
    db.commit()
    db.refresh(failed_queue)
    db.refresh(cancelled_queue)

    redis = FakeRedis()
    failed_batch = f"failed-{uuid.uuid4().hex[:8]}"
    cancelled_batch = f"cancelled-{uuid.uuid4().hex[:8]}"
    for batch_id, queue_id in ((failed_batch, failed_queue.queue_id), (cancelled_batch, cancelled_queue.queue_id)):
        redis.store[f"offline-import:{batch_id}"] = json.dumps(
            {
                "batch_id": batch_id,
                "project_id": project.project_id,
                "uploader_id": 1,
                "file_upload_id": 22,
                "queue_id": queue_id,
                "status": "running",
                "error": None,
                "summary_json": None,
                "cleanup_after": None,
                "creation_date": "2026-12-11 12:30:00",
                "update_date": "2026-12-11 12:37:00",
            }
        )

    app.dependency_overrides[get_redis_client] = _override_redis(redis)
    try:
        failed_res = client.get(
            f"{settings.API_V1_STR}/data-imports/{failed_batch}",
            headers=superuser_token_headers,
        )
        cancelled_res = client.get(
            f"{settings.API_V1_STR}/data-imports/{cancelled_batch}",
            headers=superuser_token_headers,
        )
    finally:
        app.dependency_overrides.pop(get_redis_client, None)

    assert failed_res.status_code == 200
    assert failed_res.json()["data"]["status"] == "failed"
    assert failed_res.json()["data"]["error"] == "Archive extraction failed"

    assert cancelled_res.status_code == 200
    assert cancelled_res.json()["data"]["status"] == "cancelled"
    assert cancelled_res.json()["data"]["error"] is None


def test_get_data_import_ignores_non_offline_import_queue(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    db: Session,
) -> None:
    project = _create_project(db)
    merge_queue = Queue(
        type="file_upload",
        user_id=1,
        total=1,
        completed=1,
        status=QueueStatus.COMPLETED,
        stop_time=datetime.now(UTC).replace(tzinfo=None) - timedelta(minutes=5),
    )
    db.add(merge_queue)
    db.commit()
    db.refresh(merge_queue)

    redis = FakeRedis()
    batch_id = f"merge-{uuid.uuid4().hex[:8]}"
    redis.store[f"offline-import:{batch_id}"] = json.dumps(
        {
            "batch_id": batch_id,
            "project_id": project.project_id,
            "uploader_id": 1,
            "file_upload_id": 22,
            "queue_id": merge_queue.queue_id,
            "status": "running",
            "error": None,
            "summary_json": None,
            "cleanup_after": None,
            "creation_date": "2026-12-11 12:30:00",
            "update_date": "2026-12-11 12:37:00",
        }
    )
    app.dependency_overrides[get_redis_client] = _override_redis(redis)
    try:
        response = client.get(
            f"{settings.API_V1_STR}/data-imports/{batch_id}",
            headers=superuser_token_headers,
        )
    finally:
        app.dependency_overrides.pop(get_redis_client, None)

    assert response.status_code == 200
    assert response.json()["data"]["status"] == "running"

