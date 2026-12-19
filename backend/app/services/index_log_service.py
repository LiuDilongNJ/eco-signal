from typing import Any

from fastapi import HTTPException
from sqlmodel import Session, select

from app.csv_export import CsvColumn, export_columns_csv
from app.models.media import MediaCollection
from app.models.user import User
from app.repositories import index_log_repository, permission_repository
from app.schemas.index_log import IndexLogDeleteItem, IndexLogRead
from app.services import authorization_service, permission_service
from app.services.authorization_policy import AuthorizationAction

_INDEX_LOG_EXPORT_COLUMNS = [
    CsvColumn("log_id"), CsvColumn("media_name"),
    CsvColumn("user_name"), CsvColumn("user_id"),
    CsvColumn("index_name"), CsvColumn("version"),
    CsvColumn("min_time"), CsvColumn("max_time"),
    CsvColumn("min_frequency"), CsvColumn("max_frequency"),
    CsvColumn("variable_type"), CsvColumn("variable_order"),
    CsvColumn("variable_name"), CsvColumn("variable_value"),
    CsvColumn("creation_date"),
]


def list_index_logs(
    session: Session,
    current_user: User,
    page: int = 1,
    page_size: int | None = 15,
    **kwargs,
) -> tuple[list[dict[str, Any]], int]:
    """
    Get a paginated list of index logs with permissions applied.

    Permission: collection:write → all logs in those collections,
    otherwise → only own logs.
    """
    is_admin = permission_service.is_admin(current_user)
    accessible_collection_scopes = None
    if not is_admin:
        accessible_collection_scopes = permission_repository.get_accessible_collection_scopes(
            session,
            user_id=current_user.user_id,
            resource_type="collection",
            action="write"
        )
    
    items, total = index_log_repository.get_logs_page(
        session=session,
        user_id=current_user.user_id,
        is_admin=is_admin,
        accessible_collection_ids=None,
        accessible_collection_scopes=accessible_collection_scopes,
        page=page,
        page_size=page_size,
        **kwargs
    )
    project_id = kwargs.get("project_id")
    media_ids = {int(item["media_id"]) for item in items if item.get("media_id") is not None}
    media_collections = authorization_service.media_collection_map(
        session, media_ids, project_id
    )
    authz = authorization_service.evaluator(session, current_user, project_id)
    data = []
    for item in items:
        linked_ids = media_collections.get(item.get("media_id"), set())
        payload = dict(item)
        payload["capabilities"] = authz.index_log_capabilities(
            linked_ids, user_id=item.get("user_id")
        )
        data.append(IndexLogRead.model_validate(payload).model_dump(mode="json"))
    return data, total


def export_index_logs(
    session: Session,
    current_user: User,
    order_by: str | None = "log_id",
    order_dir: str = "asc",
    **kwargs
) -> str:
    """
    Export index logs to CSV with permissions applied.

    Permission: collection:write → all logs in those collections,
    otherwise → only own logs.
    """
    items, _ = list_index_logs(
        session=session,
        current_user=current_user,
        page=1,
        page_size=None,
        order_by=order_by,
        order_dir=order_dir,
        **kwargs,
    )
    return export_columns_csv(_INDEX_LOG_EXPORT_COLUMNS, items)


def delete_index_logs(
    session: Session,
    current_user: User,
    delete_items: list[IndexLogDeleteItem],
    project_id: int,
) -> int:
    """
    Batch delete index logs with permissions check.
    Requires project:write level access to the media or site containing them.
    """
    is_admin = permission_service.is_admin(current_user)
    deleted_count = 0
    seen: set[tuple[int, int, int]] = set()

    for item in delete_items:
        group_identity = (item.log_id, item.media_id, item.index_id)
        if group_identity in seen:
            continue
        seen.add(group_identity)

        if not index_log_repository.has_group(
            session,
            log_id=item.log_id,
            media_id=item.media_id,
            index_id=item.index_id,
        ):
            if index_log_repository.has_log_id(session, log_id=item.log_id):
                raise HTTPException(status_code=404, detail="Index log group not found")
            continue
        media_id = item.media_id
        index_id = item.index_id
            
        if not is_admin:
            owner_id = index_log_repository.get_group_user_id(
                session,
                log_id=item.log_id,
                media_id=media_id,
                index_id=index_id,
            )
            if owner_id == current_user.user_id:
                removed_rows = index_log_repository.delete_group(
                    session,
                    log_id=item.log_id,
                    media_id=media_id,
                    index_id=index_id,
                )
                if removed_rows > 0:
                    deleted_count += 1
                continue
            # A log belongs to a media, which belongs to collections
            media_colls = session.exec(select(MediaCollection).where(MediaCollection.media_id == media_id)).all()
            media_coll_ids = [mc.collection_id for mc in media_colls]
            
            authorization_service.evaluator(session, current_user, project_id).require(
                AuthorizationAction.INDEX_LOG_DELETE,
                authorization_service.AuthorizationSubject(
                    frozenset(media_coll_ids), owner_id=owner_id
                ),
                detail=f"Not enough permissions to delete log {item.log_id}",
            )

        removed_rows = index_log_repository.delete_group(
            session,
            log_id=item.log_id,
            media_id=media_id,
            index_id=index_id,
        )
        if removed_rows > 0:
            deleted_count += 1
        
    return deleted_count
