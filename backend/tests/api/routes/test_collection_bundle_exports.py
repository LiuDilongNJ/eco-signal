from datetime import UTC, datetime, timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.api.deps import get_redis_client, get_task_publisher
from app.core.config import settings
from app.enums import QueueStatus, WorkerTaskType
from app.main import app
from app.models import (
    Collection,
    CollectionBundleExport,
    Permission,
    Project,
    ProjectCollection,
    Queue,
    Role,
    UserPermission,
)
from app.repositories import user_repository
from app.schemas import UserCreate
from tests.utils.user import user_authentication_headers
from tests.utils.utils import random_email, random_lower_string


class FakePublisher:
    def __init__(self) -> None:
        self.enqueue_task = AsyncMock()


class FakeRedis:
    def __init__(self) -> None:
        self.store: dict[str, bytes] = {}
        self.ttls: dict[str, int | None] = {}

    async def set(self, key: str, value: str | bytes, ex: int | None = None) -> bool:
        self.store[key] = value.encode("utf-8") if isinstance(value, str) else value
        self.ttls[key] = ex
        return True

    async def get(self, key: str) -> bytes | None:
        return self.store.get(key)


def _override_redis(redis: FakeRedis):
    async def _dep():
        yield redis

    return _dep


def _seed_completed_export(
    db: Session,
    tmp_path: Path,
    *,
    project_id: int,
    collection_id: int,
    user_id: int = 1,
    filename: str = "collection.zip",
    content: bytes = b"bundle-content",
) -> CollectionBundleExport:
    queue = Queue(
        type="offline_export",
        user_id=user_id,
        total=1,
        completed=1,
        status=QueueStatus.COMPLETED,
    )
    db.add(queue)
    db.commit()
    db.refresh(queue)
    relative_path = Path("offline_exports") / str(user_id) / f"{uuid4().hex}-{filename}"
    target = tmp_path / relative_path
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(content)
    record = CollectionBundleExport(
        project_id=project_id,
        collection_id=collection_id,
        user_id=user_id,
        queue_id=queue.queue_id,
        status="completed",
        filename=filename,
        path=relative_path.as_posix(),
        size_b=target.stat().st_size,
        creation_date=datetime.now(UTC).replace(tzinfo=None),
        completion_date=datetime.now(UTC).replace(tzinfo=None),
        expires_at=(datetime.now(UTC) + timedelta(hours=1)).replace(tzinfo=None),
    )
    db.add(record)
    db.commit()
    db.refresh(record)
    return record


def _seed_scope(db: Session) -> tuple[Project, Collection]:
    suffix = uuid4().hex[:8]
    project = Project(
        name=f"Bundle Project {suffix}",
        url=f"https://bundle-{suffix}.example",
        creator_id=1,
    )
    collection = Collection(
        name=f"Bundle Collection {suffix}",
        creator_id=1,
    )
    db.add(project)
    db.add(collection)
    db.commit()
    db.refresh(project)
    db.refresh(collection)
    db.add(
        ProjectCollection(
            project_id=project.project_id,
            collection_id=collection.collection_id,
        )
    )
    db.commit()
    return project, collection


def _create_user_headers(
    db: Session,
    client: TestClient,
    *,
    project_id: int | None = None,
) -> dict[str, str]:
    password = "testpassword123"
    user = user_repository.create(
        session=db,
        obj_in=UserCreate(
            username=random_lower_string()[:20],
            name="Bundle User",
            email=random_email(),
            password=password,
        ),
    )
    if project_id is not None:
        permission = db.exec(
            select(Permission).where(Permission.name == "project:write")
        ).one()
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
        password=password,
    )


def test_create_collection_bundle_export_queues_worker(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
) -> None:
    project, collection = _seed_scope(db)
    publisher = FakePublisher()
    async def override_publisher():
        yield publisher

    app.dependency_overrides[get_task_publisher] = override_publisher
    try:
        response = client.post(
            f"{settings.API_V1_STR}/collection-bundle-exports",
            headers=superuser_token_headers,
            json={
                "project_id": project.project_id,
                "collection_id": collection.collection_id,
            },
        )
    finally:
        app.dependency_overrides.pop(get_task_publisher, None)

    assert response.status_code == 200
    payload = response.json()["data"]
    assert payload["status"] == "queued"
    assert payload["project_id"] == project.project_id
    assert payload["collection_id"] == collection.collection_id
    publisher.enqueue_task.assert_awaited_once()
    args = publisher.enqueue_task.await_args
    assert args.args[0] == WorkerTaskType.EXPORT_COLLECTION_BUNDLE
    assert args.kwargs["export_id"] == payload["export_id"]
    assert args.kwargs["queue_id"] == payload["queue_id"]


def test_create_collection_bundle_export_rejects_project_mismatch(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
) -> None:
    project, _ = _seed_scope(db)
    _, other_collection = _seed_scope(db)

    response = client.post(
        f"{settings.API_V1_STR}/collection-bundle-exports",
        headers=superuser_token_headers,
        json={
            "project_id": project.project_id,
            "collection_id": other_collection.collection_id,
        },
    )

    assert response.status_code == 400
    assert response.json()["message"] == "collection_id does not belong to the given project_id"


def test_create_collection_bundle_export_requires_admin_even_with_project_write(
    client: TestClient,
    db: Session,
) -> None:
    project, collection = _seed_scope(db)
    headers = _create_user_headers(db, client, project_id=project.project_id)

    create_resp = client.post(
        f"{settings.API_V1_STR}/collection-bundle-exports",
        headers=headers,
        json={
            "project_id": project.project_id,
            "collection_id": collection.collection_id,
        },
    )
    list_resp = client.get(
        f"{settings.API_V1_STR}/collection-bundle-exports",
        headers=headers,
        params={"project_id": project.project_id},
    )

    assert create_resp.status_code == 403
    assert list_resp.status_code == 403


def test_collection_bundle_export_rejects_non_admin_read_and_download(
    client: TestClient,
    db: Session,
    tmp_path: Path,
    monkeypatch,
) -> None:
    project, collection = _seed_scope(db)
    monkeypatch.setattr(settings, "MEDIA_ROOT", str(tmp_path))
    record = _seed_completed_export(
        db,
        tmp_path,
        project_id=project.project_id,
        collection_id=collection.collection_id,
    )
    non_admin_headers = _create_user_headers(db, client, project_id=project.project_id)

    get_resp = client.get(
        f"{settings.API_V1_STR}/collection-bundle-exports/{record.export_id}",
        headers=non_admin_headers,
    )
    ticket_resp = client.post(
        f"{settings.API_V1_STR}/collection-bundle-exports/{record.export_id}/download-tickets",
        headers=non_admin_headers,
    )
    file_resp = client.get(
        f"{settings.API_V1_STR}/collection-bundle-exports/{record.export_id}/file",
        headers=non_admin_headers,
    )

    assert get_resp.status_code == 403
    assert ticket_resp.status_code == 403
    assert file_resp.status_code == 403


def test_collection_bundle_export_download(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    monkeypatch,
    tmp_path: Path,
) -> None:
    project, collection = _seed_scope(db)
    monkeypatch.setattr(settings, "MEDIA_ROOT", str(tmp_path))
    queue = Queue(
        type="offline_export",
        user_id=1,
        total=1,
        completed=1,
        status=QueueStatus.COMPLETED,
    )
    db.add(queue)
    db.commit()
    db.refresh(queue)
    relative_path = Path("offline_exports") / "1" / "ready.zip"
    target = tmp_path / relative_path
    target.parent.mkdir(parents=True)
    target.write_bytes(b"bundle-content")
    record = CollectionBundleExport(
        project_id=project.project_id,
        collection_id=collection.collection_id,
        user_id=1,
        queue_id=queue.queue_id,
        status="completed",
        filename="collection.zip",
        path=relative_path.as_posix(),
        size_b=target.stat().st_size,
        creation_date=datetime.now(UTC).replace(tzinfo=None),
        completion_date=datetime.now(UTC).replace(tzinfo=None),
        expires_at=(datetime.now(UTC) + timedelta(hours=1)).replace(tzinfo=None),
    )
    db.add(record)
    db.commit()
    db.refresh(record)

    response = client.get(
        f"{settings.API_V1_STR}/collection-bundle-exports/{record.export_id}/file",
        headers=superuser_token_headers,
    )

    assert response.status_code == 200
    assert response.content == b"bundle-content"
    assert response.headers["content-type"] == "application/zip"


def test_collection_bundle_export_expired_download_returns_gone(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    monkeypatch,
    tmp_path: Path,
) -> None:
    project, collection = _seed_scope(db)
    monkeypatch.setattr(settings, "MEDIA_ROOT", str(tmp_path))
    queue = Queue(type="offline_export", user_id=1, total=1, status=QueueStatus.COMPLETED)
    db.add(queue)
    db.commit()
    db.refresh(queue)
    target = tmp_path / "offline_exports" / "expired.zip"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"expired")
    record = CollectionBundleExport(
        project_id=project.project_id,
        collection_id=collection.collection_id,
        user_id=1,
        queue_id=queue.queue_id,
        status="completed",
        filename="expired.zip",
        path="offline_exports/expired.zip",
        creation_date=datetime.now(UTC).replace(tzinfo=None),
        expires_at=(datetime.now(UTC) - timedelta(minutes=1)).replace(tzinfo=None),
    )
    db.add(record)
    db.commit()
    db.refresh(record)

    response = client.get(
        f"{settings.API_V1_STR}/collection-bundle-exports/{record.export_id}/file",
        headers=superuser_token_headers,
    )

    assert response.status_code == 410
    assert not target.exists()


def test_list_collection_bundle_exports_by_project_and_collection(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
) -> None:
    project, collection1 = _seed_scope(db)
    suffix = uuid4().hex[:8]
    collection2 = Collection(
        name=f"Bundle Collection 2 {suffix}",
        creator_id=1,
    )
    db.add(collection2)
    db.commit()
    db.refresh(collection2)
    db.add(
        ProjectCollection(
            project_id=project.project_id,
            collection_id=collection2.collection_id,
        )
    )
    db.commit()

    queue1 = Queue(type="offline_export", user_id=1, total=1, status=QueueStatus.COMPLETED)
    queue2 = Queue(type="offline_export", user_id=1, total=1, status=QueueStatus.COMPLETED)
    db.add(queue1)
    db.add(queue2)
    db.commit()
    db.refresh(queue1)
    db.refresh(queue2)

    now = datetime.now(UTC).replace(tzinfo=None)
    record1 = CollectionBundleExport(
        project_id=project.project_id,
        collection_id=collection1.collection_id,
        user_id=1,
        queue_id=queue1.queue_id,
        status="completed",
        filename="col1.zip",
        creation_date=now,
        expires_at=now + timedelta(hours=1),
    )
    record2 = CollectionBundleExport(
        project_id=project.project_id,
        collection_id=collection2.collection_id,
        user_id=1,
        queue_id=queue2.queue_id,
        status="completed",
        filename="col2.zip",
        creation_date=now,
        expires_at=now + timedelta(hours=1),
    )
    db.add(record1)
    db.add(record2)
    db.commit()

    # List all exports for project
    res_all = client.get(
        f"{settings.API_V1_STR}/collection-bundle-exports?project_id={project.project_id}",
        headers=superuser_token_headers,
    )
    assert res_all.status_code == 200
    all_exports = res_all.json()["data"]
    export_ids_all = [item["export_id"] for item in all_exports]
    assert str(record1.export_id) in export_ids_all
    assert str(record2.export_id) in export_ids_all

    # List exports filtered by collection1
    res_col1 = client.get(
        f"{settings.API_V1_STR}/collection-bundle-exports?project_id={project.project_id}&collection_id={collection1.collection_id}",
        headers=superuser_token_headers,
    )
    assert res_col1.status_code == 200
    col1_exports = res_col1.json()["data"]
    export_ids_col1 = [item["export_id"] for item in col1_exports]
    assert str(record1.export_id) in export_ids_col1
    assert str(record2.export_id) not in export_ids_col1


def test_collection_bundle_export_download_with_ticket_and_range(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    monkeypatch,
    tmp_path: Path,
) -> None:
    project, collection = _seed_scope(db)
    monkeypatch.setattr(settings, "MEDIA_ROOT", str(tmp_path))
    record = _seed_completed_export(
        db,
        tmp_path,
        project_id=project.project_id,
        collection_id=collection.collection_id,
        content=b"bundle-streaming-content",
    )
    redis = FakeRedis()
    app.dependency_overrides[get_redis_client] = _override_redis(redis)
    try:
        ticket_response = client.post(
            f"{settings.API_V1_STR}/collection-bundle-exports/{record.export_id}/download-tickets",
            headers=superuser_token_headers,
        )
        assert ticket_response.status_code == 200
        ticket_data = ticket_response.json()["data"]
        ticket = ticket_data["ticket"]
        assert ticket
        assert ticket_data["expires_in_seconds"] > 0
        assert ticket_data["expires_at"]

        download_response = client.get(
            f"{settings.API_V1_STR}/collection-bundle-exports/{record.export_id}/file",
            params={"ticket": ticket},
        )
        assert download_response.status_code == 200
        assert download_response.content == b"bundle-streaming-content"
        assert download_response.headers["content-type"] == "application/zip"
        assert "attachment" in download_response.headers["content-disposition"]
        assert "collection.zip" in download_response.headers["content-disposition"]
        assert download_response.headers["cache-control"] == "private, no-store"
        assert download_response.headers["referrer-policy"] == "no-referrer"
        assert download_response.headers["accept-ranges"] == "bytes"

        range_response = client.get(
            f"{settings.API_V1_STR}/collection-bundle-exports/{record.export_id}/file",
            params={"ticket": ticket},
            headers={"Range": "bytes=0-5"},
        )
        assert range_response.status_code == 206
        assert range_response.content == b"bundle"
    finally:
        app.dependency_overrides.pop(get_redis_client, None)


def test_collection_bundle_export_download_rejects_unauthenticated_and_cross_export_ticket(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    monkeypatch,
    tmp_path: Path,
) -> None:
    project, collection = _seed_scope(db)
    monkeypatch.setattr(settings, "MEDIA_ROOT", str(tmp_path))
    record1 = _seed_completed_export(
        db,
        tmp_path,
        project_id=project.project_id,
        collection_id=collection.collection_id,
        filename="bundle1.zip",
    )
    record2 = _seed_completed_export(
        db,
        tmp_path,
        project_id=project.project_id,
        collection_id=collection.collection_id,
        filename="bundle2.zip",
    )
    redis = FakeRedis()
    app.dependency_overrides[get_redis_client] = _override_redis(redis)
    try:
        unauth = client.get(
            f"{settings.API_V1_STR}/collection-bundle-exports/{record1.export_id}/file"
        )
        assert unauth.status_code == 401

        invalid = client.get(
            f"{settings.API_V1_STR}/collection-bundle-exports/{record1.export_id}/file",
            params={"ticket": "missing-ticket"},
        )
        assert invalid.status_code == 401

        ticket_response = client.post(
            f"{settings.API_V1_STR}/collection-bundle-exports/{record1.export_id}/download-tickets",
            headers=superuser_token_headers,
        )
        ticket = ticket_response.json()["data"]["ticket"]

        cross_export = client.get(
            f"{settings.API_V1_STR}/collection-bundle-exports/{record2.export_id}/file",
            params={"ticket": ticket},
        )
        assert cross_export.status_code == 401
    finally:
        app.dependency_overrides.pop(get_redis_client, None)


def test_collection_bundle_export_download_ticket_permission_and_revocation(
    client: TestClient,
    db: Session,
    monkeypatch,
    tmp_path: Path,
) -> None:
    project, collection = _seed_scope(db)
    monkeypatch.setattr(settings, "MEDIA_ROOT", str(tmp_path))
    password = "testpassword123"
    admin_role = db.exec(select(Role).where(Role.code == "administrator")).one()
    user_role = db.exec(select(Role).where(Role.name == "User")).one()
    admin_user = user_repository.create(
        session=db,
        obj_in=UserCreate(
            username=random_lower_string()[:20],
            name="Admin Exporter",
            email=random_email(),
            password=password,
        ),
    )
    admin_user.role_id = admin_role.role_id
    db.add(admin_user)
    db.commit()
    db.refresh(admin_user)
    admin_headers = user_authentication_headers(
        client=client,
        username=admin_user.username,
        password=password,
    )
    other_headers = _create_user_headers(db, client, project_id=project.project_id)

    record = _seed_completed_export(
        db,
        tmp_path,
        project_id=project.project_id,
        collection_id=collection.collection_id,
        user_id=admin_user.user_id,
    )
    redis = FakeRedis()
    app.dependency_overrides[get_redis_client] = _override_redis(redis)
    try:
        other_ticket = client.post(
            f"{settings.API_V1_STR}/collection-bundle-exports/{record.export_id}/download-tickets",
            headers=other_headers,
        )
        assert other_ticket.status_code == 403

        admin_ticket = client.post(
            f"{settings.API_V1_STR}/collection-bundle-exports/{record.export_id}/download-tickets",
            headers=admin_headers,
        )
        assert admin_ticket.status_code == 200
        ticket = admin_ticket.json()["data"]["ticket"]

        # Demote user from administrator and verify the previously minted ticket is immediately rejected.
        admin_user.role_id = user_role.role_id
        db.add(admin_user)
        db.commit()
        revoked_download = client.get(
            f"{settings.API_V1_STR}/collection-bundle-exports/{record.export_id}/file",
            params={"ticket": ticket},
        )
        assert revoked_download.status_code == 403
    finally:
        app.dependency_overrides.pop(get_redis_client, None)


def test_collection_bundle_export_download_ticket_rejects_non_ready_and_expired(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    monkeypatch,
    tmp_path: Path,
) -> None:
    project, collection = _seed_scope(db)
    monkeypatch.setattr(settings, "MEDIA_ROOT", str(tmp_path))
    queue = Queue(type="offline_export", user_id=1, total=1, status=QueueStatus.PENDING)
    db.add(queue)
    db.commit()
    db.refresh(queue)
    queued = CollectionBundleExport(
        project_id=project.project_id,
        collection_id=collection.collection_id,
        user_id=1,
        queue_id=queue.queue_id,
        status="queued",
        creation_date=datetime.now(UTC).replace(tzinfo=None),
    )
    db.add(queued)
    db.commit()
    db.refresh(queued)

    redis = FakeRedis()
    app.dependency_overrides[get_redis_client] = _override_redis(redis)
    try:
        queued_resp = client.post(
            f"{settings.API_V1_STR}/collection-bundle-exports/{queued.export_id}/download-tickets",
            headers=superuser_token_headers,
        )
        assert queued_resp.status_code == 409
    finally:
        app.dependency_overrides.pop(get_redis_client, None)


def test_create_collection_bundle_export_rejects_insufficient_storage(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    monkeypatch,
) -> None:
    project, collection = _seed_scope(db)
    publisher = FakePublisher()
    monkeypatch.setattr(settings, "STORAGE_MIN_FREE_PERCENT", 5.0)
    monkeypatch.setattr(
        "app.services.collection_bundle_export_service.offline_bundle_service.estimate_collection_bundle_export_bytes",
        lambda _session, _collection_id: 20 * 1024**3,
    )
    monkeypatch.setattr(
        "app.services.storage_service.shutil.disk_usage",
        lambda _path: SimpleNamespace(total=100 * 1024**3, free=10 * 1024**3),
    )
    app.dependency_overrides[get_task_publisher] = lambda: publisher
    try:
        response = client.post(
            f"{settings.API_V1_STR}/collection-bundle-exports",
            headers=superuser_token_headers,
            json={
                "project_id": project.project_id,
                "collection_id": collection.collection_id,
            },
        )
    finally:
        app.dependency_overrides.pop(get_task_publisher, None)

    assert response.status_code == 507
    assert "Insufficient disk space for collection bundle export" in response.json()["message"]
    publisher.enqueue_task.assert_not_called()
    assert db.exec(
        select(CollectionBundleExport).where(
            CollectionBundleExport.collection_id == collection.collection_id
        )
    ).first() is None


