"""相机 API 路由（管理员 CRUD、相机-镜头关联）。 / Cameras: admin CRUD and camera-lens links."""
from typing import Any, Optional

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile

from app.api.deps import SessionDep, get_current_active_superuser
from app.schemas.batch import BatchUpdateResponse
from app.schemas.device import (
    CameraBatchUpdateRequest,
    CameraCreate,
    CameraLensCreate,
    CameraLensLinkOptionsResponse,
    CameraLensLinksPatchRequest,
    CameraListItem,
    CameraPublic,
    CameraUpdate,
    DeviceImportResponse,
)
from app.schemas.response import ApiResponse, PagedApiResponse, api_page, api_success
from app.services import device_service
from app.services.batch_helpers import parse_positive_int_csv
from app.csv_import import attach_import_metadata, parse_import_upload
from app.utils import parse_uuid

router = APIRouter(prefix="/cameras", tags=["相机 / cameras"])


@router.get(
    "",
    response_model=PagedApiResponse[list[CameraListItem]],
    dependencies=[Depends(get_current_active_superuser)],
    summary="获取相机列表 / List Cameras",
)
def list_cameras(
    session: SessionDep,
    page: int = Query(default=1, ge=1, description="页码 / Page number"),
    page_size: int = Query(default=20, ge=1, le=100, description="每页条数 / Page size"),
    camera_id: Optional[int] = Query(default=None, description="相机 ID 精确筛选 / Filter by camera ID (exact)"),
    uuid: Optional[str] = Query(default=None, description="UUID 精确筛选 / Filter by UUID (exact)"),
    name: Optional[str] = Query(default=None, description="名称模糊搜索 / Fuzzy search by name"),
    version: Optional[str] = Query(default=None, description="型号模糊搜索 / Fuzzy search by version"),
    brand: Optional[str] = Query(default=None, description="品牌模糊搜索 / Fuzzy search by brand"),
    lens_count: Optional[int] = Query(default=None, description="镜头数量精确筛选 / Filter by lens count (exact)"),
    order_by: str = Query(default="camera_id", description="排序字段：camera_id, uuid, name, version, brand, lens_count / Sort field"),
    order_dir: str = Query(default="asc", pattern="^(asc|desc)$", description="排序方向 / Sort direction"),
) -> Any:
    """
    获取所有相机列表（分页，支持筛选和排序），含关联镜头数量。
    Get paginated list of cameras with filter and sort support, including associated lens count.

    仅管理员可访问。 / Admin only.
    """
    filters = {
        "camera_id": camera_id,
        "uuid": parse_uuid(uuid),
        "name": name,
        "version": version,
        "brand": brand,
        "lens_count": lens_count,
    }
    items, total = device_service.list_cameras(session, page, page_size, filters, order_by, order_dir)
    return api_page(data=items, total=total, page=page, page_size=page_size)


@router.get(
    "/exports",
    dependencies=[Depends(get_current_active_superuser)],
    summary="导出相机列表 / Export Cameras",
)
def export_cameras(
    session: SessionDep,
    camera_id: Optional[int] = Query(default=None, description="相机 ID 精确筛选 / Filter by camera ID (exact)"),
    uuid: Optional[str] = Query(default=None, description="UUID 精确筛选 / Filter by UUID (exact)"),
    name: Optional[str] = Query(default=None, description="名称模糊搜索 / Fuzzy search by name"),
    version: Optional[str] = Query(default=None, description="型号模糊搜索 / Fuzzy search by version"),
    brand: Optional[str] = Query(default=None, description="品牌模糊搜索 / Fuzzy search by brand"),
    lens_count: Optional[int] = Query(default=None, description="镜头数量精确筛选 / Filter by lens count (exact)"),
    order_by: str = Query(default="camera_id", description="排序字段：camera_id, uuid, name, version, brand, lens_count / Sort field"),
    order_dir: str = Query(default="asc", pattern="^(asc|desc)$", description="排序方向 / Sort direction"),
) -> Any:
    """
    导出相机列表。 / Export cameras to CSV.

    仅管理员可访问。 / Admin only.
    """
    from app.api.responses import csv_response

    filters = {
        "camera_id": camera_id,
        "uuid": parse_uuid(uuid),
        "name": name,
        "version": version,
        "brand": brand,
        "lens_count": lens_count,
    }
    csv_content = device_service.export_cameras_csv(session, filters, order_by, order_dir)
    return csv_response(csv_content, "cameras.csv")


@router.post("/imports", response_model=ApiResponse[DeviceImportResponse], dependencies=[Depends(get_current_active_superuser)], summary="导入相机 / Import Cameras")
async def import_cameras(session: SessionDep, file: UploadFile = File(...), dry_run: bool = Form(True)) -> Any:
    """使用固定字段模板导入相机。 / Import cameras using the fixed field template."""
    parsed = parse_import_upload(file.filename or "", await file.read())
    report = device_service.import_cameras_csv(session, parsed.text, dry_run=dry_run)
    return api_success(message="Import validation completed" if dry_run else "Import completed", data=attach_import_metadata(report, parsed, dry_run=dry_run))


@router.get(
    "/lens-options",
    response_model=ApiResponse[CameraLensLinkOptionsResponse],
    dependencies=[Depends(get_current_active_superuser)],
    summary="批量获取相机关联镜头选项 / Get Batch Camera Lens Link Options",
)
def get_camera_lens_link_options(
    session: SessionDep,
    camera_ids: str = Query(..., description="相机 ID 列表（逗号分隔） / Camera IDs (comma-separated)"),
    name: Optional[str] = Query(default=None, description="按镜头名称模糊搜索 / Search by lens name"),
) -> Any:
    """
    批量获取多个相机的镜头关联选项及全量/部分关联状态。
    Get lens link options with full and partial membership across selected cameras.

    仅管理员可访问。 / Admin only.
    """
    parsed_camera_ids = parse_positive_int_csv(camera_ids, "camera_ids")
    data = device_service.get_camera_lens_link_options(
        session,
        parsed_camera_ids,
        name=name,
    )
    return api_success(data=data)


@router.patch(
    "/lenses",
    response_model=ApiResponse[BatchUpdateResponse],
    dependencies=[Depends(get_current_active_superuser)],
    summary="增量更新相机镜头关联 / Incrementally Patch Camera Lens Links",
)
def patch_camera_lens_links(
    session: SessionDep,
    payload: CameraLensLinksPatchRequest,
) -> Any:
    """
    非破坏性增量增删一个或多个相机的镜头关联，未提及的已有关联及备注保持不变。
    Incrementally add or remove lens links for one or more cameras without disturbing unmentioned links.

    仅管理员可访问。 / Admin only.
    """
    updated_count = device_service.patch_camera_lens_links(
        session,
        payload.camera_ids,
        add_lens_ids=payload.add_lens_ids,
        remove_lens_ids=payload.remove_lens_ids,
        notes_by_lens_id=payload.notes_by_lens_id,
    )
    return api_success(
        data=BatchUpdateResponse(updated_count=updated_count),
        message=f"Successfully updated lens links for {updated_count} camera(s)",
    )


@router.post(
    "",
    response_model=ApiResponse[None],
    dependencies=[Depends(get_current_active_superuser)],
    summary="创建相机 / Create Camera",
)
def create_camera(session: SessionDep, body: CameraCreate) -> Any:
    """
    创建新相机。 / Create a new camera.

    仅管理员可访问。 / Admin only.
    """
    device_service.create_camera(session, body.name, body.version, body.brand)
    return api_success()


@router.get(
    "/{camera_id}",
    response_model=ApiResponse[CameraPublic],
    dependencies=[Depends(get_current_active_superuser)],
    summary="获取相机详情 / Get Camera",
)
def get_camera(session: SessionDep, camera_id: int) -> Any:
    """
    根据 ID 获取相机详情，含关联的镜头列表。
    Get camera detail by ID, including associated lenses.

    仅管理员可访问。 / Admin only.
    """
    result = device_service.get_camera(session, camera_id)
    return api_success(data=result)


@router.put(
    "/{camera_id}",
    response_model=ApiResponse[None],
    dependencies=[Depends(get_current_active_superuser)],
    summary="更新相机 / Update Camera",
)
def update_camera(session: SessionDep, camera_id: int, body: CameraUpdate) -> Any:
    """
    更新相机信息。 / Update camera information.

    仅管理员可访问。 / Admin only.
    """
    device_service.update_camera(session, camera_id, body)
    return api_success()


@router.patch(
    "",
    response_model=ApiResponse[BatchUpdateResponse],
    dependencies=[Depends(get_current_active_superuser)],
    summary="批量更新相机 / Batch Update Cameras",
)
def batch_update_cameras(session: SessionDep, payload: CameraBatchUpdateRequest) -> Any:
    """
    批量更新多个相机记录。 / Atomically batch update multiple camera records.

    仅管理员可访问。 / Admin only.
    """
    updated_count = device_service.batch_update_cameras(
        session, payload.camera_ids, payload.updates
    )
    return api_success(
        data=BatchUpdateResponse(updated_count=updated_count),
        message=f"Successfully updated {updated_count} camera(s)",
    )


@router.delete(
    "/{camera_id}",
    response_model=ApiResponse,
    dependencies=[Depends(get_current_active_superuser)],
    summary="删除相机 / Delete Camera",
)
def delete_camera(session: SessionDep, camera_id: int) -> Any:
    """
    删除相机。如果被传感器引用则拒绝删除。
    Delete a camera. Rejected if referenced by sensor records.

    仅管理员可访问。 / Admin only.
    """
    device_service.delete_camera(session, camera_id)
    return ApiResponse()


@router.post(
    "/{camera_id}/lenses",
    response_model=ApiResponse[None],
    dependencies=[Depends(get_current_active_superuser)],
    summary="添加相机镜头关联 / Add Camera-Lens Association",
)
def add_camera_lens(session: SessionDep, camera_id: int, body: CameraLensCreate) -> Any:
    """
    为相机添加兼容镜头关联。 / Add a compatible lens association for a camera.

    仅管理员可访问。 / Admin only.
    """
    device_service.add_camera_lens(session, camera_id, body)
    return api_success()


@router.delete(
    "/{camera_id}/lenses/{lens_id}",
    response_model=ApiResponse,
    dependencies=[Depends(get_current_active_superuser)],
    summary="移除相机镜头关联 / Remove Camera-Lens Association",
)
def remove_camera_lens(session: SessionDep, camera_id: int, lens_id: int) -> Any:
    """
    移除相机与镜头的关联。 / Remove a camera-lens association.

    仅管理员可访问。 / Admin only.
    """
    device_service.remove_camera_lens(session, camera_id, lens_id)
    return ApiResponse()
