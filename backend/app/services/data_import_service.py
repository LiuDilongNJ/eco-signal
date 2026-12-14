from __future__ import annotations

import json
import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import HTTPException
from redis.asyncio import Redis
from redis.exceptions import RedisError
from sqlmodel import Session

from app.core.task_cancellation import TASK_CANCELLED_MESSAGE
from app.enums import QueueStatus
from app.models import Project, Queue, User
from app.schemas.data_import import (
    DataImportCreateRequest,
    DataImportCreateResponse,
    DataImportStatusResponse,
)
from app.services import permission_service
from app.services.storage_service import (
    ensure_available_storage,
    estimate_offline_import_required_bytes,
)

logger = logging.getLogger(__name__)

OFFLINE_IMPORT_CONTEXT_PREFIX = "offline-import"
OFFLINE_IMPORT_CONTEXT_TTL_SECONDS = 7 * 24 * 3600
TERMINAL_IMPORT_STATUSES = frozenset({"completed", "failed", "cancelled"})
QUEUE_RECONCILE_COMPLETED_GRACE_SECONDS = 5


def _now_string() -> str:
    return datetime.now(UTC).replace(tzinfo=None).strftime("%Y-%m-%d %H:%M:%S")


def _normalize_utc_naive(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is not None:
        return dt.astimezone(UTC).replace(tzinfo=None)
    return dt


def _context_key(batch_id: str) -> str:
    return f"{OFFLINE_IMPORT_CONTEXT_PREFIX}:{batch_id}"


class DataImportService:
    """Business logic for offline import upload sessions stored in Redis."""

    async def create_upload_session(
        self,
        session: Session,
        redis: Redis,
        current_user: User,
        payload: DataImportCreateRequest,
    ) -> DataImportCreateResponse:
        project = session.get(Project, payload.project_id)
        if project is None:
            raise HTTPException(status_code=404, detail="Project not found")

        if not permission_service.has_resource_permission(
            session,
            current_user,
            "project",
            "write",
            project_id=payload.project_id,
        ):
            raise HTTPException(
                status_code=403,
                detail="No project:write permission on target project",
            )

        required_bytes = (
            estimate_offline_import_required_bytes(payload.file_size_b)
            if payload.file_size_b is not None
            else 0
        )
        ensure_available_storage(required_bytes, operation="collection bundle import")

        batch_id = str(uuid.uuid4())
        now = _now_string()
        context = {
            "batch_id": batch_id,
            "project_id": payload.project_id,
            "uploader_id": current_user.user_id,
            "file_upload_id": None,
            "queue_id": None,
            "status": "uploading",
            "error": None,
            "summary_json": None,
            "cleanup_after": None,
            "creation_date": now,
            "update_date": now,
        }
        await redis.set(
            _context_key(batch_id),
            json.dumps(context, separators=(",", ":")),
            ex=OFFLINE_IMPORT_CONTEXT_TTL_SECONDS,
        )

        return DataImportCreateResponse(
            batch_id=batch_id,
            project_id=payload.project_id,
            status=context["status"],
        )

    async def get_status(
        self,
        session: Session,
        redis: Redis,
        current_user: User,
        batch_id: str,
    ) -> DataImportStatusResponse:
        context = await self.get_context(redis, batch_id)
        if context is None:
            raise HTTPException(status_code=404, detail="Data import not found")

        can_manage_project = permission_service.has_resource_permission(
            session,
            current_user,
            "project",
            "write",
            project_id=context["project_id"],
        )
        if not permission_service.is_admin(current_user) and current_user.user_id != context["uploader_id"] and not can_manage_project:
            raise HTTPException(status_code=403, detail="Access denied")

        context = await self._reconcile_with_queue(session, redis, batch_id, context)
        return DataImportStatusResponse(**context)

    async def _reconcile_with_queue(
        self,
        session: Session,
        redis: Redis,
        batch_id: str,
        context: dict[str, Any],
    ) -> dict[str, Any]:
        """Reconcile non-terminal Redis import state with the persisted Queue row."""
        if context.get("status") in TERMINAL_IMPORT_STATUSES:
            return context
        queue_id = context.get("queue_id")
        if queue_id is None:
            return context

        queue = session.get(Queue, queue_id)
        if queue is None or queue.type != "offline_import":
            return context

        updates: dict[str, Any] = {}
        stop_time = _normalize_utc_naive(queue.stop_time)
        if queue.status == QueueStatus.COMPLETED:
            now = datetime.now(UTC).replace(tzinfo=None)
            # Allow a brief window for the worker to persist summary_json to Redis after DB commit.
            if (
                context.get("summary_json") is None
                and stop_time is not None
                and (now - stop_time) < timedelta(seconds=QUEUE_RECONCILE_COMPLETED_GRACE_SECONDS)
            ):
                return context
            updates = {"status": "completed", "error": None, "cleanup_after": None}
            if stop_time is not None:
                updates["update_date"] = stop_time.strftime("%Y-%m-%d %H:%M:%S")
        elif queue.status == QueueStatus.ERROR:
            if queue.error == TASK_CANCELLED_MESSAGE:
                updates = {"status": "cancelled", "error": None}
            else:
                updates = {
                    "status": "failed",
                    "error": queue.error or "Offline bundle import failed",
                }
            if stop_time is not None:
                updates["update_date"] = stop_time.strftime("%Y-%m-%d %H:%M:%S")
        elif queue.status == QueueStatus.RUNNING and context.get("status") in {"uploading", "queued"}:
            updates = {"status": "running"}

        if not updates:
            return context

        merged = {**context, "update_date": _now_string(), **updates}
        try:
            updated = await self.update_context(redis, batch_id, **updates)
            return updated if updated is not None else merged
        except RedisError:
            logger.warning(
                "Failed to persist reconciled import state to Redis: batch_id=%s queue_id=%s",
                batch_id,
                queue_id,
                exc_info=True,
            )
            return merged

    async def get_context(self, redis: Redis, batch_id: str) -> dict[str, Any] | None:
        raw = await redis.get(_context_key(batch_id))
        if raw is None:
            return None
        if isinstance(raw, bytes):
            raw = raw.decode("utf-8")
        return json.loads(raw)

    async def update_context(
        self,
        redis: Redis,
        batch_id: str,
        **updates: Any,
    ) -> dict[str, Any] | None:
        context = await self.get_context(redis, batch_id)
        if context is None:
            return None
        context.update(updates)
        if "update_date" not in updates:
            context["update_date"] = _now_string()
        await redis.set(
            _context_key(batch_id),
            json.dumps(context, separators=(",", ":")),
            ex=OFFLINE_IMPORT_CONTEXT_TTL_SECONDS,
        )
        return context

    async def list_context_keys(self, redis: Redis) -> list[str]:
        keys = await redis.keys(f"{OFFLINE_IMPORT_CONTEXT_PREFIX}:*")
        normalized: list[str] = []
        for key in keys:
            normalized.append(key.decode("utf-8") if isinstance(key, bytes) else str(key))
        return normalized


data_import_service = DataImportService()
