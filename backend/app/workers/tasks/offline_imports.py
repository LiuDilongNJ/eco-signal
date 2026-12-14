from __future__ import annotations

import asyncio
import logging
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from fastapi import HTTPException
from redis.exceptions import RedisError
from sqlmodel import Session

from app.api.deps import get_redis_client
from app.core.db import engine
from app.core.task_cancellation import (
    TASK_CANCELLED_MESSAGE,
    CancellationToken,
    TaskCancelledError,
)
from app.enums import QueueStatus
from app.media_paths import media_root
from app.models import FileUpload, Queue, User
from app.services import offline_bundle_service
from app.services.data_import_service import data_import_service

logger = logging.getLogger(__name__)


def _cleanup_after_timestamp() -> str:
    return (datetime.now(UTC) + timedelta(days=7)).replace(tzinfo=None).strftime("%Y-%m-%d %H:%M:%S")


async def _update_import_context(batch_id: str, **updates: Any) -> None:
    """Persist offline import state updates to Redis with brief retry on transient errors."""
    for attempt in range(3):
        try:
            async for redis in get_redis_client():
                await data_import_service.update_context(redis, batch_id, **updates)
                break
            return
        except RedisError:
            if attempt == 2:
                logger.warning(
                    "Failed to update offline import context in Redis: batch_id=%s status=%s",
                    batch_id,
                    updates.get("status"),
                    exc_info=True,
                )
                return
            await asyncio.sleep(0.2 * (attempt + 1))


def _execute_bundle_import(
    *,
    project_id: int,
    uploader_id: int,
    file_upload_id: int,
    batch_id: str,
    queue_id: int,
    cancellation_token: CancellationToken | None,
) -> Any:
    """Run blocking bundle extraction and DB persistence in a worker thread with its own session."""
    with Session(engine) as session:
        file_upload = session.get(FileUpload, file_upload_id)
        uploader = session.get(User, uploader_id)
        if file_upload is None or uploader is None:
            raise RuntimeError("Offline import context not found")
        return offline_bundle_service.import_collection_bundle_from_file_upload(
            session,
            project_id=project_id,
            file_upload=file_upload,
            uploader=uploader,
            batch_id=batch_id,
            cancellation_token=cancellation_token,
            queue_id=queue_id,
            defer_cleanup=True,
        )


async def import_collection_bundle(
    ctx: dict[str, Any],
    batch_id: str,
    project_id: int,
    uploader_id: int,
    file_upload_id: int,
    queue_id: int,
) -> dict[str, Any]:
    """Process an uploaded offline bundle after chunk merge completes."""
    cancellation_token: CancellationToken | None = ctx.get("cancellation_token")
    if cancellation_token is not None:
        cancellation_token.raise_if_cancelled()

    zip_path: Path | None = None
    with Session(engine) as session:
        queue = session.get(Queue, queue_id)
        file_upload = session.get(FileUpload, file_upload_id)
        uploader = session.get(User, uploader_id)
        if queue is None or file_upload is None or uploader is None:
            logger.error(
                "Offline import task missing context: batch_id=%s queue_id=%s file_upload_id=%s uploader_id=%s",
                batch_id,
                queue_id,
                file_upload_id,
                uploader_id,
            )
            return {"error": "Offline import context not found"}

        if file_upload.path:
            zip_path = media_root() / file_upload.path
        queue.total = 1
        file_upload.status = 2
        session.add(queue)
        session.add(file_upload)
        session.commit()

    await _update_import_context(
        batch_id,
        status="running",
        error=None,
        queue_id=queue_id,
        file_upload_id=file_upload_id,
    )

    try:
        result = await asyncio.to_thread(
            _execute_bundle_import,
            project_id=project_id,
            uploader_id=uploader_id,
            file_upload_id=file_upload_id,
            batch_id=batch_id,
            queue_id=queue_id,
            cancellation_token=cancellation_token,
        )
    except TaskCancelledError:
        await _update_import_context(
            batch_id,
            status="cancelled",
            error=None,
            queue_id=queue_id,
            file_upload_id=file_upload_id,
            cleanup_after=_cleanup_after_timestamp(),
        )
        raise
    except asyncio.CancelledError:
        if cancellation_token is not None:
            cancellation_token.cancel()
        cancel_message = "Offline import task cancelled by worker shutdown"
        resolved_status = "failed"
        resolved_error: str | None = cancel_message
        with Session(engine) as session:
            queue = session.get(Queue, queue_id)
            file_upload = session.get(FileUpload, file_upload_id)
            if queue is not None:
                if queue.status == QueueStatus.COMPLETED:
                    resolved_status = "completed"
                    resolved_error = None
                elif queue.status == QueueStatus.ERROR and queue.error == TASK_CANCELLED_MESSAGE:
                    resolved_status = "cancelled"
                    resolved_error = None
                else:
                    queue.status = QueueStatus.ERROR
                    queue.completed = 0
                    queue.total = 1
                    queue.error = cancel_message
                    queue.stop_time = datetime.now(UTC).replace(tzinfo=None)
                    session.add(queue)
                    if file_upload is not None:
                        file_upload.status = 4
                        file_upload.error = cancel_message
                        session.add(file_upload)
                    session.commit()
        await _update_import_context(
            batch_id,
            status=resolved_status,
            error=resolved_error,
            queue_id=queue_id,
            file_upload_id=file_upload_id,
            cleanup_after=None if resolved_status == "completed" else _cleanup_after_timestamp(),
        )
        raise
    except Exception as exc:  # noqa: BLE001
        logger.exception("Offline bundle import failed for batch_id=%s", batch_id)
        error_message = (
            exc.detail
            if isinstance(exc, HTTPException) and isinstance(exc.detail, str)
            else str(exc)
        )
        with Session(engine) as session:
            queue = session.get(Queue, queue_id)
            file_upload = session.get(FileUpload, file_upload_id)
            if queue is None or file_upload is None:
                return {"error": error_message, "batch_id": batch_id}
            if queue.status == QueueStatus.ERROR and queue.error == TASK_CANCELLED_MESSAGE:
                await _update_import_context(
                    batch_id,
                    status="cancelled",
                    error=None,
                    queue_id=queue_id,
                    file_upload_id=file_upload_id,
                    cleanup_after=_cleanup_after_timestamp(),
                )
                raise TaskCancelledError("Task cancellation requested") from exc
            file_upload.status = 4
            file_upload.error = error_message
            queue.status = QueueStatus.ERROR
            queue.completed = 0
            queue.total = 1
            queue.error = error_message
            queue.stop_time = datetime.now(UTC).replace(tzinfo=None)
            session.add(file_upload)
            session.add(queue)
            session.commit()

        await _update_import_context(
            batch_id,
            status="failed",
            error=error_message,
            queue_id=queue_id,
            file_upload_id=file_upload_id,
            cleanup_after=_cleanup_after_timestamp(),
        )
        return {"error": error_message, "batch_id": batch_id}

    try:
        with Session(engine) as session:
            queue = session.get(Queue, queue_id)
            file_upload = session.get(FileUpload, file_upload_id)
            if queue is None or file_upload is None:
                return {"error": "Offline import context not found", "batch_id": batch_id}
            if cancellation_token is not None and queue.status != QueueStatus.COMPLETED:
                cancellation_token.raise_if_cancelled()
            if queue.status == QueueStatus.ERROR and queue.error == TASK_CANCELLED_MESSAGE:
                await _update_import_context(
                    batch_id,
                    status="cancelled",
                    error=None,
                    queue_id=queue_id,
                    file_upload_id=file_upload_id,
                    cleanup_after=_cleanup_after_timestamp(),
                )
                raise TaskCancelledError("Task cancellation requested")
            if queue.status != QueueStatus.COMPLETED:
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

        # Publish terminal status to Redis before deleting large temporary directories.
        await _update_import_context(
            batch_id,
            status="completed",
            error=None,
            queue_id=queue_id,
            file_upload_id=file_upload_id,
            cleanup_after=None,
            summary_json=result.model_dump(mode="json"),
        )
        return {
            "status": "success",
            "batch_id": batch_id,
            "collection_id": result.collection_id,
        }
    finally:
        await asyncio.to_thread(
            offline_bundle_service.cleanup_offline_import_artifacts,
            batch_id=batch_id,
            zip_path=zip_path,
        )
