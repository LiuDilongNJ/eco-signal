from typing import Any

from sqlmodel import Session

from app.models.project import Project
from app.models.user import User
from app.repositories import permission_repository, project_repository
from app.services.authorization_service import is_admin


def build_collection_link_option_groups(
    session: Session,
    *,
    user: User,
    project: Project,
    project_id: int,
    collection_counts: dict[int, int],
    total_count: int,
    option_resource_type: str,
    name: str | None = None,
    other_project_name: str | None = None,
) -> dict[str, Any]:
    """Build grouped link options and selected/partial membership counts for site or media dialogs."""
    selected_collection_ids = sorted(
        cid for cid, cnt in collection_counts.items() if cnt >= total_count
    )
    partial_collection_ids = sorted(
        cid for cid, cnt in collection_counts.items() if 0 < cnt < total_count
    )
    selected_set = set(selected_collection_ids)
    partial_set = set(partial_collection_ids)

    current_collection_ids = set(
        project_repository.get_project_collection_ids(session, project_id)
    )
    manageable_user_id = None if is_admin(user) else user.user_id

    current_rows = project_repository.get_manageable_project_collection_rows(
        session,
        user_id=manageable_user_id,
        resource_type=option_resource_type,
        exclude_project_id=None,
        collection_name=name,
        project_name=None,
    )
    current_collections: list[dict[str, Any]] = []
    for pid, _project_name, cid, cname in current_rows:
        if pid != project_id:
            continue
        current_collections.append(
            {
                "collection_id": cid,
                "name": cname,
                "selected": cid in selected_set,
                "partial": cid in partial_set,
            }
        )

    other_rows = project_repository.get_manageable_project_collection_rows(
        session,
        user_id=manageable_user_id,
        resource_type=option_resource_type,
        exclude_project_id=project_id,
        collection_name=name,
        project_name=other_project_name,
    )

    duplicates_map: dict[int, set[int]] = {}
    for pid, _project_name, cid, _collection_name in other_rows:
        if cid in current_collection_ids:
            continue
        duplicates_map.setdefault(cid, set()).add(pid)

    other_projects_map: dict[int, dict[str, Any]] = {}
    for pid, pname, cid, cname in other_rows:
        if cid in current_collection_ids:
            continue
        if pid not in other_projects_map:
            other_projects_map[pid] = {
                "project_id": pid,
                "project_name": pname,
                "collections": [],
            }
        other_projects_map[pid]["collections"].append(
            {
                "collection_id": cid,
                "name": cname,
                "selected": cid in selected_set,
                "partial": cid in partial_set,
                "duplicate_project_ids": sorted(duplicates_map.get(cid, set())),
            }
        )

    manageable_collection_ids: list[int] | None = None
    if not is_admin(user):
        manageable_collection_ids = permission_repository.get_accessible_collection_ids(
            session,
            user.user_id,
            resource_type=option_resource_type,
            action="write",
        )
    unassigned = project_repository.get_unassigned_collections(
        session,
        collection_ids=manageable_collection_ids,
        name=name,
    )
    unassigned_collections = [
        {
            "collection_id": collection.collection_id,
            "name": collection.name,
            "selected": collection.collection_id in selected_set,
            "partial": collection.collection_id in partial_set,
        }
        for collection in unassigned
        if collection.collection_id not in current_collection_ids
    ]

    return {
        "total_count": total_count,
        "current_project": {
            "project_id": project.project_id,
            "project_name": project.name,
            "collections": current_collections,
        },
        "other_projects": list(other_projects_map.values()),
        "unassigned_collections": unassigned_collections,
        "selected_collection_ids": selected_collection_ids,
        "partial_collection_ids": partial_collection_ids,
    }
