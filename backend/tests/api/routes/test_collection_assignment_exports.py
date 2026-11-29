from dataclasses import dataclass

import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session

from app.core.config import settings
from app.models import MediaCollection, PhotoSetting, SiteCollection
from tests.api.routes.test_sites import (
    create_test_collection,
    create_test_media,
    create_test_project,
    create_test_site,
    create_user_with_headers,
    grant_permission,
    link_collection_to_project,
)
from tests.utils.csv import read_csv_rows


@dataclass(frozen=True)
class ExportResource:
    path: str
    filename: str
    permission: str

    @property
    def id_column(self) -> str:
        return f"{self.permission}_id"


@pytest.fixture(params=[
    ExportResource("/sites/collections/exports", "site_collections.csv", "site"),
    ExportResource("/audios/collection-links/exports", "audio_collections.csv", "media"),
    ExportResource("/photos/collection-links/exports", "photo_collections.csv", "media"),
], ids=["sites", "audios", "photos"])
def resource(request):
    return request.param


@pytest.fixture
def assignments(db: Session, resource: ExportResource):
    project = create_test_project(db, public=True)
    other_project = create_test_project(db, public=False)
    readable = create_test_collection(db, public_access=False, auto_link_project=False)
    shared = create_test_collection(db, public_access=False, auto_link_project=False)
    public = create_test_collection(db, public_access=True, auto_link_project=False)
    external = create_test_collection(db, public_access=False, auto_link_project=False)
    for collection in (readable, shared, public):
        link_collection_to_project(db, project.project_id, collection.collection_id)
    for collection in (shared, external):
        link_collection_to_project(db, other_project.project_id, collection.collection_id)

    if resource.permission == "site":
        first = create_test_site(db, readable.collection_id).site_id
        second = create_test_site(db, public.collection_id).site_id
        for collection in (shared, public, external):
            db.add(SiteCollection(site_id=first, collection_id=collection.collection_id))
    else:
        media_type = "audio" if resource.filename == "audio_collections.csv" else "photo"
        photo_setting = PhotoSetting(exposure_ms=5, aperture=2.8, iso=100)
        db.add(photo_setting)
        db.flush()
        photo = {"media_type": "photo", "photo_setting_id": photo_setting.photo_setting_id}
        audio = {"media_type": "audio"}
        matching, other = (audio, photo) if media_type == "audio" else (photo, audio)
        first = create_test_media(db, readable.collection_id, **matching).media_id
        second = create_test_media(db, public.collection_id, **matching).media_id
        create_test_media(db, public.collection_id, **other)
        for collection in (shared, public, external):
            db.add(MediaCollection(media_id=first, collection_id=collection.collection_id, added_by=1))
    db.commit()

    return (
        project.project_id, other_project.project_id,
        readable.collection_id, shared.collection_id, public.collection_id, external.collection_id,
        first, second,
    )


def test_export_collection_assignments_admin(
    client: TestClient, superuser_token_headers: dict, resource: ExportResource, assignments,
) -> None:
    project, _, readable, shared, public, _, first, second = assignments
    response = client.get(
        f"{settings.API_V1_STR}{resource.path}",
        params={"project_id": project},
        headers=superuser_token_headers,
    )
    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert response.headers["content-disposition"] == (
        f'attachment; filename="{resource.filename}"; filename*=UTF-8\'\'{resource.filename}'
    )
    assert response.content.startswith(b"\xef\xbb\xbf")
    assert read_csv_rows(response.text) == [
        [resource.id_column, "collection_id"],
        *[[str(item), str(collection)] for item, collection in
          sorted([(first, readable), (first, shared), (first, public), (second, public)])],
    ]


def test_export_collection_assignments_single_collection_sort(
    client: TestClient, superuser_token_headers: dict, resource: ExportResource, assignments,
) -> None:
    project, _, _, _, public, _, first, second = assignments
    response = client.get(
        f"{settings.API_V1_STR}{resource.path}",
        params={
            "project_id": project, "collection_id": public,
            "order_by": "collection_id", "order_dir": "desc",
        },
        headers=superuser_token_headers,
    )
    assert response.status_code == 200
    assert read_csv_rows(response.text) == [
        [resource.id_column, "collection_id"], [str(second), str(public)], [str(first), str(public)],
    ]


def test_export_collection_assignments_project_path_permissions(
    client: TestClient, db: Session, resource: ExportResource, assignments,
) -> None:
    project, other_project, readable, shared, public, external, first, second = assignments
    user, headers = create_user_with_headers(db, client)
    grant_permission(db, user.user_id, resource.permission, "read", readable, project)
    grant_permission(db, user.user_id, resource.permission, "read", shared, other_project)

    url = f"{settings.API_V1_STR}{resource.path}"
    response = client.get(url, params={"project_id": project}, headers=headers)
    assert response.status_code == 200
    assert read_csv_rows(response.text) == [
        [resource.id_column, "collection_id"],
        [str(first), str(readable)], [str(first), str(public)], [str(second), str(public)],
    ]

    response = client.get(url, params={"project_id": other_project}, headers=headers)
    assert response.status_code == 200
    assert read_csv_rows(response.text) == [
        [resource.id_column, "collection_id"], [str(first), str(shared)],
    ]

    for collection in (shared, external):
        response = client.get(
            url, params={"project_id": project, "collection_id": collection}, headers=headers
        )
        assert response.status_code == 200
        assert read_csv_rows(response.text) == [[resource.id_column, "collection_id"]]


def test_export_collection_assignments_requires_login(
    client: TestClient, resource: ExportResource,
) -> None:
    response = client.get(f"{settings.API_V1_STR}{resource.path}", params={"project_id": 1})
    assert response.status_code == 401


@pytest.mark.parametrize("params", [
    {},
    {"project_id": 0},
    {"project_id": 1, "collection_id": -1},
    {"project_id": 1, "order_by": "name"},
    {"project_id": 1, "order_dir": "descending"},
])
def test_export_collection_assignments_validation(
    client: TestClient, superuser_token_headers: dict, resource: ExportResource, params: dict,
) -> None:
    response = client.get(
        f"{settings.API_V1_STR}{resource.path}", params=params, headers=superuser_token_headers
    )
    assert response.status_code == 422
