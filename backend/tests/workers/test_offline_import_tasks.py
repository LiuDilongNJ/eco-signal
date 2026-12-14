"""Unit tests for offline import worker task (workers/tasks/offline_imports.py)."""
import asyncio
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi import HTTPException

from app.core.task_cancellation import CancellationToken
from app.models import FileUpload, Queue, User
from app.workers.tasks.offline_imports import import_collection_bundle


@pytest.mark.anyio
class TestOfflineImportTask:
    """Tests for the import_collection_bundle ARQ task."""

    async def test_import_marks_queue_running_then_completed(self):
        """Successful imports update both queue and lightweight context states."""
        mock_session = MagicMock()
        queue = Queue(queue_id=9, type="offline_import", user_id=1, total=1, status=0)
        file_upload = FileUpload(
            file_upload_id=5,
            filename="bundle.zip",
            name="bundle.zip",
            path="tmp/pending/1/bundle.zip",
            uploader_id=1,
            directory=1,
            status=1,
        )
        uploader = User(user_id=1, username="admin", name="Admin", email="admin@example.com", password="x", role_id=1)
        result_payload = MagicMock(collection_id=77)
        result_payload.model_dump.return_value = {"collection_id": 77}
        mock_session.get.side_effect = [queue, file_upload, uploader, file_upload, uploader, queue, file_upload]

        async def fake_pool():
            redis = MagicMock()
            yield redis

        call_order: list[str] = []

        async def record_update_context(*_args, **kwargs):
            call_order.append(f"redis:{kwargs.get('status')}")

        def record_cleanup(**_kwargs):
            call_order.append("cleanup")

        with patch("app.workers.tasks.offline_imports.Session", return_value=mock_session):
            mock_session.__enter__ = MagicMock(return_value=mock_session)
            mock_session.__exit__ = MagicMock(return_value=False)
            with patch("app.workers.tasks.offline_imports.get_redis_client", side_effect=[fake_pool(), fake_pool()]), \
                patch("app.workers.tasks.offline_imports.data_import_service.update_context", side_effect=record_update_context) as mock_update_context, \
                patch("app.workers.tasks.offline_imports.offline_bundle_service.import_collection_bundle_from_file_upload", return_value=result_payload) as mock_import, \
                patch("app.workers.tasks.offline_imports.offline_bundle_service.cleanup_offline_import_artifacts", side_effect=record_cleanup) as mock_cleanup:
                result = await import_collection_bundle(
                    ctx={},
                    batch_id="offline-batch",
                    project_id=12,
                    uploader_id=1,
                    file_upload_id=5,
                    queue_id=9,
                )

        assert result["status"] == "success"
        assert queue.status == 2
        assert queue.completed == 1
        assert file_upload.status == 3
        assert mock_import.call_args.kwargs["batch_id"] == "offline-batch"
        assert mock_import.call_args.kwargs["defer_cleanup"] is True
        assert mock_update_context.await_args_list[0].kwargs["status"] == "running"
        assert mock_update_context.await_args_list[1].kwargs["status"] == "completed"
        assert call_order == ["redis:running", "redis:completed", "cleanup"]
        assert mock_cleanup.call_args.kwargs["batch_id"] == "offline-batch"

    async def test_import_marks_queue_error_on_failure(self):
        """Failed imports update queue and lightweight context to error states."""
        mock_session = MagicMock()
        queue = Queue(queue_id=10, type="offline_import", user_id=1, total=1, status=0)
        file_upload = FileUpload(
            file_upload_id=6,
            filename="bundle.zip",
            name="bundle.zip",
            path="tmp/pending/1/bundle.zip",
            uploader_id=1,
            directory=1,
            status=1,
        )
        uploader = User(user_id=1, username="admin", name="Admin", email="admin@example.com", password="x", role_id=1)
        mock_session.get.side_effect = [queue, file_upload, uploader, file_upload, uploader, queue, file_upload]

        async def fake_pool():
            redis = MagicMock()
            yield redis

        with patch("app.workers.tasks.offline_imports.Session", return_value=mock_session):
            mock_session.__enter__ = MagicMock(return_value=mock_session)
            mock_session.__exit__ = MagicMock(return_value=False)
            with patch("app.workers.tasks.offline_imports.get_redis_client", side_effect=[fake_pool(), fake_pool()]), \
                patch("app.workers.tasks.offline_imports.data_import_service.update_context", new=AsyncMock()) as mock_update_context, \
                patch("app.workers.tasks.offline_imports.offline_bundle_service.import_collection_bundle_from_file_upload", side_effect=RuntimeError("bad zip")):
                result = await import_collection_bundle(
                    ctx={},
                    batch_id="offline-batch",
                    project_id=12,
                    uploader_id=1,
                    file_upload_id=6,
                    queue_id=10,
                )

        assert result["error"] == "bad zip"
        assert queue.status == 3
        assert queue.error == "bad zip"
        assert file_upload.status == 4
        assert file_upload.error == "bad zip"
        assert mock_update_context.await_args_list[0].kwargs["status"] == "running"
        assert mock_update_context.await_args_list[1].kwargs["status"] == "failed"

    async def test_import_records_clean_http_exception_detail(self):
        """HTTPException failures persist the clean detail string without status code prefix."""
        mock_session = MagicMock()
        queue = Queue(queue_id=11, type="offline_import", user_id=1, total=1, status=0)
        file_upload = FileUpload(
            file_upload_id=7,
            filename="bundle.zip",
            name="bundle.zip",
            path="tmp/pending/1/bundle.zip",
            uploader_id=1,
            directory=1,
            status=1,
        )
        uploader = User(user_id=1, username="admin", name="Admin", email="admin@example.com", password="x", role_id=1)
        mock_session.get.side_effect = [queue, file_upload, uploader, file_upload, uploader, queue, file_upload]

        async def fake_pool():
            redis = MagicMock()
            yield redis

        with patch("app.workers.tasks.offline_imports.Session", return_value=mock_session):
            mock_session.__enter__ = MagicMock(return_value=mock_session)
            mock_session.__exit__ = MagicMock(return_value=False)
            with patch("app.workers.tasks.offline_imports.get_redis_client", side_effect=[fake_pool(), fake_pool()]), \
                patch("app.workers.tasks.offline_imports.data_import_service.update_context", new=AsyncMock()) as mock_update_context, \
                patch(
                    "app.workers.tasks.offline_imports.offline_bundle_service.import_collection_bundle_from_file_upload",
                    side_effect=HTTPException(status_code=507, detail="Insufficient disk space for collection bundle extraction"),
                ):
                result = await import_collection_bundle(
                    ctx={},
                    batch_id="offline-batch",
                    project_id=12,
                    uploader_id=1,
                    file_upload_id=7,
                    queue_id=11,
                )

        assert result["error"] == "Insufficient disk space for collection bundle extraction"
        assert queue.error == "Insufficient disk space for collection bundle extraction"
        assert file_upload.error == "Insufficient disk space for collection bundle extraction"
        assert mock_update_context.await_args_list[1].kwargs["error"] == "Insufficient disk space for collection bundle extraction"

    async def test_import_succeeds_even_if_deferred_cleanup_logs_error(self, tmp_path):
        """Committed imports stay completed when deferred artifact cleanup hits OSError."""
        mock_session = MagicMock()
        queue = Queue(queue_id=12, type="offline_import", user_id=1, total=1, status=0)
        file_upload = FileUpload(
            file_upload_id=8,
            filename="bundle.zip",
            name="bundle.zip",
            path="",
            uploader_id=1,
            directory=1,
            status=1,
        )
        uploader = User(user_id=1, username="admin", name="Admin", email="admin@example.com", password="x", role_id=1)
        result_payload = MagicMock(collection_id=88)
        result_payload.model_dump.return_value = {"collection_id": 88}
        mock_session.get.side_effect = [queue, file_upload, uploader, file_upload, uploader, queue, file_upload]
        extract_dir = tmp_path / "tmp" / "offline-imports" / "offline-batch-cleanup"
        extract_dir.mkdir(parents=True, exist_ok=True)

        async def fake_pool():
            redis = MagicMock()
            yield redis

        with patch("app.workers.tasks.offline_imports.Session", return_value=mock_session):
            mock_session.__enter__ = MagicMock(return_value=mock_session)
            mock_session.__exit__ = MagicMock(return_value=False)
            with patch("app.workers.tasks.offline_imports.get_redis_client", side_effect=[fake_pool(), fake_pool()]), \
                patch("app.workers.tasks.offline_imports.data_import_service.update_context", new=AsyncMock()) as mock_update_context, \
                patch("app.workers.tasks.offline_imports.offline_bundle_service.import_collection_bundle_from_file_upload", return_value=result_payload), \
                patch("app.services.offline_bundle_service.media_root", return_value=tmp_path), \
                patch("app.services.offline_bundle_service.shutil.rmtree", side_effect=OSError("busy")) as mock_rmtree:
                result = await import_collection_bundle(
                    ctx={},
                    batch_id="offline-batch-cleanup",
                    project_id=12,
                    uploader_id=1,
                    file_upload_id=8,
                    queue_id=12,
                )

        assert result["status"] == "success"
        assert queue.status == 2
        assert mock_update_context.await_args_list[1].kwargs["status"] == "completed"
        mock_rmtree.assert_called_once_with(extract_dir)

    async def test_import_cancelled_error_does_not_overwrite_completed_queue(self):
        """Worker shutdown CancelledError cancels token and preserves already-committed COMPLETED state."""
        mock_session = MagicMock()
        queue = Queue(queue_id=13, type="offline_import", user_id=1, total=1, status=0)
        completed_queue = Queue(queue_id=13, type="offline_import", user_id=1, total=1, completed=1, status=2)
        file_upload = FileUpload(
            file_upload_id=9,
            filename="bundle.zip",
            name="bundle.zip",
            path="tmp/pending/1/bundle.zip",
            uploader_id=1,
            directory=1,
            status=1,
        )
        uploader = User(user_id=1, username="admin", name="Admin", email="admin@example.com", password="x", role_id=1)
        mock_session.get.side_effect = [queue, file_upload, uploader, completed_queue, file_upload]
        token = CancellationToken()

        async def fake_pool():
            redis = MagicMock()
            yield redis

        with patch("app.workers.tasks.offline_imports.Session", return_value=mock_session):
            mock_session.__enter__ = MagicMock(return_value=mock_session)
            mock_session.__exit__ = MagicMock(return_value=False)
            with patch("app.workers.tasks.offline_imports.get_redis_client", side_effect=[fake_pool(), fake_pool()]), \
                patch("app.workers.tasks.offline_imports.data_import_service.update_context", new=AsyncMock()) as mock_update_context, \
                patch("app.workers.tasks.offline_imports.asyncio.to_thread", side_effect=asyncio.CancelledError):
                with pytest.raises(asyncio.CancelledError):
                    await import_collection_bundle(
                        ctx={"cancellation_token": token},
                        batch_id="offline-batch-cancelled-after-commit",
                        project_id=12,
                        uploader_id=1,
                        file_upload_id=9,
                        queue_id=13,
                    )

        assert token.is_cancelled is True
        assert mock_update_context.await_args_list[0].kwargs["status"] == "running"
        assert mock_update_context.await_args_list[1].kwargs["status"] == "completed"
        assert mock_update_context.await_args_list[1].kwargs["error"] is None

