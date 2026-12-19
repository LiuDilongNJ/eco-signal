from datetime import datetime
from typing import Any

from fastapi import APIRouter, File, Form, Path, Query, UploadFile

from app.api.deps import CurrentUser, SessionDep
from app.api.responses import csv_response
from app.csv_import import attach_import_metadata, parse_import_upload
from app.enums import MediaType
from app.schemas.batch import BatchUpdateResponse
from app.schemas.response import ApiResponse, PagedApiResponse, api_page, api_success
from app.schemas.review import (
    ReviewBatchUpdateRequest,
    ReviewCreate,
    ReviewKey,
    ReviewRead,
    ReviewUpdate,
)
from app.schemas.user import UserOption
from app.services import authorization_service, review_service, tabular_import_service
from app.services.authorization_policy import AuthorizationAction
from app.services.batch_helpers import (
    ensure_batch_updates,
    parse_positive_int_csv,
    reject_null_fields,
)

router = APIRouter(prefix="/reviews", tags=["评审 / reviews"])
router_views = APIRouter(tags=["评审 / reviews"])


@router.post("/imports", summary="导入评审 / Import Reviews")
async def import_reviews(
    session: SessionDep,
    current_user: CurrentUser,
    project_id: int = Form(...),
    collection_id: int = Form(...),
    file: UploadFile = File(...),
    dry_run: bool = Form(True),
) -> Any:
    """校验或原子导入评审。 / Validate or atomically import reviews."""
    authorization_service.evaluator(session, current_user, project_id).require(
        AuthorizationAction.ANNOTATION_CREATE_REVIEW,
        authorization_service.AuthorizationSubject(frozenset({collection_id})),
        detail="No review write permission on collection",
    )
    parsed = parse_import_upload(file.filename or "", await file.read())
    report = tabular_import_service.import_reviews(
        session,
        parsed.text,
        current_user,
        project_id,
        collection_id,
        dry_run=dry_run,
    )
    return api_success(message="Import validation completed" if dry_run else "Import completed", data=attach_import_metadata(report, parsed, dry_run=dry_run))


@router.get("", response_model=PagedApiResponse[list[ReviewRead]], summary="获取评审列表 | Get reviews list")
def read_reviews(
    session: SessionDep,
    current_user: CurrentUser,
    project_id: int = Query(..., description="项目 ID | Project ID"),
    collection_id: int | None = Query(None, description="集合 ID 筛选 | Filter by collection ID"),
    page: int = Query(1, ge=1, description="页码 | Page number"),
    page_size: int = Query(20, ge=1, le=100, description="每页数量 | Items per page"),
    annotation_id: int | None = Query(None, description="注释 ID 筛选 | Filter by annotation ID"),
    media_name: str | None = Query(None, description="媒体名称筛选 | Filter by media name"),
    media_type: MediaType | None = Query(None, description="媒体类型精确筛选 | Exact media type filter"),
    reviewer_id: int | None = Query(None, description="评审者 ID 筛选 | Filter by reviewer ID"),
    reviewer_name: str | None = Query(None, description="评审者名称模糊筛选（大小写不敏感） | Fuzzy filter by reviewer name (case-insensitive)"),
    status_id: int | None = Query(None, description="状态 ID 筛选 | Filter by status ID"),
    status_name: str | None = Query(None, description="状态名称模糊筛选（大小写不敏感） | Fuzzy filter by status name (case-insensitive)"),
    taxon_id: int | None = Query(None, description="物种 ID 筛选 | Filter by taxon ID"),
    taxon_name: str | None = Query(None, description="物种名称模糊筛选（大小写不敏感） | Fuzzy filter by taxon name (case-insensitive)"),
    note: str | None = Query(None, description="备注筛选 | Filter by note content"),
    creation_date_from: datetime | None = Query(None, description="创建时间起 | Creation date from"),
    creation_date_to: datetime | None = Query(None, description="创建时间止 | Creation date to"),
    order_by:  str = Query("creation_date", description="排序字段 | Sort by field"),
    order_dir: str = Query("desc", description="排序方向 asc/desc | Sort direction"),
) -> Any:
    """
    获取满足条件的评审列表，按权限过滤数据。
    
    Get a paginated list of reviews matching the criteria, masked by read permissions.
    """
    filters = {
        k: v for k, v in {
            "annotation_id": annotation_id,
            "media_name": media_name,
            "media_type": media_type,
            "reviewer_id": reviewer_id,
            "reviewer_name": reviewer_name,
            "status_id": status_id,
            "status_name": status_name,
            "taxon_id": taxon_id,
            "taxon_name": taxon_name,
            "note": note,
            "creation_date_from": creation_date_from,
            "creation_date_to": creation_date_to,
            "project_id": project_id,
            "collection_id": collection_id,
        }.items() if v is not None
    }

    items, total = review_service.list_reviews(
        session=session,
        user=current_user,
        page=page,
        page_size=page_size,
        order_by=order_by,
        order_dir=order_dir,
        **filters
    )
    
    return api_page(data=items, total=total, page=page, page_size=page_size)


@router.get("/exports", summary="导出评审数据 | Export reviews data")
def export_reviews(
    session: SessionDep,
    current_user: CurrentUser,
    project_id: int = Query(..., description="项目 ID | Project ID"),
    collection_id: int | None = Query(None, description="集合 ID 筛选 | Filter by collection ID"),
    annotation_id: int | None = Query(None, description="注释 ID 筛选 | Filter by annotation ID"),
    media_name: str | None = Query(None, description="媒体名称筛选 | Filter by media name"),
    reviewer_id: int | None = Query(None, description="评审者 ID 筛选 | Filter by reviewer ID"),
    status_id: int | None = Query(None, description="状态 ID 筛选 | Filter by status ID"),
    taxon_id: int | None = Query(None, description="物种 ID 筛选 | Filter by taxon ID"),
    note: str | None = Query(None, description="备注筛选 | Filter by note content"),
    creation_date_from: datetime | None = Query(None, description="创建时间起 | Creation date from"),
    creation_date_to: datetime | None = Query(None, description="创建时间止 | Creation date to"),
    order_by:  str = Query("creation_date", description="排序字段 | Sort by field"),
    order_dir: str = Query("desc", description="排序方向 asc/desc | Sort direction"),
):
    """
    导出满足条件的评审数据为 CSV 格式文件。
    
    Export matching reviews to a CSV file.
    """
    filters = {
        k: v for k, v in {
            "project_id": project_id,
            "collection_id": collection_id,
        }.items() if v is not None
    }

    csv_content = review_service.export_review_csv(
        session=session,
        user=current_user,
        order_by=order_by,
        order_dir=order_dir,
        **filters,
    )
    
    return csv_response(csv_content, "reviews.csv")


@router.post(
    "",
    response_model=ApiResponse[None],
    status_code=201,
    summary="创建评审 | Create review",
)
def create_review(
    session: SessionDep,
    current_user: CurrentUser,
    data: ReviewCreate,
) -> Any:
    """
    为指定标注创建评审记录，评审者为当前登录用户。创建成功后自动标记对应的 annotation 任务为 reviewed。

    Create a review for an annotation. The reviewer is the current user. On api_success the corresponding annotation task is marked as reviewed.
    """
    review_service.create_review(
        session=session,
        user=current_user,
        data=data,
    )
    return api_success()


def _reviewer_scopes(
    session: SessionDep, current_user: CurrentUser, project_id: int, annotation_ids: set[int]
) -> dict[int, set[int]]:
    scopes = review_service.annotation_collections(session, project_id, annotation_ids)
    authz = authorization_service.evaluator(session, current_user, project_id)
    for collections in scopes.values():
        authz.require(
            AuthorizationAction.REVIEW_REASSIGN,
            authorization_service.AuthorizationSubject(frozenset(collections)),
            detail="Changing reviewers requires review:write on every selected annotation",
        )
        if not authz.admin:
            collections.intersection_update(authz.collection_grants("review", "write"))
    return scopes


@router.get(
    "/reviewer-options",
    response_model=ApiResponse[list[UserOption]],
    summary="获取可选评审人 | List eligible reviewers",
)
def reviewer_options(
    session: SessionDep,
    current_user: CurrentUser,
    project_id: int = Query(..., gt=0, description="项目 ID | Project ID"),
    annotation_ids: str = Query(..., description="逗号分隔的标注 ID | Comma-separated annotation IDs"),
) -> Any:
    """仅返回能评审全部所选标注的用户。 / Return reviewers eligible for every selected annotation."""
    ids = set(parse_positive_int_csv(annotation_ids, "annotation_ids"))
    scopes = _reviewer_scopes(session, current_user, project_id, ids)
    return api_success(data=review_service.reviewer_options(session, project_id, scopes))


def _update_reviews(
    session: SessionDep,
    current_user: CurrentUser,
    project_id: int,
    items: list[ReviewKey],
    updates: ReviewUpdate,
) -> int:
    changes = updates.model_dump(exclude_unset=True)
    reject_null_fields(changes, ("reviewer_id", "annotation_review_status_id"))
    keys = {(item.annotation_id, item.reviewer_id) for item in items}
    ids = {annotation_id for annotation_id, _ in keys}
    target = changes.get("reviewer_id")
    if target is not None and any(owner != target for _, owner in keys):
        scopes = _reviewer_scopes(session, current_user, project_id, ids)
        review_service.validate_reviewer(session, project_id, scopes, target)
    else:
        authz = authorization_service.evaluator(session, current_user, project_id)
        if not authz.admin:
            scopes = review_service.annotation_collections(session, project_id, ids)
            for annotation_id, owner in keys:
                authz.require(
                    AuthorizationAction.REVIEW_EDIT,
                    authorization_service.AuthorizationSubject(
                        frozenset(scopes[annotation_id]), owner_id=owner
                    ),
                    detail="Not enough permissions to edit this review",
                )
    return review_service.update_reviews(session, keys, changes)


@router.patch(
    "",
    response_model=ApiResponse[BatchUpdateResponse],
    summary="批量更新评审 | Batch update reviews",
)
def batch_update_reviews(
    *,
    session: SessionDep,
    current_user: CurrentUser,
    project_id: int = Query(..., description="项目 ID | Project ID"),
    payload: ReviewBatchUpdateRequest,
) -> Any:
    """
    items 使用原评审人，updates.reviewer_id 指定新评审人。评审与任务状态在同一事务中更新。 /
    Use original reviewers in items and the new reviewer in updates.reviewer_id.
    Review and task changes are atomic.
    """
    ensure_batch_updates(payload.updates.model_fields_set)
    updated_count = _update_reviews(session, current_user, project_id, payload.items, payload.updates)
    return api_success(
        data=BatchUpdateResponse(updated_count=updated_count),
        message=f"Successfully updated {updated_count} review(s)",
    )


@router_views.put("/annotations/{annotation_id}/reviews/{reviewer_id}", response_model=ApiResponse[None], summary="更新评审信息 | Update review information")
def update_review(
    *,
    session: SessionDep,
    current_user: CurrentUser,
    project_id: int = Query(..., description="项目 ID | Project ID"),
    annotation_id: int = Path(..., gt=0, description="注释 ID | Annotation ID"),
    reviewer_id: int = Path(..., gt=0, description="评审者 ID | Reviewer ID"),
    review_update: ReviewUpdate,
) -> Any:
    """
    路径为原评审人，修改评审人需完整评审写权限。 /
    The path identifies the original reviewer. Changing reviewer_id requires review:write.
    """
    key = ReviewKey(annotation_id=annotation_id, reviewer_id=reviewer_id)
    _update_reviews(session, current_user, project_id, [key], review_update)
    return api_success()


@router_views.delete(
    "/annotations/{annotation_id}/reviews/{reviewer_id}",
    response_model=ApiResponse[dict],
    summary="删除评审 | Delete review",
)
def delete_review(
    *,
    session: SessionDep,
    current_user: CurrentUser,
    project_id: int = Query(..., description="项目 ID | Project ID"),
    annotation_id: int = Path(..., description="注释 ID | Annotation ID"),
    reviewer_id: int = Path(..., description="评审者 ID | Reviewer ID"),
) -> Any:
    """
    删除评审记录。删除后自动将对应的 annotation 任务状态回退为 assigned。仅限管理员、集合管理者或评审者本人操作。

    Delete a review. Reverts the corresponding annotation task to assigned. Only admins, collection managers or the reviewer can delete.
    """
    review_service.delete_review(
        session=session,
        user=current_user,
        project_id=project_id,
        annotation_id=annotation_id,
        reviewer_id=reviewer_id,
    )
    return api_success(data={"message": "Review deleted successfully"})
