from __future__ import annotations

import re
import time

import httpx
import pytest
from fastapi.testclient import TestClient
from sqlmodel import Session, select

from app.core.config import settings
from app.models.network import NetworkNode
from app.models.system import Setting
from app.services import network_service


def _upsert_setting(db: Session, key: str, value: str) -> None:
    row = db.get(Setting, key)
    if row is None:
        row = Setting(name=key, value=value)
    else:
        row.value = value
    db.add(row)
    db.commit()


def test_get_nodes_returns_shared_local_row_after_settings_save(
    client: TestClient, db: Session
) -> None:
    """GET /network-nodes should return the persisted shared local node row."""
    network_service.update_network_settings(
        db,
        network_service.NetworkSettingsUpdate(
            server_name="Local Test Node",
            host_url="",
            latitude=10.123,
            longitude=20.456,
            shared=True,
        ),
    )

    r = client.get(f"{settings.API_V1_STR}/network-nodes")
    assert r.status_code == 200
    payload = r.json()
    assert payload["code"] == 0
    data = payload["data"]
    local_nodes = [n for n in data if n["is_local"] is True]
    assert len(local_nodes) == 1

    local = local_nodes[0]
    assert local["name"] == "Local Test Node"
    assert local["app_url"] == settings.public_origin
    assert local["latitude"] == 10.123
    assert local["longitude"] == 20.456
    assert local["shared"] is True


def test_network_urls_are_validated_and_private_http_is_supported(
    client: TestClient, superuser_token_headers: dict[str, str], monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr(settings, "DOMAIN", "192.168.1.20")
    monkeypatch.setattr(settings, "ENABLE_HTTPS", False)
    monkeypatch.setattr(settings, "FRONTEND_PORT", 8080)
    invalid_settings = client.put(
        f"{settings.API_V1_STR}/network-settings",
        headers=superuser_token_headers,
        json={"server_name": "Node", "host_url": "file:///tmp/host"},
    )
    assert invalid_settings.status_code == 422

    invalid_registration = client.post(
        f"{settings.API_V1_STR}/network-nodes",
        json={"app_url": "//child.example", "name": "Invalid Child"},
    )
    assert invalid_registration.status_code == 422

    normalized = client.put(
        f"{settings.API_V1_STR}/network-settings",
        headers=superuser_token_headers,
        json={
            "server_name": "Private Node",
            "host_url": "",
        },
    )
    assert normalized.status_code == 200
    assert normalized.json()["data"]["app_url"] == "http://192.168.1.20:8080"
    assert normalized.json()["data"]["host_url"] == ""

def test_register_requires_signature_when_secret_configured(
    client: TestClient, db: Session
) -> None:
    """POST /network-nodes should reject unsigned requests when secret exists."""
    secret = "test-secret-123"
    _upsert_setting(db, "network_federation_secret", secret)

    body = {
        "app_url": "https://child.example",
        "name": "Child Node",
        "latitude": 1.0,
        "longitude": 2.0,
        "stats": {"users": 1},
    }

    r = client.post(f"{settings.API_V1_STR}/network-nodes", json=body)
    assert r.status_code == 401


def test_register_accepts_valid_hmac_signature(client: TestClient, db: Session) -> None:
    """POST /network-nodes should accept valid signed request."""
    secret = "test-secret-456"
    app_url = "https://child-valid.example"
    _upsert_setting(db, "network_federation_secret", secret)

    timestamp = str(int(time.time()))
    signature = network_service._compute_signature(secret, timestamp, app_url)

    body = {
        "app_url": app_url,
        "name": "Signed Child",
        "latitude": 30.1,
        "longitude": 120.2,
        "stats": {"users": 3, "projects": 2},
    }
    headers = {
        "X-Federation-Timestamp": timestamp,
        "X-Federation-Signature": signature,
    }

    r = client.post(f"{settings.API_V1_STR}/network-nodes", json=body, headers=headers)
    assert r.status_code == 200
    payload = r.json()
    assert payload["code"] == 0
    assert isinstance(payload["data"], list)
    assert any(item["app_url"] == app_url for item in payload["data"])


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("latitude", -90.1),
        ("latitude", 90.1),
        ("longitude", -180.1),
        ("longitude", 180.1),
    ],
)
def test_register_node_rejects_out_of_range_coordinates(
    client: TestClient, field: str, value: float
) -> None:
    """Node registration rejects coordinates outside WGS84 bounds."""
    body = {
        "app_url": "https://out-of-range.example",
        "name": "Out of Range Node",
        "latitude": 30.0,
        "longitude": 120.0,
    }
    body[field] = value

    response = client.post(f"{settings.API_V1_STR}/network-nodes", json=body)

    assert response.status_code == 422


@pytest.mark.parametrize(
    ("longitude", "latitude"),
    [(-180.0, -90.0), (180.0, 90.0)],
)
def test_register_node_accepts_coordinate_boundaries(
    client: TestClient, longitude: float, latitude: float
) -> None:
    """Node registration accepts inclusive WGS84 coordinate boundaries."""
    response = client.post(
        f"{settings.API_V1_STR}/network-nodes",
        json={
            "app_url": f"https://boundary-{latitude}.example",
            "name": "Boundary Node",
            "latitude": latitude,
            "longitude": longitude,
        },
    )

    assert response.status_code == 200


def test_generate_secret_admin_only(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    normal_user_token_headers: dict[str, str],
) -> None:
    """Only admin can generate federation secret."""
    forbidden = client.post(
        f"{settings.API_V1_STR}/network-secret-rotations",
        headers=normal_user_token_headers,
    )
    assert forbidden.status_code == 403

    ok = client.post(
        f"{settings.API_V1_STR}/network-secret-rotations",
        headers=superuser_token_headers,
    )
    assert ok.status_code == 200
    payload = ok.json()
    assert payload["code"] == 0
    assert payload["data"]["federation_secret"]
    assert db.exec(select(NetworkNode).where(NetworkNode.is_local == True)).first() is None  # noqa: E712
    # token_hex(32) -> 64 hex chars
    assert len(payload["data"]["federation_secret"]) == 64


def test_get_local_stats_endpoint(client: TestClient) -> None:
    """GET /network-statistics should return real-time stats payload."""
    r = client.get(f"{settings.API_V1_STR}/network-statistics")
    assert r.status_code == 200
    payload = r.json()
    assert payload["code"] == 0
    assert "users" in payload["data"]
    assert "projects" in payload["data"]


def test_admin_settings_and_sync_endpoints(
    client: TestClient, superuser_token_headers: dict[str, str]
) -> None:
    """Admin can read/update settings and call manual sync."""
    get_r = client.get(
        f"{settings.API_V1_STR}/network-settings",
        headers=superuser_token_headers,
    )
    assert get_r.status_code == 200
    assert get_r.json()["code"] == 0

    update_r = client.put(
        f"{settings.API_V1_STR}/network-settings",
        headers=superuser_token_headers,
        json={
            "server_name": "Admin Updated Node",
            "host_url": "",
            "latitude": 30.0,
            "longitude": 120.0,
            "shared": True,
        },
    )
    assert update_r.status_code == 200
    assert update_r.json()["code"] == 0

    sync_r = client.post(
        f"{settings.API_V1_STR}/network-node-sync-jobs",
        headers=superuser_token_headers,
    )
    assert sync_r.status_code == 200
    assert sync_r.json()["code"] == 0

    nodes_r = client.get(f"{settings.API_V1_STR}/network-nodes")
    assert nodes_r.status_code == 200
    nodes = nodes_r.json()["data"]
    local = next((n for n in nodes if n["is_local"]), None)
    assert local is not None
    # Time format must be: YYYY-MM-DD HH:mm:ss
    assert re.match(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}", local["last_synced_at"])


@pytest.mark.parametrize(
    "payload",
    [
        {},
        {"server_name": "  "},
        {"server_name": ""},
    ],
)
def test_initial_network_settings_require_server_name(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    payload: dict[str, str],
) -> None:
    """Initial local node creation requires a non-empty server name."""
    response = client.put(
        f"{settings.API_V1_STR}/network-settings",
        headers=superuser_token_headers,
        json=payload,
    )

    assert response.status_code == 422
    assert "required" in response.json()["message"].lower()


def test_initial_network_settings_create_local_node_with_identity_fields(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
) -> None:
    """A valid initial configuration persists the local node."""
    response = client.put(
        f"{settings.API_V1_STR}/network-settings",
        headers=superuser_token_headers,
        json={"server_name": "Initial Node"},
    )

    assert response.status_code == 200
    node = db.exec(select(NetworkNode).where(NetworkNode.is_local == True)).first()  # noqa: E712
    assert node is not None
    assert node.name == "Initial Node"
    assert node.app_url == settings.public_origin


def test_existing_local_node_allows_partial_server_name_update(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
) -> None:
    """Existing local nodes retain partial update behavior."""
    network_service.update_network_settings(
        db,
        network_service.NetworkSettingsUpdate(
            server_name="Before Update"
        ),
    )

    response = client.put(
        f"{settings.API_V1_STR}/network-settings",
        headers=superuser_token_headers,
        json={"server_name": "After Update"},
    )

    assert response.status_code == 200
    data = response.json()["data"]
    assert data["server_name"] == "After Update"
    assert data["app_url"] == settings.public_origin


@pytest.mark.parametrize(
    ("field", "value"),
    [
        ("latitude", -90.1),
        ("latitude", 90.1),
        ("longitude", -180.1),
        ("longitude", 180.1),
    ],
)
def test_update_network_settings_rejects_out_of_range_coordinates(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    field: str,
    value: float,
) -> None:
    """Network settings reject coordinates outside WGS84 bounds."""
    response = client.put(
        f"{settings.API_V1_STR}/network-settings",
        headers=superuser_token_headers,
        json={field: value},
    )

    assert response.status_code == 422


@pytest.mark.parametrize(
    ("longitude", "latitude"),
    [(-180.0, -90.0), (180.0, 90.0)],
)
def test_update_network_settings_accepts_coordinate_boundaries(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    longitude: float,
    latitude: float,
) -> None:
    """Network settings accept inclusive WGS84 coordinate boundaries."""
    response = client.put(
        f"{settings.API_V1_STR}/network-settings",
        headers=superuser_token_headers,
        json={
            "server_name": "Boundary Node",
            "host_url": "",
            "longitude": longitude,
            "latitude": latitude,
        },
    )

    assert response.status_code == 200
    assert response.json()["data"]["longitude"] == longitude
    assert response.json()["data"]["latitude"] == latitude


@pytest.mark.parametrize(
    "payload",
    [
        {"shared": True},
        {"shared": True, "latitude": 30.0},
        {"shared": True, "longitude": 120.0},
    ],
)
def test_public_network_settings_require_both_coordinates(
    client: TestClient,
    superuser_token_headers: dict[str, str],
    payload: dict[str, bool | float],
) -> None:
    """Public nodes must provide both coordinates."""
    response = client.put(
        f"{settings.API_V1_STR}/network-settings",
        headers=superuser_token_headers,
        json={
            "server_name": "Public Node",
            **payload,
        },
    )

    assert response.status_code == 422
    assert "latitude and longitude" in response.json()["message"]


def test_public_network_settings_reject_coordinate_removal(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
) -> None:
    """Public nodes cannot clear either coordinate through a partial update."""
    network_service.update_network_settings(
        db,
        network_service.NetworkSettingsUpdate(
            server_name="Public Node",
            latitude=30.0,
            longitude=120.0,
            shared=True,
        ),
    )

    response = client.put(
        f"{settings.API_V1_STR}/network-settings",
        headers=superuser_token_headers,
        json={"latitude": None},
    )

    assert response.status_code == 422


def test_delete_node_endpoint_variants(
    client: TestClient, db: Session, superuser_token_headers: dict[str, str]
) -> None:
    """Delete endpoint should handle not found/local/remote cases correctly."""
    not_found = client.delete(
        f"{settings.API_V1_STR}/network-nodes/999999",
        headers=superuser_token_headers,
    )
    assert not_found.status_code == 404

    local_node = NetworkNode(
        app_url="https://local-delete.example",
        name="Local Delete",
        is_local=True,
        shared=True,
    )
    db.add(local_node)
    db.commit()
    db.refresh(local_node)

    cannot_delete_local = client.delete(
        f"{settings.API_V1_STR}/network-nodes/{local_node.node_id}",
        headers=superuser_token_headers,
    )
    assert cannot_delete_local.status_code == 400

    remote_node = NetworkNode(
        app_url="https://remote-delete.example",
        name="Remote Delete",
        is_local=False,
        shared=True,
    )
    db.add(remote_node)
    db.commit()
    db.refresh(remote_node)

    delete_remote = client.delete(
        f"{settings.API_V1_STR}/network-nodes/{remote_node.node_id}",
        headers=superuser_token_headers,
    )
    assert delete_remote.status_code == 200
    assert delete_remote.json()["code"] == 0


def test_get_nodes_hides_local_node_when_shared_disabled(client: TestClient, db: Session) -> None:
    network_service.update_network_settings(
        db,
        network_service.NetworkSettingsUpdate(
            server_name="Private Local Node",
            host_url="",
            shared=False,
        ),
    )

    db.add(
        NetworkNode(
            app_url="https://remote-public.example",
            name="Remote Public",
            is_local=False,
            shared=True,
        )
    )
    db.commit()

    r = client.get(f"{settings.API_V1_STR}/network-nodes")

    assert r.status_code == 200
    data = r.json()["data"]
    assert all(node["is_local"] is False for node in data)
    assert any(node["app_url"] == "https://remote-public.example" for node in data)


def test_register_with_shared_false_keeps_remote_node_hidden(client: TestClient, db: Session) -> None:
    secret = "test-secret-hide"
    app_url = "https://child-remove.example"
    _upsert_setting(db, "network_federation_secret", secret)
    db.add(NetworkNode(app_url=app_url, name="Child Remove", is_local=False, shared=True))
    db.commit()

    timestamp = str(int(time.time()))
    signature = network_service._compute_signature(secret, timestamp, app_url)
    headers = {
        "X-Federation-Timestamp": timestamp,
        "X-Federation-Signature": signature,
    }

    r = client.post(
        f"{settings.API_V1_STR}/network-nodes",
        json={"app_url": app_url, "name": "Child Remove", "shared": False},
        headers=headers,
    )

    assert r.status_code == 200
    stored = db.exec(select(NetworkNode).where(NetworkNode.app_url == app_url)).first()
    assert stored is not None
    assert stored.shared is False
    assert all(node["app_url"] != app_url for node in r.json()["data"])


def test_register_with_shared_false_requires_signature_when_secret_configured(
    client: TestClient, db: Session
) -> None:
    _upsert_setting(db, "network_federation_secret", "test-secret-hide-required")

    r = client.post(
        f"{settings.API_V1_STR}/network-nodes",
        json={
            "app_url": "https://child-remove-noauth.example",
            "name": "Child Remove",
            "shared": False,
        },
    )

    assert r.status_code == 401


def test_update_network_settings_reports_registration_status_variants(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    hub_res = client.put(
        f"{settings.API_V1_STR}/network-settings",
        headers=superuser_token_headers,
        json={
            "server_name": "Hub Route Node",
            "host_url": "",
            "shared": False,
        },
    )
    assert hub_res.status_code == 200
    assert hub_res.json()["data"]["registration"] == {"status": "skipped", "error": None}

    class _OkResp:
        def raise_for_status(self) -> None:
            return None

        def json(self):
            return {"data": []}

    monkeypatch.setattr(network_service.httpx, "post", lambda *_args, **_kwargs: _OkResp())
    child_ok = client.put(
        f"{settings.API_V1_STR}/network-settings",
        headers=superuser_token_headers,
        json={
            "server_name": "Child Route Ok",
            "host_url": "https://hub-route.example",
            "latitude": 12.0,
            "longitude": 34.0,
            "shared": True,
        },
    )
    assert child_ok.status_code == 200
    assert child_ok.json()["data"]["registration"] == {"status": "succeeded", "error": None}

    request = httpx.Request("POST", "https://hub-route.example/api/v1/network-nodes")
    response_401 = httpx.Response(
        401,
        json={"detail": "Invalid or missing federation signature"},
        request=request,
    )
    monkeypatch.setattr(
        network_service.httpx,
        "post",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            httpx.HTTPStatusError("Unauthorized", request=request, response=response_401)
        ),
    )

    child_fail = client.put(
        f"{settings.API_V1_STR}/network-settings",
        headers=superuser_token_headers,
        json={"shared": False},
    )
    assert child_fail.status_code == 200
    payload = child_fail.json()
    assert payload["message"] == "Settings saved locally, but hub registration failed"
    assert payload["data"]["shared"] is False
    assert payload["data"]["registration"]["status"] == "failed"
    assert "HTTP 401" in payload["data"]["registration"]["error"]
    assert network_service.get_network_settings(db).shared is False


def test_manual_sync_reports_hub_failure_details(
    client: TestClient,
    db: Session,
    superuser_token_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    db.add(NetworkNode(name="Child", is_local=True, app_url=settings.public_origin))
    _upsert_setting(db, "network_host_url", "https://hub-sync-route.example")
    request = httpx.Request("POST", "https://hub-sync-route.example/api/v1/network-nodes")
    monkeypatch.setattr(
        network_service.httpx,
        "post",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            httpx.ConnectError("connection refused", request=request)
        ),
    )

    sync_res = client.post(
        f"{settings.API_V1_STR}/network-node-sync-jobs",
        headers=superuser_token_headers,
    )

    assert sync_res.status_code == 200
    body = sync_res.json()
    assert body["message"] == "Failed to sync nodes from hub"
    assert body["data"]["ok"] is False
    assert body["data"]["synced"] == 0
    assert "unreachable" in body["data"]["message"]


def test_settings_reject_manual_app_url(
    client: TestClient, superuser_token_headers: dict[str, str]
) -> None:
    response = client.put(
        f"{settings.API_V1_STR}/network-settings",
        headers=superuser_token_headers,
        json={"server_name": "Child", "app_url": "https://other.example"},
    )
    assert response.status_code == 422


def test_manual_sync_moves_child_and_refreshes_map(
    client: TestClient, db: Session, superuser_token_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "DOMAIN", "new.example")
    monkeypatch.setattr(settings, "ENABLE_HTTPS", True)
    monkeypatch.setattr(settings, "FRONTEND_PORT", 443)
    old = NetworkNode(
        name="Child", is_local=True, app_url="https://old.example",
        shared=True, latitude=1, longitude=2,
    )
    db.add(old)
    _upsert_setting(db, "network_host_url", "https://hub.example")
    node_id = old.node_id
    calls = []

    def post(url, *, json, **_kwargs):
        calls.append((url, json["app_url"], json["shared"]))
        nodes = [{"app_url": "https://peer.example", "name": "Peer"}]
        if json["shared"]:
            nodes.append(json)
        return httpx.Response(200, json={"code": 0, "data": nodes}, request=httpx.Request("POST", url))

    monkeypatch.setattr(network_service.httpx, "post", post)
    cfg = client.get(f"{settings.API_V1_STR}/network-settings", headers=superuser_token_headers)
    assert cfg.json()["data"]["app_url"] == "https://new.example"
    assert old.app_url == "https://old.example"
    response = client.post(f"{settings.API_V1_STR}/network-node-sync-jobs", headers=superuser_token_headers)
    assert response.json()["data"] == {"ok": True, "synced": 1, "message": "ok"}
    endpoint = "https://hub.example/api/v1/network-nodes"
    assert calls == [(endpoint, "https://old.example", False), (endpoint, "https://new.example", True)]
    assert db.get(NetworkNode, node_id).app_url == "https://new.example"
    nodes = client.get(f"{settings.API_V1_STR}/network-nodes").json()["data"]
    assert {node["app_url"] for node in nodes} == {"https://new.example", "https://peer.example"}


def test_hub_rejects_registration_using_its_own_address(client: TestClient) -> None:
    response = client.post(
        f"{settings.API_V1_STR}/network-nodes",
        json={"name": "Child", "app_url": settings.public_origin, "shared": False},
    )
    assert response.status_code == 409


def test_manual_registration_requires_admin(
    client: TestClient, normal_user_token_headers: dict[str, str]
) -> None:
    response = client.post(
        f"{settings.API_V1_STR}/network-node-sync-jobs", headers=normal_user_token_headers
    )
    assert response.status_code == 403


def test_move_registers_with_new_hub_even_if_previous_hub_is_unreachable(
    client: TestClient, db: Session, superuser_token_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    old = NetworkNode(name="Child", is_local=True, app_url="https://old.example")
    db.add(old)
    _upsert_setting(db, "network_host_url", "https://hub.example")
    urls = []

    def post(url, **_kwargs):
        urls.append(url)
        if len(urls) == 1:
            raise httpx.ReadTimeout("down")
        return httpx.Response(200, json={"data": []}, request=httpx.Request("POST", url))

    monkeypatch.setattr(network_service.httpx, "post", post)
    response = client.put(
        f"{settings.API_V1_STR}/network-settings",
        headers=superuser_token_headers,
        json={"host_url": "https://next-hub.example"},
    )
    assert response.status_code == 200
    assert response.json()["data"]["registration"] == {"status": "succeeded", "error": None}
    assert "old.example" not in response.text
    assert urls == [
        "https://hub.example/api/v1/network-nodes",
        "https://next-hub.example/api/v1/network-nodes",
    ]
    assert network_service.get_network_settings(db).host_url == "https://next-hub.example"
    assert old.app_url == settings.public_origin
