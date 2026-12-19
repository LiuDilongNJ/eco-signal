"""List and CSV contracts must stay aligned as table filters evolve."""

import pytest

from app.core.config import settings
from app.main import app


@pytest.mark.parametrize(
    "resource",
    [
        "projects", "collections", "users", "sites", "audios", "photos", "annotations",
        "reviews", "tasks", "index-logs", "model-runs", "queues", "taxons",
        "sound-classification-records", "label-settings", "licenses", "cameras",
        "lenses", "microphones", "recorders", "sensors",
    ],
)
def test_table_export_accepts_list_filters_without_pagination(resource: str) -> None:
    paths = app.openapi()["paths"]

    def query_params(path: str) -> set[str]:
        operation = paths[f"{settings.API_V1_STR}/{path}"]["get"]
        return {p["name"] for p in operation["parameters"] if p["in"] == "query"}

    table = "media" if resource in {"audios", "photos"} else resource
    expected = query_params(table) - {"page", "page_size"}
    actual = query_params(f"{resource}/exports")
    assert expected <= actual
    assert not {"page", "page_size"} & actual
