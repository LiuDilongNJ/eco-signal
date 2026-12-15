"""集合离线包导出 API。 / Collection bundle export API."""

from uuid import UUID

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse

from app.api.deps import (
    ActiveAdmin,
    CurrentUserOptional,
    RedisDep,
    SessionDep,
    TaskPublisherDep,
)
from app.models import Collection, Project
from app.schemas.collection_bundle_export import (
    CollectionBundleExportCreate,
    CollectionBundleExportDownloadTicket,
    CollectionBundleExportPublic,
)
from app.schemas.response import ApiResponse, api_success
from app.services import access_scope_service, collection_bundle_export_service, permission_service

router = APIRouter(
    prefix="/collection-bundle-exports",
    tags=["集合离线包导出 / collection bundle exports"],
)


def _require_project_exists(session: SessionDep, project_id: int) -> None:
    if session.get(Project, project_id) is None:
        raise HTTPException(status_code=404, detail="Project not found")


@router.post(
    "",
    response_model=ApiResponse[CollectionBundleExportPublic],
    summary="创建集合离线包导出 / Create Collection Bundle Export",
)
async def create_collection_bundle_export(
    payload: CollectionBundleExportCreate,
    session: SessionDep,
    current_user: ActiveAdmin,
    publisher: TaskPublisherDep,
) -> ApiResponse[CollectionBundleExportPublic]:
    """
    创建包含全部音频和图片原文件的后台导出任务（仅限管理员）。 /
    Create a background export containing every audio and photo source file (administrator only).
    """
    _require_project_exists(session, payload.project_id)
    if session.get(Collection, payload.collection_id) is None:
        raise HTTPException(status_code=404, detail="Collection not found")
    access_scope_service.resolve_collection_project_id(
        session,
        payload.collection_id,
        payload.project_id,
    )
    data = await collection_bundle_export_service.create_export(
        session,
        project_id=payload.project_id,
        collection_id=payload.collection_id,
        current_user=current_user,
        publisher=publisher,
    )
    return api_success(data=data, message="Collection bundle export queued")


@router.get(
    "",
    response_model=ApiResponse[list[CollectionBundleExportPublic]],
    summary="列出集合离线包导出 / List Collection Bundle Exports",
)
def list_collection_bundle_exports(
    session: SessionDep,
    current_user: ActiveAdmin,
    project_id: int = Query(..., description="项目 ID / Project ID"),
    collection_id: int | None = Query(None, description="集合 ID / Collection ID"),
) -> ApiResponse[list[CollectionBundleExportPublic]]:
    """
    列出当前项目下尚未过期的导出（仅限管理员）。 /
    List non-expired exports for the current project (administrator only).
    """
    _ = current_user
    _require_project_exists(session, project_id)
    return api_success(
        data=collection_bundle_export_service.list_exports(
            session,
            project_id=project_id,
            collection_id=collection_id,
        )
    )


@router.get(
    "/{export_id}",
    response_model=ApiResponse[CollectionBundleExportPublic],
    summary="获取集合离线包导出 / Get Collection Bundle Export",
)
def get_collection_bundle_export(
    export_id: UUID,
    session: SessionDep,
    current_user: ActiveAdmin,
) -> ApiResponse[CollectionBundleExportPublic]:
    """查询导出状态（仅限管理员）。 / Get export status (administrator only)."""
    _ = current_user
    record = collection_bundle_export_service.get_export(session, export_id)
    _require_project_exists(session, record.project_id)
    return api_success(
        data=CollectionBundleExportPublic.model_validate(record, from_attributes=True)
    )


@router.post(
    "/{export_id}/download-tickets",
    response_model=ApiResponse[CollectionBundleExportDownloadTicket],
    summary="创建集合离线包下载凭证 / Create Collection Bundle Download Ticket",
)
async def create_collection_bundle_download_ticket(
    export_id: UUID,
    session: SessionDep,
    redis: RedisDep,
    current_user: ActiveAdmin,
) -> ApiResponse[CollectionBundleExportDownloadTicket]:
    """
    为已完成且未过期的离线包签发短期下载凭证，供浏览器原生流式下载使用（仅限管理员）。 /
    Issue a short-lived download ticket for native browser streaming downloads (administrator only).
    """
    record = collection_bundle_export_service.get_export(session, export_id)
    _require_project_exists(session, record.project_id)
    data = await collection_bundle_export_service.create_download_ticket(
        redis,
        record,
        current_user=current_user,
    )
    return api_success(data=data)


@router.get(
    "/{export_id}/file",
    summary="下载集合离线包 / Download Collection Bundle Export",
)
async def download_collection_bundle_export(
    export_id: UUID,
    session: SessionDep,
    redis: RedisDep,
    current_user: CurrentUserOptional,
    ticket: str | None = Query(
        None,
        description="短期下载凭证（供浏览器原生下载使用） / Short-lived download ticket for native browser downloads",
    ),
) -> FileResponse:
    """下载已完成且未过期的离线包（仅限管理员）。 / Download a completed, non-expired bundle (administrator only)."""
    if ticket is not None:
        download_user = await collection_bundle_export_service.resolve_download_ticket_user(
            session,
            redis,
            export_id=export_id,
            ticket=ticket,
        )
    elif current_user is not None:
        download_user = current_user
    else:
        raise HTTPException(
            status_code=401,
            detail="Not authenticated",
            headers={"WWW-Authenticate": "Bearer"},
        )
    if not permission_service.is_admin(download_user):
        raise HTTPException(status_code=403, detail="The user doesn't have enough privileges")
    record = collection_bundle_export_service.get_export(session, export_id)
    _require_project_exists(session, record.project_id)
    path = collection_bundle_export_service.get_download_path(record)
    return FileResponse(
        path,
        media_type="application/zip",
        filename=record.filename,
        headers={
            "Cache-Control": "private, no-store",
            "Referrer-Policy": "no-referrer",
        },
    )
