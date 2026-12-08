"""Service layer for read-only model run logs and linked annotation management."""

import json
from typing import Any

from fastapi import HTTPException
from sqlmodel import Session

from app.csv_export import CsvColumn, export_columns_csv
from app.models.model_run import ModelRun
from app.models.user import User
from app.repositories import (
    model_run_repository,
    permission_repository,
    review_repository,
    task_repository,
)
from app.schemas.annotation import AnnotationDeletionPreview
from app.schemas.model_run import ModelRunDeletionResult, ModelRunRead
from app.services import annotation_service, authorization_service, permission_service
from app.services.authorization_policy import AuthorizationAction

_MODEL_RUN_EXPORT_COLUMNS = [
    CsvColumn("model_run_id"),
    CsvColumn("model_id"),
    CsvColumn("model_name"),
    CsvColumn("model_version"),
    CsvColumn("username"),
    CsvColumn("project_id"),
    CsvColumn("queue_id"),
    CsvColumn("status"),
    CsvColumn("media_count"),
    CsvColumn("annotation_count"),
    CsvColumn("parameters"),
    CsvColumn("started_at"),
    CsvColumn("ended_at"),
    CsvColumn("created_at"),
    CsvColumn("error"),
]


def _can_view_project_runs(
    session: Session,
    current_user: User,
    project_id: int | None,
) -> bool:
    if authorization_service.is_admin(current_user):
        return True
    if project_id is None:
        return False
    return permission_service.has_resource_permission(
        session,
        current_user,
        "project",
        "write",
        project_id=project_id,
    )


def _can_delete_project_annotations_broadly(
    session: Session,
    current_user: User,
    project_id: int | None,
    owner_user_id: int,
) -> bool:
    if authorization_service.is_admin(current_user):
        return True
    if project_id is None or current_user.user_id is None:
        return False
    if permission_service.has_resource_permission(
        session, current_user, "project", "write", project_id=project_id
    ):
        return True
    if permission_repository.get_accessible_project_collection_ids(
        session, current_user.user_id, project_id, "annotation", "write"
    ):
        return True
    if owner_user_id == current_user.user_id and permission_repository.get_accessible_project_collection_ids(
        session, current_user.user_id, project_id, "annotation", "write_own"
    ):
        return True
    return False


def _to_model_run_read(
    run: ModelRun,
    username: str | None,
    annotation_count: int,
    *,
    authz: authorization_service.AuthorizationEvaluator,
    can_delete_annotations: bool,
) -> ModelRunRead:
    return ModelRunRead(
        model_run_id=int(run.model_run_id or 0),
        model_id=run.model_id,
        model_name=run.model_name,
        model_version=run.model_version,
        user_id=run.user_id,
        username=username or "Unknown",
        project_id=run.project_id,
        queue_id=run.queue_id,
        parameters=dict(run.parameters or {}),
        status=run.status,
        media_count=run.media_count,
        annotation_count=annotation_count,
        started_at=run.started_at,
        ended_at=run.ended_at,
        created_at=run.created_at,
        error=run.error,
        capabilities=authz.model_run_capabilities(
            user_id=run.user_id,
            annotation_count=annotation_count,
            can_delete_annotations=can_delete_annotations,
        ),
    )


def list_model_runs(
    session: Session,
    current_user: User,
    *,
    page: int = 1,
    page_size: int = 20,
    order_by: str | None = "model_run_id",
    order_dir: str = "asc",
    **filters: Any,
) -> tuple[list[ModelRunRead], int]:
    """List model runs visible to the current user."""
    is_admin = authorization_service.is_admin(current_user)
    project_id = filters.get("project_id")
    can_view_project_runs = _can_view_project_runs(session, current_user, project_id)

    rows, total = model_run_repository.list_runs(
        session,
        is_admin=is_admin,
        can_view_project_runs=can_view_project_runs,
        current_user_id=int(current_user.user_id or 0),
        page=page,
        page_size=page_size,
        order_by=order_by,
        order_dir=order_dir,
        filters=filters,
    )

    authz = authorization_service.evaluator(session, current_user, project_id)
    items: list[ModelRunRead] = []
    for run, username, annotation_count in rows:
        scope_project_id = run.project_id if run.project_id is not None else project_id
        can_delete_annotations = _can_delete_project_annotations_broadly(
            session, current_user, scope_project_id, run.user_id
        )
        items.append(
            _to_model_run_read(
                run,
                username,
                annotation_count,
                authz=authz,
                can_delete_annotations=can_delete_annotations,
            )
        )
    return items, total


def get_model_run(
    session: Session,
    current_user: User | None,
    model_run_id: int,
    *,
    project_id: int | None = None,
) -> ModelRunRead:
    """Get a single model run log entry if the caller can view the run or its linked annotations."""
    found = model_run_repository.get_run_with_count(session, model_run_id)
    if found is None:
        raise HTTPException(status_code=404, detail="Model run not found")
    run, username, annotation_count = found

    run_project_id = run.project_id if run.project_id is not None else project_id
    annotation_scope_project_id = project_id if project_id is not None else run.project_id
    is_admin = current_user is not None and authorization_service.is_admin(current_user)
    is_owner = current_user is not None and current_user.user_id == run.user_id
    can_manage_project = (
        current_user is not None
        and _can_view_project_runs(session, current_user, run_project_id)
    )

    if not (is_admin or is_owner or can_manage_project):
        # Allow reviewers/readers (including public_tags viewers) who can view at least one annotation from this run.
        can_view_linked_annotation = False
        if annotation_scope_project_id is not None and annotation_count > 0:
            visible = annotation_service.list_annotations(
                session,
                current_user,
                page=1,
                page_size=1,
                project_id=annotation_scope_project_id,
                model_run_id=model_run_id,
            )
            can_view_linked_annotation = len(visible.data) > 0
        if not can_view_linked_annotation:
            raise HTTPException(status_code=403, detail="Not authorized to view this model run")

    authz = authorization_service.evaluator(session, current_user, run_project_id)
    can_delete_annotations = (
        current_user is not None
        and _can_delete_project_annotations_broadly(
            session, current_user, run_project_id, run.user_id
        )
    )
    return _to_model_run_read(
        run,
        username,
        annotation_count,
        authz=authz,
        can_delete_annotations=can_delete_annotations,
    )


def export_model_runs_csv(
    session: Session,
    current_user: User,
    *,
    project_id: int | None = None,
    order_by: str = "model_run_id",
    order_dir: str = "asc",
) -> str:
    """Export model run logs to CSV within the caller's authorized scope."""
    filters: dict[str, Any] = {}
    if project_id is not None:
        filters["project_id"] = project_id
    items, _ = list_model_runs(
        session,
        current_user,
        page=1,
        page_size=1_000_000,
        order_by=order_by,
        order_dir=order_dir,
        **filters,
    )
    rows: list[dict[str, Any]] = []
    for item in items:
        dumped = item.model_dump(mode="json")
        dumped["parameters"] = json.dumps(dumped.get("parameters") or {}, ensure_ascii=False, sort_keys=True)
        rows.append(dumped)
    return export_columns_csv(_MODEL_RUN_EXPORT_COLUMNS, rows)


def delete_model_runs(
    session: Session,
    current_user: User,
    model_run_ids: list[int],
    *,
    project_id: int | None = None,
) -> ModelRunDeletionResult:
    """Delete model run entries only when no linked annotations remain."""
    unique_ids = list(dict.fromkeys(model_run_ids))
    linked_counts = model_run_repository.count_linked_annotations(session, unique_ids)

    deleted_ids: list[int] = []
    blocked_ids: list[int] = []
    blocked_reasons: dict[str, str] = {}
    unavailable_ids: list[int] = []
    deletable_ids: list[int] = []

    for run_id in unique_ids:
        run = model_run_repository.get(session, run_id)
        if run is None:
            unavailable_ids.append(run_id)
            continue

        scope_project_id = run.project_id if run.project_id is not None else project_id
        authz = authorization_service.evaluator(session, current_user, scope_project_id)
        if not authz.allows(
            AuthorizationAction.MODEL_RUN_DELETE,
            authorization_service.AuthorizationSubject(owner_id=run.user_id),
        ):
            unavailable_ids.append(run_id)
            continue

        linked_count = linked_counts.get(run_id, 0)
        if linked_count > 0:
            blocked_ids.append(run_id)
            blocked_reasons[str(run_id)] = (
                f"Cannot delete model run #{run_id} while {linked_count} linked annotation(s) "
                "still exist. Delete its annotations first."
            )
            continue

        deletable_ids.append(run_id)

    if deletable_ids:
        model_run_repository.delete_by_ids(session, deletable_ids, commit=False)
        deleted_ids.extend(deletable_ids)
        session.commit()

    return ModelRunDeletionResult(
        deleted_ids=deleted_ids,
        blocked_ids=blocked_ids,
        blocked_reasons=blocked_reasons,
        unavailable_ids=unavailable_ids,
    )


def _require_run_annotation_deletion_access(
    session: Session,
    current_user: User,
    model_run_ids: list[int],
    project_id: int,
) -> list[int]:
    unique_ids = list(dict.fromkeys(model_run_ids))
    for run_id in unique_ids:
        if model_run_repository.get(session, run_id) is None:
            raise HTTPException(status_code=404, detail=f"Model run {run_id} not found")

    media_creators = model_run_repository.get_linked_media_and_creators(session, unique_ids)
    if not media_creators:
        return []

    media_ids = {media_id for media_id, _creator_id in media_creators}
    media_collections = authorization_service.media_collection_map(session, media_ids, project_id)
    authz = authorization_service.evaluator(session, current_user, project_id)
    for media_id, creator_id in media_creators:
        collection_ids = media_collections.get(media_id, set())
        if not collection_ids:
            raise HTTPException(
                status_code=400,
                detail="Linked annotation media does not belong to the given project",
            )
        authz.require(
            AuthorizationAction.ANNOTATION_DELETE,
            authorization_service.AuthorizationSubject(
                frozenset(collection_ids),
                owner_id=creator_id,
            ),
            detail="Not authorized to delete annotations from this model run",
        )

    return model_run_repository.get_linked_annotation_ids(session, unique_ids)


def preview_model_run_annotation_deletion(
    session: Session,
    current_user: User,
    model_run_ids: list[int],
    *,
    project_id: int,
) -> AnnotationDeletionPreview:
    """Count linked annotations, reviews, and tasks that would be removed."""
    annotation_ids = _require_run_annotation_deletion_access(
        session, current_user, model_run_ids, project_id
    )
    if not annotation_ids:
        return AnnotationDeletionPreview(annotation_count=0, review_count=0, task_count=0)
    return AnnotationDeletionPreview(
        annotation_count=len(annotation_ids),
        review_count=review_repository.count_by_annotation_ids(session, annotation_ids),
        task_count=task_repository.count_by_annotation_ids(session, annotation_ids),
    )


def delete_model_run_annotations(
    session: Session,
    current_user: User,
    model_run_id: int,
    *,
    project_id: int,
) -> int:
    """Delete all annotations produced by a single model run."""
    annotation_ids = _require_run_annotation_deletion_access(
        session, current_user, [model_run_id], project_id
    )
    if not annotation_ids:
        return 0
    deleted_count = model_run_repository.delete_linked_annotations(
        session, model_run_id, commit=False
    )
    session.commit()
    return deleted_count
