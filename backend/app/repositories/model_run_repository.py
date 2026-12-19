"""Repository for model run execution logs."""

from datetime import datetime
from typing import Any, cast

import sqlalchemy as sa
from sqlmodel import Session, delete, func, select

from app.models.annotation import Annotation
from app.models.model_run import ModelRun
from app.models.user import User
from app.repositories.base import BaseRepository
from app.repositories.query_helpers import (
    FilterOp,
    FilterSpec,
    apply_filters,
    apply_ordering,
    apply_pagination,
)

_FILTER_SPECS: list[FilterSpec] = [
    ("model_run_id", ModelRun.model_run_id, FilterOp.EQ),
    ("model_id", ModelRun.model_id, FilterOp.EQ),
    ("project_id", ModelRun.project_id, FilterOp.EQ),
    ("queue_id", ModelRun.queue_id, FilterOp.EQ),
    ("user_id", ModelRun.user_id, FilterOp.EQ),
    ("model_name", ModelRun.model_name, FilterOp.LIKE),
    ("model_version", ModelRun.model_version, FilterOp.LIKE),
    ("status", ModelRun.status, FilterOp.LIKE),
    ("error", ModelRun.error, FilterOp.LIKE),
    ("media_count", ModelRun.media_count, FilterOp.RANGE),
    ("started_at", ModelRun.started_at, FilterOp.DATE_RANGE),
    ("ended_at", ModelRun.ended_at, FilterOp.DATE_RANGE),
    ("created_at", ModelRun.created_at, FilterOp.DATE_RANGE),
]

# Typed SQLAlchemy column handles for SQLModel optional/mapped attributes under strict mypy.
_RUN_ID_COL = cast(sa.ColumnElement[Any], ModelRun.model_run_id)
_RUN_USER_ID_COL = cast(sa.ColumnElement[Any], ModelRun.user_id)
_USER_ID_COL = cast(sa.ColumnElement[Any], User.user_id)
_USERNAME_COL = cast(sa.ColumnElement[Any], User.username)
_ANN_ID_COL = cast(sa.ColumnElement[Any], Annotation.annotation_id)
_ANN_MODEL_RUN_ID_COL = cast(sa.ColumnElement[Any], Annotation.model_run_id)


class ModelRunRepository(BaseRepository[ModelRun, Any, Any]):
    """Data access helpers for model run logs and linked annotation provenance."""

    def __init__(self) -> None:
        super().__init__(ModelRun)

    def create_run(
        self,
        session: Session,
        *,
        model_id: int | None,
        model_name: str,
        model_version: str | None,
        user_id: int,
        project_id: int | None,
        queue_id: int | None,
        parameters: dict[str, Any],
        media_count: int,
        status: str = "pending",
        commit: bool = True,
    ) -> ModelRun:
        run = ModelRun(
            model_id=model_id,
            model_name=model_name,
            model_version=model_version,
            user_id=user_id,
            project_id=project_id,
            queue_id=queue_id,
            parameters=parameters,
            media_count=media_count,
            status=status,
        )
        session.add(run)
        if commit:
            session.commit()
        else:
            session.flush()
        session.refresh(run)
        return run

    def mark_running(
        self,
        session: Session,
        model_run_id: int,
        *,
        started_at: datetime,
        commit: bool = True,
    ) -> None:
        run = session.get(ModelRun, model_run_id)
        if not isinstance(run, ModelRun):
            return
        run.status = "running"
        if run.started_at is None:
            run.started_at = started_at
        session.add(run)
        if commit:
            session.commit()

    def mark_pending(self, session: Session, model_run_id: int, *, commit: bool = True) -> None:
        run = session.get(ModelRun, model_run_id)
        if not isinstance(run, ModelRun):
            return
        run.status = "pending"
        session.add(run)
        if commit:
            session.commit()

    def mark_finished(
        self,
        session: Session,
        model_run_id: int,
        *,
        status: str,
        ended_at: datetime,
        error: str | None = None,
        allowed_statuses: set[str] | None = None,
        commit: bool = True,
    ) -> None:
        run = session.get(ModelRun, model_run_id)
        if not isinstance(run, ModelRun):
            return
        if allowed_statuses is not None and run.status not in allowed_statuses:
            return
        run.status = status
        run.ended_at = ended_at
        if error is not None:
            run.error = error
        session.add(run)
        if commit:
            session.commit()

    def _annotation_counts_subquery(self) -> sa.Subquery:
        return (
            select(
                _ANN_MODEL_RUN_ID_COL.label("model_run_id"),
                func.count(_ANN_ID_COL).label("annotation_count"),
            )
            .where(_ANN_MODEL_RUN_ID_COL.is_not(None))
            .group_by(_ANN_MODEL_RUN_ID_COL)
            .subquery()
        )

    def list_runs(
        self,
        session: Session,
        *,
        is_admin: bool,
        can_view_project_runs: bool,
        current_user_id: int,
        page: int = 1,
        page_size: int | None = 20,
        order_by: str | None = "model_run_id",
        order_dir: str = "asc",
        filters: dict[str, Any] | None = None,
    ) -> tuple[list[tuple[ModelRun, str | None, int]], int]:
        active_filters = dict(filters or {})
        ann_counts = self._annotation_counts_subquery()
        annotation_count_expr = func.coalesce(ann_counts.c.annotation_count, 0)

        stmt = (
            select(
                ModelRun,
                User.username,
                annotation_count_expr.label("annotation_count"),
            )
            .outerjoin(User, _RUN_USER_ID_COL == _USER_ID_COL)
            .outerjoin(ann_counts, _RUN_ID_COL == ann_counts.c.model_run_id)
        )

        if not is_admin and not can_view_project_runs:
            stmt = stmt.where(_RUN_USER_ID_COL == current_user_id)

        stmt = apply_filters(stmt, active_filters, _FILTER_SPECS)

        if active_filters.get("username"):
            stmt = stmt.where(_USERNAME_COL.ilike(f"%{active_filters['username']}%"))
        if active_filters.get("parameters"):
            stmt = stmt.where(sa.cast(ModelRun.parameters, sa.Text).ilike(f"%{active_filters['parameters']}%"))
        if active_filters.get("annotation_count_min") is not None:
            stmt = stmt.where(annotation_count_expr >= int(active_filters["annotation_count_min"]))
        if active_filters.get("annotation_count_max") is not None:
            stmt = stmt.where(annotation_count_expr <= int(active_filters["annotation_count_max"]))

        count_stmt = select(func.count()).select_from(stmt.order_by(None).subquery())
        total = int(session.exec(count_stmt).one())

        sort_fields: dict[str, Any] = {
            "model_run_id": ModelRun.model_run_id,
            "model_id": ModelRun.model_id,
            "model_name": ModelRun.model_name,
            "model_version": ModelRun.model_version,
            "username": func.lower(_USERNAME_COL),
            "project_id": ModelRun.project_id,
            "queue_id": ModelRun.queue_id,
            "status": ModelRun.status,
            "media_count": ModelRun.media_count,
            "annotation_count": annotation_count_expr,
            "started_at": ModelRun.started_at,
            "ended_at": ModelRun.ended_at,
            "created_at": ModelRun.created_at,
            "error": ModelRun.error,
        }
        stmt = apply_ordering(
            stmt,
            order_by or "model_run_id",
            order_dir,
            sort_fields,
            ModelRun.model_run_id,
            ModelRun.model_run_id,
        )
        stmt = apply_pagination(stmt, page, page_size)
        rows = [(row[0], row[1], int(row[2] or 0)) for row in session.exec(stmt).all()]
        return rows, total

    def get_run_with_count(
        self,
        session: Session,
        model_run_id: int,
    ) -> tuple[ModelRun, str | None, int] | None:
        ann_counts = self._annotation_counts_subquery()
        stmt = (
            select(
                ModelRun,
                User.username,
                func.coalesce(ann_counts.c.annotation_count, 0).label("annotation_count"),
            )
            .outerjoin(User, _RUN_USER_ID_COL == _USER_ID_COL)
            .outerjoin(ann_counts, _RUN_ID_COL == ann_counts.c.model_run_id)
            .where(_RUN_ID_COL == model_run_id)
        )
        row = session.exec(stmt).first()
        if row is None:
            return None
        return row[0], row[1], int(row[2] or 0)

    def count_linked_annotations(self, session: Session, model_run_ids: list[int]) -> dict[int, int]:
        if not model_run_ids:
            return {}
        rows = session.exec(
            select(_ANN_MODEL_RUN_ID_COL, func.count(_ANN_ID_COL))
            .where(_ANN_MODEL_RUN_ID_COL.in_(model_run_ids))
            .group_by(_ANN_MODEL_RUN_ID_COL)
        ).all()
        return {int(run_id): int(count) for run_id, count in rows if run_id is not None}

    def get_linked_annotation_ids(self, session: Session, model_run_ids: list[int]) -> list[int]:
        if not model_run_ids:
            return []
        return [
            int(aid)
            for aid in session.exec(
                select(_ANN_ID_COL).where(_ANN_MODEL_RUN_ID_COL.in_(model_run_ids))
            ).all()
            if aid is not None
        ]

    def get_linked_media_and_creators(
        self,
        session: Session,
        model_run_ids: list[int],
    ) -> list[tuple[int, int]]:
        if not model_run_ids:
            return []
        rows = session.exec(
            select(Annotation.media_id, Annotation.creator_id)
            .where(_ANN_MODEL_RUN_ID_COL.in_(model_run_ids))
            .distinct()
        ).all()
        return [(int(media_id), int(creator_id)) for media_id, creator_id in rows]

    def delete_linked_annotations(
        self,
        session: Session,
        model_run_id: int,
        *,
        commit: bool = False,
    ) -> int:
        result = cast(
            sa.CursorResult[Any],
            session.execute(delete(Annotation).where(_ANN_MODEL_RUN_ID_COL == model_run_id)),
        )
        if commit:
            session.commit()
        return int(result.rowcount or 0)

    def delete_by_ids(
        self,
        session: Session,
        model_run_ids: list[int],
        *,
        commit: bool = False,
    ) -> int:
        if not model_run_ids:
            return 0
        result = cast(
            sa.CursorResult[Any],
            session.execute(delete(ModelRun).where(_RUN_ID_COL.in_(model_run_ids))),
        )
        if commit:
            session.commit()
        return int(result.rowcount or 0)


model_run_repository = ModelRunRepository()
