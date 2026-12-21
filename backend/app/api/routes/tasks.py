"""任务分配 API 路由。 / Task assignment API routes."""
import logging
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile

from app.api.deps import CurrentUser, SessionDep
from app.api.responses import csv_response
from app.csv_import import attach_import_metadata, parse_import_upload
from app.enums import MediaType
from app.repositories.permission_repository import permission_repository
from app.repositories.task_repository import TaskNavigationAccess
from app.schemas.response import ApiResponse, PagedApiResponse, api_page, api_success
from app.schemas.task import (
    AssignableUserPublic,
    BatchTaskAssignmentRequest,
    TaskAssignmentRequest,
    TaskAssignmentResult,
    TaskListItem,
    TaskNavigationResponse,
    TaskPublic,
)
from app.services import authorization_service, tabular_import_service, task_service
from app.services.authorization_policy import AuthorizationAction

router = APIRouter(prefix="/media", tags=["任务 / tasks"])

logger = logging.getLogger(__name__)


@router.get(
    "/{media_id}/task-assignee-options",
    response_model=ApiResponse[list[AssignableUserPublic]],
    summary="获取符合任务分配条件的用户列表 / Get Assignable Users",
)
def get_assignable_users(
    session: SessionDep,
    media_id: int,
    current_user: CurrentUser,
    project_id: int = Query(..., description="项目 ID / Project ID"),
) -> Any:
    """
    获取有权访问包含指定媒体集合的用户列表。 / Get a list of users who have access to the collection containing the specified media.

    每个用户包含一个 `task_count`（已为该媒体分配给他们的任务数量），前端可以使用它来预勾选复选框。 / Each user includes a `task_count` (how many tasks for this media are already assigned to them), which the frontend can use to pre-check checkboxes.

    - 仅限管理员或对该媒体所属集合拥有 'write' 权限的用户访问。 / Accessible only by Admins or users with 'write' permission on the media's collection.
    """
    users = task_service.get_assignable_users(session, media_id, current_user, project_id)
    result = [AssignableUserPublic(**u) for u in users]
    return api_success(data=result)


@router.get(
    "/{media_id}/tasks",
    response_model=ApiResponse[list[TaskPublic]],
    summary="获取媒体的所有已分配任务 / Get Media Tasks",
)
def get_media_tasks(
    session: SessionDep,
    media_id: int,
    current_user: CurrentUser,
    project_id: int = Query(..., description="项目 ID / Project ID"),
) -> Any:
    """
    获取指定媒体的所有已创建任务。 / Get all created tasks for the specified media.

    返回包含分配者/受分配者姓名、状态、评论和时间戳的详细信息。 / Returns details including assigner/assignee names, status, comments, and timestamps.

    - 仅限管理员或对该媒体拥有 'write' 权限的用户访问。 / Accessible only by Admins or users with 'write' permission on the media.
    """
    tasks = task_service.get_media_tasks(session, media_id, current_user, project_id)
    result = [TaskPublic(**t) for t in tasks]
    return api_success(data=result)


@router.put(
    "/{media_id}/tasks",
    response_model=ApiResponse[TaskAssignmentResult],
    summary="批量为用户分配任务 / Batch Assign Tasks",
)
def assign_tasks(
    session: SessionDep,
    media_id: int,
    current_user: CurrentUser,
    body: TaskAssignmentRequest,
    project_id: int = Query(..., description="项目 ID / Project ID"),
) -> Any:
    """
    使用 upsert 逻辑为特定媒体批量分配任务给用户。 / Batch assign tasks to users for a specific media_id using upsert logic.

    - 如果用户/媒体已存在任务：更新评论和分配者。 / If a task already exists for a user/media: update the comment and assigner.
    - 如果不存在任务：创建一个状态为 'assigned' 的新任务。 / If no task exists: create a new task with status 'assigned'.

    请求体示例： / Request body example:
    ```json
    {
      "type": "media",
      "assignments": [
        {"user_id": 1, "comment": "Please review this media"},
        {"user_id": 2, "comment": ""}
      ]
    }
    ```

    - 仅限管理员或对该媒体拥有 'write' 权限的用户访问。 / Accessible only by Admins or users with 'write' permission on the media.
    """
    assignments_data = [
        {"user_id": item.user_id, "comment": item.comment}
        for item in body.assignments
    ]

    result = task_service.assign_tasks(
        session=session,
        media_id=media_id,
        current_user=current_user,
        task_type=body.type,
        assignments=assignments_data,
        annotation_ids=body.annotation_ids,
        project_id=project_id,
    )
    return api_success(data=result)

router_tasks = APIRouter(prefix="/tasks", tags=["任务列表 / task management"])


@router_tasks.get(
    "/assignee-options",
    response_model=ApiResponse[list[AssignableUserPublic]],
    summary="批量获取可分配任务用户列表 / Get Batch Assignable Users",
)
def get_batch_assignable_users(
    session: SessionDep,
    current_user: CurrentUser,
    project_id: int = Query(..., gt=0, description="项目 ID / Project ID"),
    media_ids: str = Query(..., description="逗号分隔的媒体 ID 列表 / Comma-separated media IDs"),
) -> Any:
    """
    获取对所选全部媒体均具备有效访问权限的可分配用户列表（管理员始终包含）。
    / Get users assignable to all specified media in the project (admins are always included).

    - 仅限管理员或对所选全部媒体所属集合拥有写权限的用户访问。
    / Accessible only by admins or users with collection write permission on every selected media.
    """
    parsed_media_ids = task_service.parse_media_ids(media_ids)
    users = task_service.get_batch_assignable_users(
        session=session,
        media_ids=parsed_media_ids,
        current_user=current_user,
        project_id=project_id,
    )
    result = [AssignableUserPublic(**u) for u in users]
    return api_success(data=result)


@router_tasks.put(
    "",
    response_model=ApiResponse[TaskAssignmentResult],
    summary="跨媒体批量分配任务 / Batch Assign Tasks Across Media",
)
def assign_tasks_batch(
    session: SessionDep,
    current_user: CurrentUser,
    body: BatchTaskAssignmentRequest,
    project_id: int = Query(..., gt=0, description="项目 ID / Project ID"),
) -> Any:
    """
    在单事务内为多个媒体或跨多个媒体的多条标注批量分配任务（upsert）。
    / Atomically batch assign tasks for multiple media or annotations spanning multiple media using upsert logic.

    - 仅限管理员或对涉及的全部媒体所属集合拥有写权限的用户访问。
    / Accessible only by admins or users with collection write permission on every involved media.
    """
    assignments_data = [
        {"user_id": item.user_id, "comment": item.comment}
        for item in body.assignments
    ]
    result = task_service.assign_tasks_batch(
        session=session,
        current_user=current_user,
        project_id=project_id,
        task_type=body.type,
        assignments=assignments_data,
        media_ids=body.media_ids,
        annotation_ids=body.annotation_ids,
    )
    return api_success(data=result)


@router_tasks.get(
    "/navigation-items", response_model=ApiResponse[TaskNavigationResponse],
    summary="获取未审核标注任务导航 / Get pending annotation task navigation",
)
def get_task_navigation(
    session: SessionDep,
    current_user: CurrentUser,
    project_id: int = Query(..., gt=0, description="项目路径 / Project path"),
    media_id: int = Query(..., gt=0, description="当前媒体 / Current media"),
    collection_id: int | None = Query(None, gt=0, description="限定集合 / Collection scope"),
    annotation_id: int | None = Query(None, gt=0, description="当前位置标注 / Anchor annotation"),
) -> ApiResponse[TaskNavigationResponse]:
    """只返回本人可读取的未审核标注任务。 / Return own readable pending annotation tasks.

    媒体与标注必须在同一项目集合路径可读，公开读取与显式权限合并。
    Media and annotations must be readable on the same project/collection path;
    public read access is merged with effective permissions.
    """
    annotation, paths = task_service.get_navigation_anchor(
        session, project_id, collection_id, media_id, annotation_id,
    )
    admin = authorization_service.is_admin(current_user)

    def read_ids(resource: str, own: bool = False) -> frozenset[int]:
        ids = set(permission_repository.get_accessible_collection_ids(
            session, current_user.user_id, resource_type=resource,
            action="read_own" if own else "read", project_id=project_id,
        ))
        if not own:
            ids.update(cid for _, cid in permission_repository.get_public_collection_scopes(
                session, project_id=project_id, require_public_tags=resource == "annotation",
            ))
        return frozenset(ids)

    access = TaskNavigationAccess(
        project_id=project_id, user_id=current_user.user_id, collection_id=collection_id,
        is_admin=admin, media_read_ids=read_ids("media") if not admin else frozenset(),
        annotation_read_ids=read_ids("annotation") if not admin else frozenset(),
        annotation_read_own_ids=read_ids("annotation", own=True) if not admin else frozenset(),
    )
    if not admin and not paths.intersection(access.media_read_ids):
        raise HTTPException(status_code=403, detail="No media read permission in the requested scope")
    if annotation is not None and not task_service.navigation_anchor_visible(session, annotation.annotation_id, access):
        raise HTTPException(status_code=403, detail="No annotation read permission in the requested scope")
    return api_success(data=task_service.get_navigation_items(session, access, media_id, annotation))


@router_tasks.post("/imports", summary="导入任务 / Import Tasks")
async def import_tasks(
    session: SessionDep,
    current_user: CurrentUser,
    project_id: int = Form(..., gt=0),
    collection_id: int = Form(..., gt=0),
    file: UploadFile = File(...),
    dry_run: bool = Form(True),
) -> Any:
    """校验或原子导入任务。仅系统管理员可指定其他分配者。
    Validate or atomically import tasks. Only administrators may specify another assigner.
    """
    authorization_service.require_collection_action(
        session,
        current_user,
        AuthorizationAction.MEDIA_ASSIGN,
        collection_id=collection_id,
        project_id=project_id,
        denied_detail="No permission to assign tasks in this collection",
    )
    parsed = parse_import_upload(file.filename or "", await file.read())
    report = tabular_import_service.import_tasks(
        session,
        parsed.text,
        current_user,
        project_id,
        collection_id,
        can_set_assigner=authorization_service.is_admin(current_user),
        dry_run=dry_run,
    )
    return api_success(message="Import validation completed" if dry_run else "Import completed", data=attach_import_metadata(report, parsed, dry_run=dry_run))

def _task_filters(
    task_id: int | None = Query(None, description="任务 ID / Task ID"),
    type: str | None = Query(None, description="任务类型模糊筛选 / Fuzzy filter by task type"),
    media_name: str | None = Query(None, description="媒体名称 / Media name"),
    media_type: MediaType | None = Query(None, description="媒体类型精确筛选 / Exact media type filter"),
    annotation_id: int | None = Query(None, description="标注 ID / Annotation ID"),
    assigner_id: int | None = Query(None, description="分配者 ID / Assigner ID"),
    assigner_name: str | None = Query(None, description="分配者名称模糊筛选（大小写不敏感） / Fuzzy filter by assigner name (case-insensitive)"),
    assignee_id: int | None = Query(None, description="受分配者 ID / Assignee ID"),
    assignee_name: str | None = Query(None, description="受分配者名称模糊筛选（大小写不敏感） / Fuzzy filter by assignee name (case-insensitive)"),
    collection_id: int | None = Query(None, description="集合 ID / Collection ID"),
    status: str | None = Query(None, description="状态模糊筛选 / Fuzzy filter by status"),
    comment: str | None = Query(None, description="备注 / Comment"),
    datetime_from: datetime | None = Query(None, description="创建时间起 / Creation datetime from"),
    datetime_to:   datetime | None = Query(None, description="创建时间止 / Creation datetime to"),
) -> dict[str, Any]:
    return {
        "task_id": task_id,
        "type": type,
        "media_name": media_name,
        "media_type": media_type,
        "annotation_id": annotation_id,
        "assigner_id": assigner_id,
        "assigner_name": assigner_name,
        "assignee_id": assignee_id,
        "assignee_name": assignee_name,
        "collection_id": collection_id,
        "status": status,
        "comment": comment,
        "datetime_from": datetime_from,
        "datetime_to": datetime_to,
    }


@router_tasks.get(
    "",
    response_model=PagedApiResponse[list[TaskListItem]],
    summary="获取任务列表 / Get task list",
)
def list_tasks(
    session: SessionDep,
    current_user: CurrentUser,
    page: int = Query(1, ge=1, description="页码 / Page number"),
    page_size: int = Query(10, ge=1, le=100, description="每页数量 / Page size"),
    project_id: int | None = Query(None, description="项目 ID / Project ID"),
    filters: dict[str, Any] = Depends(_task_filters),
    order_by:  str | None = Query(None,   description="排序字段 / Sort field"),
    order_dir: str        = Query("asc", description="排序方向 asc/desc / Sort direction"),
) -> Any:
    """
    获取分页的任务列表，支持多条件筛选和排序。 / Get paginated task list with filtering and sorting support.
    
    只有超级管理员、集合管理员能够查看所有相关任务，普通用户只能查看自己分配或被分配的任务。 / Only superusers and collection admins can view all related tasks, normal users can only view tasks assigned by/to them.
    """
    skip = (page - 1) * page_size
    total, items = task_service.list_tasks(
        session=session,
        current_user=current_user,
        skip=skip,
        limit=page_size,
        project_id=project_id,
        order_by=order_by,
        order_dir=order_dir,
        **filters,
    )
    
    return api_page(data=items, total=total, page=page, page_size=page_size)


@router_tasks.get(
    "/exports",
    summary="导出任务列表 / Export task list",
)
def export_tasks(
    session: SessionDep,
    current_user: CurrentUser,
    project_id: int = Query(..., description="项目 ID（必填） / Project ID (required)"),
    filters: dict[str, Any] = Depends(_task_filters),
    order_by:  str | None = Query("task_id",   description="排序字段 / Sort field"),
    order_dir: str        = Query("asc", pattern="^(asc|desc)$", description="排序方向 asc/desc / Sort direction"),
):
    """
    导出任务列表为 CSV 文件。 / Export task list as CSV file.
    """
    csv_data = task_service.export_tasks(
        session=session,
        current_user=current_user,
        project_id=project_id,
        order_by=order_by,
        order_dir=order_dir,
        **filters,
    )

    return csv_response(csv_data, "tasks.csv")


@router_tasks.get(
    "/{task_id}",
    response_model=ApiResponse[TaskListItem],
    summary="获取任务详情 / Get task details",
)
def get_task(
    task_id: int,
    session: SessionDep,
    current_user: CurrentUser
) -> Any:
    """
    获取指定ID的任务详情。 / Get task details by ID.
    """
    task_dict = task_service.get_task(
        session=session,
        current_user=current_user,
        task_id=task_id
    )
    return api_success(data=task_dict)


@router_tasks.delete(
    "/{task_id}",
    response_model=ApiResponse[dict],
    summary="删除任务 / Delete task",
)
def delete_task(
    task_id: int,
    session: SessionDep,
    current_user: CurrentUser,
    project_id: int = Query(..., description="项目 ID / Project ID"),
) -> Any:
    """
    删除任务。仅限超级管理员、相关集合管理员或该任务的分配者执行。 / Delete a task. Only superusers, collection admins or the task assigner can perform this.
    """
    task_service.delete_task(
        session=session,
        current_user=current_user,
        task_id=task_id,
        project_id=project_id,
    )
    return api_success(data={"message": "Task deleted successfully"})
