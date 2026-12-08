"""Database model for tracking AI and acoustic model execution runs."""

from datetime import UTC, datetime
from typing import Any

import sqlalchemy as sa
from sqlalchemy import Column, DateTime, Text, text
from sqlalchemy.dialects.postgresql import JSONB
from sqlmodel import Field, SQLModel


class ModelRun(SQLModel, table=True):
    """Read-only execution log entry for a model or detection run."""

    __tablename__ = "model_run"

    model_run_id: int | None = Field(default=None, primary_key=True)
    model_id: int | None = Field(
        default=None,
        foreign_key="model.model_id",
        ondelete="RESTRICT",
        index=True,
    )
    model_name: str = Field(max_length=128, index=True)
    model_version: str | None = Field(default=None, max_length=64)
    user_id: int = Field(
        foreign_key="user.user_id",
        ondelete="CASCADE",
        index=True,
    )
    project_id: int | None = Field(
        default=None,
        foreign_key="project.project_id",
        ondelete="SET NULL",
        index=True,
    )
    queue_id: int | None = Field(
        default=None,
        foreign_key="queue.queue_id",
        ondelete="SET NULL",
        index=True,
    )
    parameters: dict[str, Any] = Field(
        default_factory=dict,
        sa_column=Column(
            sa.JSON().with_variant(JSONB(), "postgresql"),
            nullable=False,
            server_default=text("'{}'::jsonb"),
        ),
    )
    status: str = Field(default="pending", max_length=32, index=True)
    media_count: int = Field(default=0)
    started_at: datetime | None = Field(
        default=None,
        sa_column=Column(DateTime(timezone=True), nullable=True),
    )
    ended_at: datetime | None = Field(
        default=None,
        sa_column=Column(DateTime(timezone=True), nullable=True),
    )
    created_at: datetime = Field(
        default_factory=lambda: datetime.now(UTC),
        sa_column=Column(
            DateTime(timezone=True),
            nullable=False,
            server_default=sa.func.now(),
            index=True,
        ),
    )
    error: str | None = Field(
        default=None,
        sa_column=Column(Text, nullable=True),
    )
