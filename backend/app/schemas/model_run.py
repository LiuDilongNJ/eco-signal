"""Schemas for AI and acoustic model run logs."""

from datetime import datetime
from typing import Any

from pydantic import field_serializer
from sqlmodel import Field, SQLModel

from app.schemas.capability import ModelRunCapabilities


def _format_datetime(dt: datetime | None) -> str | None:
    if dt is None:
        return None
    return dt.strftime("%Y-%m-%d %H:%M:%S")


class ModelRunRead(SQLModel):
    """Read schema for a model execution log entry."""

    model_run_id: int
    model_id: int | None = None
    model_name: str
    model_version: str | None = None
    user_id: int
    username: str = "Unknown"
    project_id: int | None = None
    queue_id: int | None = None
    parameters: dict[str, Any] = Field(default_factory=dict)
    status: str
    media_count: int = 0
    annotation_count: int = 0
    started_at: datetime | None = None
    ended_at: datetime | None = None
    created_at: datetime
    error: str | None = None
    capabilities: ModelRunCapabilities = Field(default_factory=ModelRunCapabilities)

    @field_serializer("started_at", "ended_at", "created_at")
    def serialize_dt(self, dt: datetime | None, _info: Any) -> str | None:
        return _format_datetime(dt)


class ModelRunIdsRequest(SQLModel):
    """Request body carrying target model run IDs."""

    model_run_ids: list[int] = Field(..., min_length=1)


class ModelRunDeletionResult(SQLModel):
    """Result summary for deleting model run log entries."""

    deleted_ids: list[int] = Field(default_factory=list)
    blocked_ids: list[int] = Field(default_factory=list)
    blocked_reasons: dict[str, str] = Field(default_factory=dict)
    unavailable_ids: list[int] = Field(default_factory=list)
