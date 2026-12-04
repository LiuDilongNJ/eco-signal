import json
from datetime import UTC, datetime, timedelta
from pathlib import Path
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest
from fastapi import HTTPException
from redis.exceptions import RedisError

from app.enums import QueueStatus
from app.models import CollectionBundleExport, Queue, User
from app.services import collection_bundle_export_service


def _record(**overrides) -> CollectionBundleExport:
    values = {
        "export_id": uuid4(),
        "project_id": 10,
        "collection_id": 20,
        "user_id": 1,
        "queue_id": 30,
        "status": "queued",
        "creation_date": datetime.now(UTC).replace(tzinfo=None),
    }
    values.update(overrides)
    return CollectionBundleExport(**values)


@pytest.mark.anyio
async def test_create_export_marks_queue_and_record_failed_when_publish_fails() -> None:
    session = MagicMock()
    queue_ids = iter([31])

    def refresh(item) -> None:
        if isinstance(item, Queue) and item.queue_id is None:
            item.queue_id = next(queue_ids)

    session.refresh.side_effect = refresh
    publisher = MagicMock()
    publisher.enqueue_task = AsyncMock(side_effect=RuntimeError("broker unavailable"))
    user = User(user_id=1, username="export-user", name="Export User", email="export@example.com")

    with pytest.raises(HTTPException) as exc_info:
        await collection_bundle_export_service.create_export(
            session,
            project_id=10,
            collection_id=20,
            current_user=user,
            publisher=publisher,
        )

    assert exc_info.value.status_code == 503
    added = [call.args[0] for call in session.add.call_args_list]
    queue = next(item for item in added if isinstance(item, Queue))
    record = next(item for item in added if isinstance(item, CollectionBundleExport))
    assert queue.status == QueueStatus.ERROR
    assert record.status == "failed"
    assert record.error == "broker unavailable"


def test_list_exports_filters_expired_records_and_scopes_non_admin(monkeypatch) -> None:
    active = _record(status="queued")
    expired = _record(
        status="completed",
        expires_at=(datetime.now(UTC) - timedelta(minutes=1)).replace(tzinfo=None),
    )
    session = MagicMock()
    repository = MagicMock()
    repository.list_recent.return_value = [active, expired]
    monkeypatch.setattr(
        collection_bundle_export_service,
        "collection_bundle_export_repository",
        repository,
    )
    user = User(user_id=8, username="reader", name="Reader", email="reader@example.com")

    result = collection_bundle_export_service.list_exports(
        session,
        project_id=10,
        collection_id=20,
        current_user=user,
        is_admin=False,
    )

    assert [item.export_id for item in result] == [active.export_id]
    repository.list_recent.assert_called_once_with(
        session, project_id=10, collection_id=20, user_id=8
    )
    assert expired.status == "expired"


def test_get_export_missing_and_download_path_errors(monkeypatch, tmp_path: Path) -> None:
    repository = MagicMock()
    repository.get.return_value = None
    monkeypatch.setattr(
        collection_bundle_export_service,
        "collection_bundle_export_repository",
        repository,
    )
    with pytest.raises(HTTPException) as missing:
        collection_bundle_export_service.get_export(MagicMock(), uuid4())
    assert missing.value.status_code == 404

    with pytest.raises(HTTPException) as expired:
        collection_bundle_export_service.get_download_path(_record(status="expired"))
    assert expired.value.status_code == 410
    with pytest.raises(HTTPException) as pending:
        collection_bundle_export_service.get_download_path(_record(status="queued"))
    assert pending.value.status_code == 409

    monkeypatch.setattr(collection_bundle_export_service, "media_root", lambda: tmp_path)
    with pytest.raises(HTTPException) as unsafe:
        collection_bundle_export_service.get_download_path(
            _record(status="completed", path="../outside.zip", filename="outside.zip")
        )
    assert unsafe.value.status_code == 500
    with pytest.raises(HTTPException) as missing_file:
        collection_bundle_export_service.get_download_path(
            _record(status="completed", path="offline_exports/missing.zip", filename="missing.zip")
        )
    assert missing_file.value.status_code == 410


def test_mark_cancelled_exports_removes_artifacts(monkeypatch, tmp_path: Path) -> None:
    target = tmp_path / "offline_exports" / "user" / "bundle.zip"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"bundle")
    record = _record(
        status="completed",
        path="offline_exports/user/bundle.zip",
        filename="bundle.zip",
    )
    repository = MagicMock()
    repository.get_by_queue_ids.return_value = [record]
    monkeypatch.setattr(
        collection_bundle_export_service,
        "collection_bundle_export_repository",
        repository,
    )
    monkeypatch.setattr(collection_bundle_export_service, "media_root", lambda: tmp_path)
    session = MagicMock()

    collection_bundle_export_service.mark_cancelled_exports(session, [record.queue_id])

    assert not target.exists()
    assert record.status == "cancelled"
    assert record.path is None
    session.commit.assert_called_once()

    repository.get_by_queue_ids.return_value = []
    session.reset_mock()
    collection_bundle_export_service.mark_cancelled_exports(session, [999])
    session.commit.assert_not_called()


def test_delete_queue_exports_removes_artifacts_and_records(monkeypatch, tmp_path: Path) -> None:
    target = tmp_path / "offline_exports" / "user" / "bundle.zip"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"bundle")
    record = _record(
        status="completed",
        path="offline_exports/user/bundle.zip",
        filename="bundle.zip",
    )
    monkeypatch.setattr(collection_bundle_export_service, "media_root", lambda: tmp_path)
    session = MagicMock()

    collection_bundle_export_service.delete_queue_exports(session, [record])

    assert not target.exists()
    session.delete.assert_called_once_with(record)


def test_remove_artifact_tolerates_empty_path_and_nonempty_parent(
    monkeypatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setattr(collection_bundle_export_service, "media_root", lambda: tmp_path)
    collection_bundle_export_service._remove_artifact_file(_record(path=None))

    directory = tmp_path / "offline_exports" / "shared"
    directory.mkdir(parents=True)
    (directory / "keep.txt").write_text("keep")
    target = directory / "remove.zip"
    target.write_bytes(b"remove")
    collection_bundle_export_service._remove_artifact_file(
        _record(path="offline_exports/shared/remove.zip")
    )

    assert not target.exists()
    assert directory.exists()


@pytest.mark.anyio
async def test_create_download_ticket_stores_payload_with_bounded_ttl(
    monkeypatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setattr(collection_bundle_export_service, "media_root", lambda: tmp_path)
    target = tmp_path / "offline_exports" / "ready.zip"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"zip-bytes")

    redis = MagicMock()
    redis.set = AsyncMock()
    user = User(user_id=7, username="owner", name="Owner", email="owner@example.com")

    short_record = _record(
        status="completed",
        path="offline_exports/ready.zip",
        filename="ready.zip",
        expires_at=(datetime.now(UTC) + timedelta(seconds=120)).replace(tzinfo=None),
    )
    ticket = await collection_bundle_export_service.create_download_ticket(
        redis,
        short_record,
        current_user=user,
    )
    assert ticket.ticket
    assert 1 <= ticket.expires_in_seconds <= 120
    key, payload_raw = redis.set.await_args.args
    assert key.endswith(f":{ticket.ticket}")
    assert json.loads(payload_raw) == {
        "export_id": str(short_record.export_id),
        "user_id": 7,
    }
    assert redis.set.await_args.kwargs["ex"] == ticket.expires_in_seconds

    redis.set.reset_mock()
    long_record = _record(
        status="completed",
        path="offline_exports/ready.zip",
        filename="ready.zip",
        expires_at=(datetime.now(UTC) + timedelta(hours=2)).replace(tzinfo=None),
    )
    long_ticket = await collection_bundle_export_service.create_download_ticket(
        redis,
        long_record,
        current_user=user,
    )
    assert long_ticket.expires_in_seconds == collection_bundle_export_service.DOWNLOAD_TICKET_TTL_SECONDS


@pytest.mark.anyio
async def test_create_download_ticket_handles_expired_and_redis_error(
    monkeypatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setattr(collection_bundle_export_service, "media_root", lambda: tmp_path)
    target = tmp_path / "offline_exports" / "ready.zip"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"zip-bytes")

    user = User(user_id=7, username="owner", name="Owner", email="owner@example.com")
    redis = MagicMock()
    redis.set = AsyncMock(side_effect=RedisError("redis down"))

    expired_record = _record(
        status="completed",
        path="offline_exports/ready.zip",
        filename="ready.zip",
        expires_at=(datetime.now(UTC) - timedelta(seconds=1)).replace(tzinfo=None),
    )
    with pytest.raises(HTTPException) as expired_exc:
        await collection_bundle_export_service.create_download_ticket(
            redis,
            expired_record,
            current_user=user,
        )
    assert expired_exc.value.status_code == 410

    ready_record = _record(
        status="completed",
        path="offline_exports/ready.zip",
        filename="ready.zip",
        expires_at=(datetime.now(UTC) + timedelta(hours=1)).replace(tzinfo=None),
    )
    with pytest.raises(HTTPException) as redis_exc:
        await collection_bundle_export_service.create_download_ticket(
            redis,
            ready_record,
            current_user=user,
        )
    assert redis_exc.value.status_code == 503


@pytest.mark.anyio
async def test_resolve_download_ticket_user_success_and_error_cases() -> None:
    export_id = uuid4()
    active_user = User(
        user_id=7,
        username="owner",
        name="Owner",
        email="owner@example.com",
        active=True,
    )
    inactive_user = User(
        user_id=8,
        username="inactive",
        name="Inactive",
        email="inactive@example.com",
        active=False,
    )
    session = MagicMock()
    session.get.side_effect = lambda _model, uid: {7: active_user, 8: inactive_user}.get(uid)

    redis = MagicMock()
    redis.get = AsyncMock(
        return_value=json.dumps({"export_id": str(export_id), "user_id": 7}).encode("utf-8")
    )
    resolved = await collection_bundle_export_service.resolve_download_ticket_user(
        session,
        redis,
        export_id=export_id,
        ticket="valid-ticket",
    )
    assert resolved is active_user

    with pytest.raises(HTTPException) as blank_exc:
        await collection_bundle_export_service.resolve_download_ticket_user(
            session,
            redis,
            export_id=export_id,
            ticket="   ",
        )
    assert blank_exc.value.status_code == 401

    redis.get = AsyncMock(side_effect=RedisError("redis down"))
    with pytest.raises(HTTPException) as redis_exc:
        await collection_bundle_export_service.resolve_download_ticket_user(
            session,
            redis,
            export_id=export_id,
            ticket="valid-ticket",
        )
    assert redis_exc.value.status_code == 503

    for bad_raw in [
        None,
        b"not-json",
        json.dumps(["not-a-dict"]).encode("utf-8"),
        json.dumps({"export_id": str(uuid4()), "user_id": 7}).encode("utf-8"),
        json.dumps({"export_id": str(export_id), "user_id": "7"}).encode("utf-8"),
        json.dumps({"export_id": str(export_id), "user_id": 8}).encode("utf-8"),
        json.dumps({"export_id": str(export_id), "user_id": 999}).encode("utf-8"),
    ]:
        redis.get = AsyncMock(return_value=bad_raw)
        with pytest.raises(HTTPException) as bad_exc:
            await collection_bundle_export_service.resolve_download_ticket_user(
                session,
                redis,
                export_id=export_id,
                ticket="bad-ticket",
            )
        assert bad_exc.value.status_code == 401
