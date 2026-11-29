import pytest

from app.services import media_service, site_service
from tests.utils.csv import read_csv_rows


@pytest.mark.parametrize(
    ("service", "repository", "id_column", "kwargs"),
    [
        (site_service.export_site_collection_assignments_csv, site_service.site_repository, "site_id", {}),
        (media_service.export_media_collection_assignments_csv, media_service.media_repository,
         "media_id", {"media_type": "audio"}),
    ],
    ids=["sites", "media"],
)
@pytest.mark.parametrize("rows", [[], [(7, 11), (7, 12)]], ids=["empty", "multi-collection"])
def test_collection_assignment_csv(monkeypatch, service, repository, id_column, kwargs, rows):
    monkeypatch.setattr(repository, "list_collection_assignments", lambda *args, **kwargs: rows)

    content = service(None, [11, 12], order_by=id_column, order_dir="asc", **kwargs)

    assert read_csv_rows(content) == [
        [id_column, "collection_id"], *[[str(item), str(collection)] for item, collection in rows],
    ]
