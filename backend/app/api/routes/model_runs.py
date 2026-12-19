"""模型运行日志 API 路由。 / Model run logs API routes."""

from datetime import datetime
from typing import Any

from fastapi import APIRouter, Body, Depends, Query

from app.api.deps import CurrentUser, CurrentUserOptional, SessionDep
from app.api.responses import csv_response
from app.schemas.annotation import AnnotationDeletionPreview
from app.schemas.model_run import (
    ModelRunDeletionResult,
    ModelRunIdsRequest,
    ModelRunRead,
)
from app.schemas.response import ApiResponse, PagedApiResponse, api_page, api_success
from app.services import model_run_service
from app.utils import parse_range

router = APIRouter(prefix="/model-runs", tags=["模型运行日志 / model-runs"])


def _model_run_filters(
    project_id: int | None = Query(default=None, description="项目 ID / Project ID"),
    model_run_id: int | None = Query(default=None, description="运行 ID / Model run ID"),
    model_id: int | None = Query(default=None, description="模型 ID / Model ID"),
    model_name: str | None = Query(default=None, description="模型名称模糊筛选 / Fuzzy filter by model name"),
    model_version: str | None = Query(default=None, description="模型版本模糊筛选 / Fuzzy filter by model version"),
    user_id: int | None = Query(default=None, description="用户 ID / User ID"),
    username: str | None = Query(default=None, description="用户名模糊筛选 / Fuzzy filter by username"),
    queue_id: int | None = Query(default=None, description="队列 ID / Queue ID"),
    status: str | None = Query(default=None, description="运行状态筛选 / Filter by status"),
    parameters: str | None = Query(default=None, description="参数文本模糊筛选 / Fuzzy filter by parameters"),
    media_count: str | None = Query(default=None, description="录音数区间 min,max / Media count range"),
    annotation_count: str | None = Query(default=None, description="关联标注数区间 min,max / Linked annotation count range"),
    started_at_from: datetime | None = Query(default=None, description="开始时间起 / Started at from"),
    started_at_to: datetime | None = Query(default=None, description="开始时间止 / Started at to"),
    ended_at_from: datetime | None = Query(default=None, description="结束时间起 / Ended at from"),
    ended_at_to: datetime | None = Query(default=None, description="结束时间止 / Ended at to"),
    created_at_from: datetime | None = Query(default=None, description="创建时间起 / Created at from"),
    created_at_to: datetime | None = Query(default=None, description="创建时间止 / Created at to"),
    error: str | None = Query(default=None, description="错误信息模糊筛选 / Fuzzy filter by error"),
) -> dict[str, Any]:
    media_count_min, media_count_max = parse_range(media_count)
    annotation_count_min, annotation_count_max = parse_range(annotation_count)
    return {
        k: v
        for k, v in {
            "project_id": project_id,
            "model_run_id": model_run_id,
            "model_id": model_id,
            "model_name": model_name,
            "model_version": model_version,
            "user_id": user_id,
            "username": username,
            "queue_id": queue_id,
            "status": status,
            "parameters": parameters,
            "media_count_min": media_count_min,
            "media_count_max": media_count_max,
            "annotation_count_min": annotation_count_min,
            "annotation_count_max": annotation_count_max,
            "started_at_from": started_at_from,
            "started_at_to": started_at_to,
            "ended_at_from": ended_at_from,
            "ended_at_to": ended_at_to,
            "created_at_from": created_at_from,
            "created_at_to": created_at_to,
            "error": error,
        }.items()
        if v is not None
    }


@router.get(
    "",
    response_model=PagedApiResponse[list[ModelRunRead]],
    summary="获取模型运行日志列表 / List model runs",
)
def list_model_runs(
    session: SessionDep,
    current_user: CurrentUser,
    page: int = Query(default=1, ge=1, description="页码 / Page number"),
    page_size: int = Query(default=20, ge=1, le=100, description="每页条数 / Page size"),
    filters: dict[str, Any] = Depends(_model_run_filters),
    order_by: str | None = Query(default="model_run_id", description="排序字段 / Order by field"),
    order_dir: str = Query(default="asc", pattern="^(asc|desc)$", description="排序方向 asc/desc / Sort direction"),
) -> Any:
    """
    获取分页的模型运行日志列表。 / Get paginated model run logs.
    """
    items, total = model_run_service.list_model_runs(
        session,
        current_user,
        page=page,
        page_size=page_size,
        order_by=order_by,
        order_dir=order_dir,
        **filters,
    )
    return api_page(data=items, total=total, page=page, page_size=page_size)


@router.get("/exports", summary="导出模型运行日志 CSV / Export model runs to CSV")
def export_model_runs(
    session: SessionDep,
    current_user: CurrentUser,
    filters: dict[str, Any] = Depends(_model_run_filters),
    order_by: str = Query(default="model_run_id", description="排序字段 / Order by field"),
    order_dir: str = Query(default="asc", pattern="^(asc|desc)$", description="排序方向 asc/desc / Sort direction"),
) -> Any:
    """导出权限范围内的模型运行日志 CSV。 / Export authorized model run logs as CSV."""
    csv_content = model_run_service.export_model_runs_csv(
        session,
        current_user,
        order_by=order_by,
        order_dir=order_dir,
        **filters,
    )
    return csv_response(csv_content, "model-runs.csv")


@router.get(
    "/{model_run_id}",
    response_model=ApiResponse[ModelRunRead],
    summary="获取单条模型运行日志详情 / Get model run detail",
)
def get_model_run(
    model_run_id: int,
    session: SessionDep,
    current_user: CurrentUserOptional,
    project_id: int | None = Query(default=None, description="项目 ID / Project ID"),
) -> Any:
    """获取单条模型运行日志详情及参数。 / Get details and parameters for a single model run."""
    item = model_run_service.get_model_run(
        session,
        current_user,
        model_run_id,
        project_id=project_id,
    )
    return api_success(data=item)


@router.post(
    "/annotation-deletion-previews",
    response_model=ApiResponse[AnnotationDeletionPreview],
    summary="预览删除运行关联标注的影响 / Preview model run annotation deletion",
)
def preview_model_run_annotation_deletion(
    session: SessionDep,
    current_user: CurrentUser,
    body: ModelRunIdsRequest,
    project_id: int = Query(..., gt=0, description="项目 ID / Project ID"),
) -> Any:
    """统计删除选中模型运行产出的标注时受影响的标注、审核与任务数。 / Count annotations, reviews, and tasks linked to the selected model runs."""
    preview = model_run_service.preview_model_run_annotation_deletion(
        session,
        current_user,
        body.model_run_ids,
        project_id=project_id,
    )
    return api_success(data=preview)


@router.delete(
    "",
    response_model=ApiResponse[ModelRunDeletionResult],
    summary="批量删除模型运行日志 / Batch delete model runs",
)
def delete_model_runs(
    session: SessionDep,
    current_user: CurrentUser,
    body: ModelRunIdsRequest = Body(..., description="要删除的运行 ID 列表 / List of model run IDs"),
    project_id: int | None = Query(default=None, description="项目 ID / Project ID"),
) -> Any:
    """
    批量删除模型运行日志；若仍存在关联标注则拒绝删除并说明原因。 /
    Batch delete model run logs; entries with remaining linked annotations are blocked to prevent orphaned detections.
    """
    result = model_run_service.delete_model_runs(
        session,
        current_user,
        body.model_run_ids,
        project_id=project_id,
    )
    parts: list[str] = []
    if result.deleted_ids:
        parts.append(f"{len(result.deleted_ids)} model run(s) deleted")
    if result.blocked_ids:
        parts.append(f"{len(result.blocked_ids)} blocked by linked annotations")
    if result.unavailable_ids:
        parts.append(f"{len(result.unavailable_ids)} unavailable")
    message = "; ".join(parts) or "No model runs deleted"
    return api_success(data=result, message=message)


@router.delete(
    "/{model_run_id}/annotations",
    response_model=ApiResponse[dict[str, int]],
    summary="删除模型运行产生的全部标注 / Delete all annotations from a model run",
)
def delete_model_run_annotations(
    model_run_id: int,
    session: SessionDep,
    current_user: CurrentUser,
    project_id: int = Query(..., gt=0, description="项目 ID / Project ID"),
) -> Any:
    """
    一次性删除指定模型运行创建的全部标注。 / Delete all annotations created by a given model run.
    """
    deleted_count = model_run_service.delete_model_run_annotations(
        session,
        current_user,
        model_run_id,
        project_id=project_id,
    )
    return api_success(
        data={"deleted_count": deleted_count},
        message=f"Successfully deleted {deleted_count} annotations",
    )
