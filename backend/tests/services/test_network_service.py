from __future__ import annotations

import time

import httpx
import pytest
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


def test_verify_federation_request_returns_true_without_secret(db: Session) -> None:
    """Without configured secret, verification should gracefully allow request."""
    ok = network_service.verify_federation_request(
        db,
        timestamp_str=None,
        signature=None,
        app_url="https://child.example",
    )
    assert ok is True


def test_verify_federation_request_rejects_missing_headers_when_secret_set(
    db: Session,
) -> None:
    """With configured secret, missing signature headers should fail."""
    _upsert_setting(db, "network_federation_secret", "unit-secret")

    ok = network_service.verify_federation_request(
        db,
        timestamp_str=None,
        signature=None,
        app_url="https://child.example",
    )
    assert ok is False


def test_verify_federation_request_accepts_valid_signature(db: Session) -> None:
    """Valid timestamp + HMAC should pass verification."""
    secret = "unit-secret-valid"
    app_url = "https://child-valid.example"
    _upsert_setting(db, "network_federation_secret", secret)

    timestamp = str(int(time.time()))
    signature = network_service._compute_signature(secret, timestamp, app_url)

    ok = network_service.verify_federation_request(
        db,
        timestamp_str=timestamp,
        signature=signature,
        app_url=app_url,
    )
    assert ok is True


def test_verify_federation_request_rejects_expired_timestamp(db: Session) -> None:
    """Timestamp outside tolerance window should fail verification."""
    secret = "unit-secret-expired"
    app_url = "https://child-expired.example"
    _upsert_setting(db, "network_federation_secret", secret)

    old_timestamp = str(int(time.time()) - 3600)
    signature = network_service._compute_signature(secret, old_timestamp, app_url)

    ok = network_service.verify_federation_request(
        db,
        timestamp_str=old_timestamp,
        signature=signature,
        app_url=app_url,
    )
    assert ok is False


def test_verify_federation_request_rejects_invalid_timestamp(db: Session) -> None:
    _upsert_setting(db, "network_federation_secret", "unit-secret-invalid-ts")
    ok = network_service.verify_federation_request(
        db,
        timestamp_str="not-an-int",
        signature="abc",
        app_url="https://child-invalid-ts.example",
    )
    assert ok is False


@pytest.fixture(autouse=True)
def deployment(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "DOMAIN", "child.example")
    monkeypatch.setattr(settings, "ENABLE_HTTPS", True)
    monkeypatch.setattr(settings, "FRONTEND_PORT", 443)
    monkeypatch.setattr(
        network_service.httpx,
        "post",
        lambda url, **_kwargs: httpx.Response(200, json={"data": []}, request=httpx.Request("POST", url)),
    )


def test_get_network_settings_uses_deployment_before_initialization(db: Session) -> None:
    result = network_service.get_network_settings(db)
    assert result.app_url == "https://child.example"
    assert result.server_name == ""
    assert network_service.network_repository.get_local_node(db) is None


def test_update_network_settings_explicit_null_clears_coordinate_and_omission_preserves_other_values(
    db: Session,
) -> None:
    network_service.update_network_settings(
        db,
        network_service.NetworkSettingsUpdate(
            server_name="Settings node",
            host_url="https://child.example",
            latitude=10.5,
            longitude=20.5,
            federation_secret="secret-to-clear",
        ),
    )

    result = network_service.update_network_settings(
        db,
        network_service.NetworkSettingsUpdate(latitude=None, federation_secret=""),
    )

    assert result.latitude is None
    assert result.longitude == 20.5
    assert result.server_name == "Settings node"
    assert result.federation_secret == ""

def test_get_public_nodes_uses_local_stats_when_local_row_exists(db: Session) -> None:
    _upsert_setting(db, "network_host_url", "https://child.example")
    network_service.update_network_settings(
        db,
        network_service.NetworkSettingsUpdate(
            server_name="Local Existing",
            host_url="https://child.example",
            latitude=30.0,
            longitude=120.0,
            shared=True,
        ),
    )
    result = network_service.get_public_nodes(db)
    assert any(n.is_local and n.app_url == "https://child.example" for n in result)


def test_sync_from_host_returns_early_for_host_mode(db: Session) -> None:
    network_service.update_network_settings(
        db,
        network_service.NetworkSettingsUpdate(
            server_name="Host Self",
            host_url="https://child.example",
        ),
    )
    result = network_service.sync_from_host(db)
    assert result.message == "host node – sync not needed"


def test_sync_from_host_handles_unreachable_host(monkeypatch: pytest.MonkeyPatch, db: Session) -> None:
    network_service.update_network_settings(
        db,
        network_service.NetworkSettingsUpdate(
            server_name="Unreachable Child",
            host_url="https://host-unreachable.example",
        ),
    )

    def _boom(*_args, **_kwargs):
        raise RuntimeError("down")

    monkeypatch.setattr(network_service.httpx, "post", _boom)
    result = network_service.sync_from_host(db)
    assert result.synced == 0
    assert "unreachable" in result.message


def test_sync_from_host_success(monkeypatch: pytest.MonkeyPatch, db: Session) -> None:
    network_service.update_network_settings(
        db,
        network_service.NetworkSettingsUpdate(
            server_name="Sync Child",
            host_url="https://host-sync.example",
        ),
    )
    db.add(
        NetworkNode(
            app_url="https://old-remote.example",
            name="Old Remote",
            is_local=False,
            shared=True,
        )
    )
    db.commit()

    class _Resp:
        def raise_for_status(self) -> None:
            return None

        def json(self):
            return {
                "data": [
                    {"app_url": "https://child.example", "name": "Self"},
                    {
                        "app_url": "https://new-remote.example",
                        "name": "New Remote",
                        "stats": {"users": 2, "projects": 1},
                    },
                ]
            }

    monkeypatch.setattr(network_service.httpx, "post", lambda *args, **kwargs: _Resp())
    result = network_service.sync_from_host(db)
    assert result.synced == 1
    assert db.exec(
        select(NetworkNode).where(
            NetworkNode.app_url == "https://new-remote.example"
        )
    ).first() is not None


def test_register_to_host_not_child_returns_early(db: Session) -> None:
    cfg = network_service.NetworkSettings(
        app_url="https://self.example",
        host_url="https://self.example",
    )
    result = network_service.register_to_host(db, cfg)
    assert result.message == "not a child node"


def test_register_to_host_unreachable(monkeypatch: pytest.MonkeyPatch, db: Session) -> None:
    cfg = network_service.NetworkSettings(
        app_url="https://child-reg.example",
        host_url="https://host-reg.example",
        shared=True,
    )

    def _boom(*_args, **_kwargs):
        raise RuntimeError("post down")

    monkeypatch.setattr(network_service.httpx, "post", _boom)
    result = network_service.register_to_host(db, cfg)
    assert result.synced == 0
    assert "unreachable" in result.message


def test_register_to_host_posts_hidden_state_when_local_node_not_shared(
    monkeypatch: pytest.MonkeyPatch, db: Session
) -> None:
    cfg = network_service.NetworkSettings(
        app_url="https://child-private.example",
        host_url="https://host-private.example",
        shared=False,
    )
    posted_payloads: list[dict] = []

    class _Resp:
        def raise_for_status(self) -> None:
            return None

        def json(self):
            return {"data": []}

    def _post(*_args, **kwargs):
        posted_payloads.append(kwargs["json"])
        return _Resp()

    monkeypatch.setattr(network_service.httpx, "post", _post)

    result = network_service.register_to_host(db, cfg)

    assert result.synced == 0
    assert result.message == "ok"
    assert len(posted_payloads) == 1
    assert posted_payloads[0]["app_url"] == "https://child-private.example"
    assert posted_payloads[0]["name"] == "https://child-private.example"
    assert posted_payloads[0]["shared"] is False
    assert set(posted_payloads[0]["stats"]) == {
        "users",
        "projects",
        "collections",
        "audios",
        "photos",
        "videos",
        "annotations",
        "sites",
    }


def test_register_to_host_success(monkeypatch: pytest.MonkeyPatch, db: Session) -> None:
    cfg = network_service.NetworkSettings(
        server_name="Child Reg",
        app_url="https://child-reg-ok.example",
        host_url="https://host-reg-ok.example",
        shared=True,
        federation_secret="secret-ok",
    )

    class _Resp:
        def raise_for_status(self) -> None:
            return None

        def json(self):
            return {
                "data": [
                    {"app_url": "https://child-reg-ok.example", "name": "Self"},
                    {
                        "app_url": "https://remote-after-reg.example",
                        "name": "Remote After Reg",
                        "stats": {"users": 5},
                    },
                ]
            }

    monkeypatch.setattr(network_service.httpx, "post", lambda *args, **kwargs: _Resp())
    result = network_service.register_to_host(db, cfg)
    assert result.synced == 1
    assert db.exec(
        select(NetworkNode).where(
            NetworkNode.app_url == "https://remote-after-reg.example"
        )
    ).first() is not None


def test_get_public_nodes_hides_local_node_when_not_shared(db: Session) -> None:
    network_service.update_network_settings(
        db,
        network_service.NetworkSettingsUpdate(
            server_name="Private Local",
            host_url="https://private-local.example",
            shared=False,
        ),
    )
    db.add(
        NetworkNode(
            app_url="https://remote-visible.example",
            name="Remote Visible",
            is_local=False,
            shared=True,
        )
    )
    db.commit()

    result = network_service.get_public_nodes(db)

    assert all(not node.is_local for node in result)
    assert any(node.app_url == "https://remote-visible.example" for node in result)


def test_handle_registration_keeps_hidden_remote_node_out_of_public_list(db: Session) -> None:
    result = network_service.handle_registration(
        db,
        network_service.NodeRegistration(
            app_url="https://child-hidden.example",
            name="Hidden Child",
            shared=False,
        ),
    )

    stored = db.exec(
        select(NetworkNode).where(NetworkNode.app_url == "https://child-hidden.example")
    ).first()

    assert stored is not None
    assert stored.shared is False
    assert all(node.app_url != "https://child-hidden.example" for node in result)


def test_update_network_settings_syncs_hidden_registration_when_shared_switched_off(
    monkeypatch: pytest.MonkeyPatch, db: Session
) -> None:
    network_service.update_network_settings(
        db,
        network_service.NetworkSettingsUpdate(
            server_name="Child Shared",
            host_url="https://host-shared.example",
            latitude=30.0,
            longitude=120.0,
            shared=True,
        ),
    )

    calls: list[bool] = []

    def _fake_register(_session: Session, cfg=None, **_kwargs):
        calls.append(cfg.shared)
        return network_service.SyncResult(synced=0, message="ok")

    monkeypatch.setattr(network_service, "register_to_host", _fake_register)

    result = network_service.update_network_settings(
        db,
        network_service.NetworkSettingsUpdate(shared=False),
    )

    assert result.shared is False
    assert calls == [False]
    assert result.registration.status == "succeeded"
    assert result.registration.error is None


def test_register_to_host_reports_http_401_error_detail(
    monkeypatch: pytest.MonkeyPatch, db: Session
) -> None:
    cfg = network_service.NetworkSettings(
        app_url="https://child-401.example",
        host_url="https://host-401.example",
        shared=True,
    )
    request = httpx.Request("POST", "https://host-401.example/api/v1/network-nodes")
    response = httpx.Response(
        401,
        json={"detail": "Invalid or missing federation signature"},
        request=request,
    )

    def _post(*_args, **_kwargs):
        raise httpx.HTTPStatusError("Unauthorized", request=request, response=response)

    monkeypatch.setattr(network_service.httpx, "post", _post)

    result = network_service.register_to_host(db, cfg)

    assert result.ok is False
    assert result.synced == 0
    assert "HTTP 401" in result.message
    assert "Invalid or missing federation signature" in result.message
    assert "federation secret" in result.message


def test_register_to_host_reports_http_500_and_timeout_and_invalid_json(
    monkeypatch: pytest.MonkeyPatch, db: Session
) -> None:
    cfg = network_service.NetworkSettings(
        app_url="https://child-errors.example",
        host_url="https://host-errors.example",
        shared=True,
    )
    request = httpx.Request("POST", "https://host-errors.example/api/v1/network-nodes")
    response_500 = httpx.Response(500, json={"message": "Internal error"}, request=request)

    monkeypatch.setattr(
        network_service.httpx,
        "post",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            httpx.HTTPStatusError("Server Error", request=request, response=response_500)
        ),
    )
    res_500 = network_service.register_to_host(db, cfg)
    assert res_500.ok is False
    assert "HTTP 500" in res_500.message
    assert "Internal error" in res_500.message

    monkeypatch.setattr(
        network_service.httpx,
        "post",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            httpx.ReadTimeout("timed out", request=request)
        ),
    )
    res_timeout = network_service.register_to_host(db, cfg)
    assert res_timeout.ok is False
    assert "unreachable" in res_timeout.message
    assert "timed out" in res_timeout.message

    class _BadPayloadResp:
        def raise_for_status(self) -> None:
            return None

        def json(self):
            return {"data": "not-a-list"}

    monkeypatch.setattr(network_service.httpx, "post", lambda *_args, **_kwargs: _BadPayloadResp())
    res_invalid = network_service.register_to_host(db, cfg)
    assert res_invalid.ok is False
    assert "Invalid response" in res_invalid.message

    class _NonJsonResp:
        def raise_for_status(self) -> None:
            return None

        def json(self):
            raise ValueError("bad json")

    monkeypatch.setattr(network_service.httpx, "post", lambda *_args, **_kwargs: _NonJsonResp())
    res_non_json = network_service.register_to_host(db, cfg)
    assert res_non_json.ok is False
    assert "Invalid response" in res_non_json.message

    response_422 = httpx.Response(
        422,
        json={"detail": [{"msg": "app_url invalid"}]},
        request=request,
    )
    monkeypatch.setattr(
        network_service.httpx,
        "post",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            httpx.HTTPStatusError("Unprocessable", request=request, response=response_422)
        ),
    )
    res_422 = network_service.register_to_host(db, cfg)
    assert res_422.ok is False
    assert "app_url invalid" in res_422.message

    response_502 = httpx.Response(502, text="Bad Gateway", request=request)
    monkeypatch.setattr(
        network_service.httpx,
        "post",
        lambda *_args, **_kwargs: (_ for _ in ()).throw(
            httpx.HTTPStatusError("Bad Gateway", request=request, response=response_502)
        ),
    )
    res_502 = network_service.register_to_host(db, cfg)
    assert res_502.ok is False
    assert "Bad Gateway" in res_502.message


def test_update_network_settings_returns_skipped_for_hub_with_trailing_slash(
    db: Session,
) -> None:
    result = network_service.update_network_settings(
        db,
        network_service.NetworkSettingsUpdate(
            server_name="Hub Node",
            host_url="https://child.example/",
        ),
    )

    assert result.registration.status == "skipped"
    assert result.registration.error is None


def test_update_network_settings_persists_locally_when_registration_fails(
    monkeypatch: pytest.MonkeyPatch, db: Session
) -> None:
    monkeypatch.setattr(
        network_service,
        "register_to_host",
        lambda _session, _cfg=None, **_kwargs: network_service.SyncResult(
            synced=0,
            message="Hub unreachable at https://down-hub.example/api/v1/network-nodes: refused",
            ok=False,
        ),
    )

    result = network_service.update_network_settings(
        db,
        network_service.NetworkSettingsUpdate(
            server_name="Child Local Saved",
            host_url="https://down-hub.example",
            latitude=31.2,
            longitude=121.4,
            shared=True,
        ),
    )

    assert result.server_name == "Child Local Saved"
    assert result.registration.status == "failed"
    assert result.registration.error is not None
    assert "unreachable" in result.registration.error

    persisted = network_service.get_network_settings(db)
    assert persisted.server_name == "Child Local Saved"
    assert persisted.shared is True


def test_sync_from_host_skips_local_node_with_trailing_slash(
    monkeypatch: pytest.MonkeyPatch, db: Session
) -> None:
    network_service.update_network_settings(
        db,
        network_service.NetworkSettingsUpdate(
            server_name="Slash Child",
            host_url="https://host-sync-slash.example",
        ),
    )

    class _Resp:
        def raise_for_status(self) -> None:
            return None

        def json(self):
            return {
                "data": [
                    {"app_url": "https://child.example/", "name": "Self With Slash"},
                    {"app_url": "https://peer-sync-slash.example", "name": "Peer Node"},
                ]
            }

    monkeypatch.setattr(network_service.httpx, "post", lambda *_args, **_kwargs: _Resp())
    result = network_service.sync_from_host(db)

    assert result.ok is True
    assert result.synced == 1
    assert db.exec(
        select(NetworkNode).where(NetworkNode.app_url == "https://child.example/")
    ).first() is None
    assert db.exec(
        select(NetworkNode).where(NetworkNode.app_url == "https://peer-sync-slash.example")
    ).first() is not None


@pytest.fixture
def moved_child(db: Session) -> NetworkNode:
    local = NetworkNode(
        name="Child", is_local=True, app_url="https://old.example",
        shared=True, latitude=1, longitude=2,
    )
    db.add(local)
    _upsert_setting(db, "network_host_url", "https://hub.example")
    _upsert_setting(db, "network_federation_secret", "test-key")
    return local


def test_move_silently_skips_failed_hide_and_never_retries_it(
    db: Session, moved_child: NetworkNode, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = []

    def post(url, *, json, headers, **_kwargs):
        calls.append((json["app_url"], json["shared"]))
        assert headers["X-Federation-Signature"] == network_service._compute_signature(
            "test-key", headers["X-Federation-Timestamp"], json["app_url"]
        )
        if len(calls) == 1:
            raise httpx.ReadTimeout("timeout")
        return httpx.Response(200, json={"data": []}, request=httpx.Request("POST", url))

    monkeypatch.setattr(network_service.httpx, "post", post)
    result = network_service.update_network_settings(
        db, network_service.NetworkSettingsUpdate(server_name="Updated")
    )
    assert result.registration.status == "succeeded"
    assert result.registration.error is None
    assert result.app_url == settings.public_origin
    assert moved_child.name == "Updated"
    assert moved_child.app_url == settings.public_origin
    assert calls == [("https://old.example", False), (settings.public_origin, True)]
    assert network_service.sync_from_host(db).ok
    assert network_service.sync_from_host(db, hide_previous=False).ok
    assert calls[2:] == [(settings.public_origin, True)] * 2


def test_move_retries_only_new_address_after_registration_failure(
    db: Session, moved_child: NetworkNode, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = []
    db.add(NetworkNode(name="Peer", app_url="https://peer.example"))
    db.commit()

    def post(url, *, json, **_kwargs):
        calls.append((json["app_url"], json["shared"]))
        if len(calls) == 2:
            raise httpx.ConnectError("down")
        return httpx.Response(200, json={"data": []}, request=httpx.Request("POST", url))

    monkeypatch.setattr(network_service.httpx, "post", post)
    assert not network_service.sync_from_host(db).ok
    assert moved_child.app_url == settings.public_origin
    assert network_service.network_repository.get_by_url(db, "https://peer.example")
    assert network_service.sync_from_host(db).ok
    assert calls == [
        ("https://old.example", False),
        (settings.public_origin, True),
        (settings.public_origin, True),
    ]


@pytest.mark.parametrize("status", [200, 401, 503])
def test_move_ignores_hide_response(
    db: Session, moved_child: NetworkNode, monkeypatch: pytest.MonkeyPatch, status: int,
    caplog: pytest.LogCaptureFixture,
) -> None:
    calls = []

    def post(url, *, json, **_kwargs):
        calls.append(json["app_url"])
        request = httpx.Request("POST", url)
        if len(calls) == 1:
            return httpx.Response(status, text="ignored", request=request)
        return httpx.Response(200, json={"data": []}, request=request)

    monkeypatch.setattr(network_service.httpx, "post", post)
    result = network_service.sync_from_host(db)
    assert result.ok and result.message == "ok"
    assert calls == ["https://old.example", settings.public_origin]
    assert moved_child.app_url == settings.public_origin
    assert not [r for r in caplog.records if r.name == network_service.logger.name]


def test_scheduled_sync_only_posts_current_address(
    db: Session, moved_child: NetworkNode, monkeypatch: pytest.MonkeyPatch
) -> None:
    calls = []

    def post(url, *, json, **_kwargs):
        calls.append((json["app_url"], json["shared"]))
        return httpx.Response(200, json={"data": []}, request=httpx.Request("POST", url))

    monkeypatch.setattr(network_service.httpx, "post", post)
    assert network_service.sync_from_host(db, hide_previous=False).ok
    assert calls == [(settings.public_origin, True)]
    assert moved_child.app_url == settings.public_origin


def test_hub_move_preserves_its_role_and_local_row(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    local = NetworkNode(name="Hub", app_url="https://old.example", is_local=True)
    db.add(local)
    db.add(NetworkNode(name="Cached", app_url=settings.public_origin))
    _upsert_setting(db, "network_host_url", "https://old.example/")
    monkeypatch.setattr(network_service.httpx, "post", lambda *_a, **_kw: pytest.fail("Unexpected registration"))
    assert network_service.sync_from_host(db).ok
    assert local.app_url == settings.public_origin
    assert network_service.get_network_settings(db).host_url == ""
    assert network_service.network_repository.get_all(db) == [local]


def test_sync_skips_unconfigured_instance(db: Session) -> None:
    assert network_service.sync_from_host(db).ok
    assert network_service.network_repository.get_local_node(db) is None


def test_sync_refreshes_public_map_but_reports_rejected_registration(
    db: Session, monkeypatch: pytest.MonkeyPatch
) -> None:
    db.add(NetworkNode(name="Child", is_local=True, app_url=settings.public_origin))
    _upsert_setting(db, "network_host_url", "https://hub.example")
    monkeypatch.setattr(
        network_service.httpx, "post",
        lambda url, **_kwargs: httpx.Response(401, request=httpx.Request("POST", url)),
    )
    monkeypatch.setattr(
        network_service.httpx, "get",
        lambda url, **_kwargs: httpx.Response(
            200, json={"data": [{"app_url": "https://peer.example", "name": "Peer"}]},
            request=httpx.Request("GET", url),
        ),
    )
    result = network_service.sync_from_host(db)
    assert not result.ok
    assert "401" in result.message
    assert result.synced == 1
    assert network_service.network_repository.get_by_url(db, "https://peer.example")
