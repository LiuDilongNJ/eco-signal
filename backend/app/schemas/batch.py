"""Shared schemas for batch write operations."""

from sqlmodel import SQLModel


class BatchUpdateResponse(SQLModel):
    """Standard response payload reporting updated record count."""

    updated_count: int
