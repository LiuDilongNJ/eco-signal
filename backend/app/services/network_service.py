import hashlib
import hmac
import logging
import secrets
import time
from contextlib import suppress

import httpx
from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.exc import DataError, IntegrityError
from sqlmodel import Session

from app.core.config import settings
from app.models import (
    Annotation,
    Collection,
    Media,
    Project,
    Site,
    User,
)
from app.models.network import NetworkNode
from app.models.system import Setting
from app.repositories.network_repository import network_repository
from app.schemas.network import (
    FederationRegistrationStatus,
    NetworkNodePublic,
    NetworkSettings,
    NetworkSettingsSaveResponse,
    NetworkSettingsUpdate,
    NodeRegistration,
    NodeStats,
    SyncResult,
)

logger = logging.getLogger(__name__)

# Setting table keys

_KEY_HOST_URL = "network_host_url"
_KEY_FEDERATION_SECRET = "network_federation_secret"

# HTTP timeout (seconds) for cross-instance calls
_HTTP_TIMEOUT = 15.0

# Acceptable clock skew for HMAC timestamp validation (seconds)
_TIMESTAMP_TOLERANCE = 300  # ±5 minutes


# Setting table helpers

def _read_setting(session: Session, key: str, default: str = "") -> str:
    row = session.get(Setting, key)
    return row.value if row else default


def _write_setting(session: Session, key: str, value: str) -> None:
    row = session.get(Setting, key)
    if row is None:
        row = Setting(name=key, value=value)
    else:
        row.value = value
    session.add(row)


# HMAC signing and verification

def _compute_signature(secret: str, timestamp: str, app_url: str) -> str:
    """
    Compute HMAC-SHA256 signature for a federation request.

    Message format: "{timestamp}:{app_url}"
    The secret is never transmitted; only the signature is sent.
    """
    message = f"{timestamp}:{app_url}".encode()
    return hmac.new(secret.encode(), message, hashlib.sha256).hexdigest()


def verify_federation_request(
    session: Session,
    timestamp_str: str | None,
    signature: str | None,
    app_url: str,
) -> bool:
    """
    Verify an incoming federation request (POST /network-nodes).

    Rules:
    - If no federation_secret is configured on this HOST, log a warning
      and allow the request (graceful degradation for fresh installs).
    - If a secret IS configured, both timestamp and signature headers are
      required and must be valid.
    - Timestamp must be within ±5 minutes of server time (anti-replay).
    - Signature must match HMAC-SHA256(secret, "{timestamp}:{app_url}").
    """
    secret = _read_setting(session, _KEY_FEDERATION_SECRET)

    if not secret:
        logger.warning(
            "network_federation_secret is not configured – "
            "registration from %s accepted without signature verification. "
            "Set a federation secret to enforce request signing.",
            app_url,
        )
        return True

    if not timestamp_str or not signature:
        logger.warning(
            "Federation request from %s rejected: missing signature headers.",
            app_url,
        )
        return False

    # Validate timestamp (anti-replay)
    try:
        timestamp = int(timestamp_str)
    except ValueError:
        return False

    if abs(int(time.time()) - timestamp) > _TIMESTAMP_TOLERANCE:
        logger.warning(
            "Federation request from %s rejected: timestamp %s is outside "
            "the ±%d second tolerance window.",
            app_url,
            timestamp_str,
            _TIMESTAMP_TOLERANCE,
        )
        return False

    # Constant-time comparison to prevent timing attacks
    expected = _compute_signature(secret, timestamp_str, app_url)
    return hmac.compare_digest(expected, signature)


def generate_federation_secret() -> str:
    """Generate a cryptographically secure random federation secret."""
    return secrets.token_hex(32)  # 256-bit secret, hex-encoded


def rotate_federation_secret(session: Session) -> NetworkSettings:
    """Generate and store a federation secret without initializing a local node."""
    _write_setting(session, _KEY_FEDERATION_SECRET, generate_federation_secret())
    session.commit()
    return get_network_settings(session)


# Federation settings

def _deployment_settings(session: Session, local: NetworkNode | None) -> NetworkSettings:
    host = _read_setting(session, _KEY_HOST_URL)
    # A hub can refer to itself by its previous URL. Keep it a hub after a move.
    if local and local.app_url != settings.public_origin and host.rstrip("/") == local.app_url.rstrip("/"):
        host = ""
    return NetworkSettings(
        server_name=local.name if local else "",
        app_url=settings.public_origin,
        host_url=host,
        latitude=local.latitude if local else None,
        longitude=local.longitude if local else None,
        shared=local.shared if local else False,
        federation_secret=_read_setting(session, _KEY_FEDERATION_SECRET),
    )


def get_network_settings(session: Session) -> NetworkSettings:
    return _deployment_settings(session, network_repository.get_local_node(session))


def update_network_settings(
    session: Session, data: NetworkSettingsUpdate
) -> NetworkSettingsSaveResponse:
    local = network_repository.get_local_node(session, for_update=True)
    current = _deployment_settings(session, local)
    changes = data.model_dump(exclude_unset=True)
    if changes.get("shared") is None:
        changes.pop("shared", None)
    for key in ("host_url", "federation_secret"):
        if key in changes:
            changes[key] = changes[key] or ""
    if not (changes.get("server_name", current.server_name) or "").strip():
        raise HTTPException(status_code=422, detail="Server name is required")

    cfg = current.model_copy(update=changes)
    if cfg.shared and (cfg.latitude is None or cfg.longitude is None):
        raise HTTPException(
            status_code=422,
            detail="latitude and longitude are required when the local node is public",
        )

    result = _sync_node(session, local, current, cfg)
    if not result.ok:
        registration = FederationRegistrationStatus(status="failed", error=result.message)
    elif _is_child_node(cfg):
        registration = FederationRegistrationStatus(status="succeeded")
    else:
        registration = FederationRegistrationStatus(status="skipped")
    return NetworkSettingsSaveResponse(**cfg.model_dump(), registration=registration)


# Local statistics

def get_local_stats(session: Session) -> NodeStats:
    """
    Compute real-time aggregate counts for the local instance.
    These numbers are instance-wide (not filtered by permission).
    """
    users = session.scalar(select(func.count(User.user_id))) or 0
    projects = session.scalar(select(func.count(Project.project_id))) or 0
    collections = session.scalar(select(func.count(Collection.collection_id))) or 0
    audios = session.scalar(
        select(func.count(Media.media_id)).where(Media.media_type == "audio")
    ) or 0
    photos = session.scalar(
        select(func.count(Media.media_id)).where(Media.media_type == "photo")
    ) or 0
    videos = session.scalar(
        select(func.count(Media.media_id)).where(Media.media_type == "video")
    ) or 0
    annotations = session.scalar(select(func.count(Annotation.annotation_id))) or 0
    sites = session.scalar(select(func.count(Site.site_id))) or 0

    return NodeStats(
        users=users,
        projects=projects,
        collections=collections,
        audios=audios,
        photos=photos,
        videos=videos,
        annotations=annotations,
        sites=sites,
    )


# Public node list

def _node_to_public(
    node: NetworkNode, local_stats: NodeStats | None
) -> NetworkNodePublic:
    """Convert a NetworkNode ORM object to a public response schema."""
    stats = (
        local_stats
        if node.is_local and local_stats is not None
        else NodeStats(
            users=node.stat_users,
            projects=node.stat_projects,
            collections=node.stat_collections,
            audios=node.stat_audios,
            photos=node.stat_photos,
            videos=node.stat_videos,
            annotations=node.stat_annotations,
            sites=node.stat_sites,
        )
    )
    return NetworkNodePublic(
        id=node.node_id,
        name=node.name,
        app_url=node.app_url,
        latitude=node.latitude,
        longitude=node.longitude,
        is_local=node.is_local,
        shared=node.shared,
        stats=stats,
        last_synced_at=node.last_synced_at,
    )


def get_public_nodes(session: Session) -> list[NetworkNodePublic]:
    """
    Return discoverable nodes as response objects.
    The shared flag is the single source of truth for public visibility.
    """
    local_stats = get_local_stats(session)
    nodes = network_repository.get_public_nodes(session)
    return [_node_to_public(n, local_stats if n.is_local else None) for n in nodes]


# HOST role: receive child node registration

def handle_registration(
    session: Session, registration: NodeRegistration
) -> list[NetworkNodePublic]:
    """
    Called when this instance acts as HOST.
    Upserts the registering node and returns the current public node list.
    Hidden child nodes are retained locally with shared=false.
    """

    local = network_repository.get_local_node(session)
    if registration.app_url.rstrip("/") in {
        settings.public_origin, local.app_url.rstrip("/") if local else "",
    }:
        raise HTTPException(status_code=409, detail="This address belongs to the hub")
    stats = registration.stats or NodeStats()
    network_repository.upsert(
        session,
        app_url=registration.app_url,
        name=registration.name,
        latitude=registration.latitude,
        longitude=registration.longitude,
        is_local=False,
        shared=registration.shared,
        stats=stats,
    )
    session.commit()
    return get_public_nodes(session)


def _is_child_node(cfg: NetworkSettings) -> bool:
    """Return True when this instance is configured to report to a separate hub."""
    return bool(
        cfg.host_url
        and cfg.app_url
        and cfg.host_url.rstrip("/") != cfg.app_url.rstrip("/")
    )


def _extract_http_error_detail(response: httpx.Response) -> str:
    """Extract a readable error detail from an unsuccessful HTTP response."""
    try:
        payload = response.json()
    except ValueError:
        payload = None

    if isinstance(payload, dict):
        detail = payload.get("detail")
        if isinstance(detail, str) and detail.strip():
            return detail.strip()
        if isinstance(detail, list) and detail:
            parts = [
                str(item.get("msg")) if isinstance(item, dict) and item.get("msg") else str(item)
                for item in detail
            ]
            joined = "; ".join(parts).strip()
            if joined:
                return joined
        elif detail is not None:
            text = str(detail).strip()
            if text:
                return text

        msg = payload.get("message")
        if isinstance(msg, str) and msg.strip():
            return msg.strip()

    reason = (response.reason_phrase or "").strip()
    return reason or f"HTTP {response.status_code}"


def _format_hub_request_error(action: str, url: str, exc: Exception) -> str:
    """Format a user-visible diagnostic message for hub HTTP failures."""
    if isinstance(exc, httpx.HTTPStatusError):
        status = exc.response.status_code
        detail = _extract_http_error_detail(exc.response)
        if status == 401:
            return (
                f"Hub rejected {action} (HTTP 401): {detail}. "
                "Verify that both instances use the same federation secret and synchronized clocks."
            )
        return f"Hub rejected {action} (HTTP {status}): {detail}"
    if isinstance(exc, httpx.TimeoutException):
        return f"Hub unreachable at {url}: request timed out after {int(_HTTP_TIMEOUT)}s"
    return f"Hub unreachable at {url}: {exc}"


def _apply_synced_nodes(
    session: Session,
    cfg: NetworkSettings,
    url: str,
    response: httpx.Response,
) -> SyncResult:
    """Parse a hub node list response and refresh local remote node cache."""
    try:
        payload = response.json()
    except ValueError as exc:
        error_msg = f"Invalid response from hub at {url}: {exc}"
        logger.warning("%s", error_msg)
        return SyncResult(synced=0, message=error_msg, ok=False)

    # Expect {"code": 0, "data": [...]} or a plain list
    node_list = payload.get("data", payload) if isinstance(payload, dict) else payload
    if (isinstance(payload, dict) and payload.get("code", 0) != 0) or not isinstance(node_list, list):
        error_msg = f"Invalid response from hub at {url}: expected a node list"
        logger.warning("%s", error_msg)
        return SyncResult(synced=0, message=error_msg, ok=False)

    nodes = [NodeRegistration.model_validate(item) for item in node_list]
    peers = [node for node in nodes if node.app_url.rstrip("/") != cfg.app_url.rstrip("/")]
    network_repository.delete_remote_nodes(session)
    for peer in peers:
        network_repository.upsert(
            session,
            app_url=peer.app_url,
            name=peer.name,
            latitude=peer.latitude,
            longitude=peer.longitude,
            is_local=False,
            shared=peer.shared,
            stats=peer.stats or NodeStats(),
        )

    return SyncResult(synced=len(peers), message="ok", ok=True)


# Child role: sync from HOST

def sync_from_host(session: Session, *, hide_previous: bool = True) -> SyncResult:
    local = network_repository.get_local_node(session, for_update=True)
    if local is None:
        return SyncResult(synced=0, message="Local node is not configured")
    cfg = _deployment_settings(session, local)
    if local.app_url == cfg.app_url and not _is_child_node(cfg):
        return SyncResult(synced=0, message="host node – sync not needed")
    return _sync_node(session, local, cfg, hide_previous=hide_previous)


def _registration_url(cfg: NetworkSettings) -> str:
    return cfg.host_url.rstrip("/") + "/api/v1/network-nodes"


def _post_registration(cfg: NetworkSettings, stats: NodeStats) -> httpx.Response:
    payload = NodeRegistration(
        app_url=cfg.app_url,
        name=cfg.server_name or cfg.app_url,
        latitude=cfg.latitude,
        longitude=cfg.longitude,
        stats=stats,
        shared=cfg.shared,
    ).model_dump()

    # Build HMAC signature headers
    headers: dict[str, str] = {}
    if cfg.federation_secret:
        timestamp_str = str(int(time.time()))
        signature = _compute_signature(cfg.federation_secret, timestamp_str, cfg.app_url)
        headers["X-Federation-Timestamp"] = timestamp_str
        headers["X-Federation-Signature"] = signature

    return httpx.post(
        _registration_url(cfg),
        json=payload,
        headers=headers,
        timeout=_HTTP_TIMEOUT,
    )


def register_to_host(
    session: Session,
    cfg: NetworkSettings,
    *,
    stats: NodeStats | None = None,
    refresh_on_rejection: bool = False,
) -> SyncResult:
    if not _is_child_node(cfg):
        return SyncResult(synced=0, message="not a child node", ok=True)

    url = _registration_url(cfg)
    try:
        response = _post_registration(cfg, stats or get_local_stats(session))
        response.raise_for_status()
    except Exception as exc:  # noqa: BLE001
        error_msg = _format_hub_request_error("registration", url, exc)
        logger.warning("Failed to register with HOST at %s: %s", url, error_msg)
        # Public maps remain available during federation secret rotation.
        if not (
            refresh_on_rejection
            and isinstance(exc, httpx.HTTPStatusError)
            and exc.response.status_code == 401
        ):
            return SyncResult(synced=0, message=error_msg, ok=False)
        try:
            response = httpx.get(url, timeout=_HTTP_TIMEOUT)
            response.raise_for_status()
        except httpx.HTTPError:
            return SyncResult(synced=0, message=error_msg, ok=False)
    else:
        error_msg = None

    try:
        with session.begin_nested():
            result = _apply_synced_nodes(session, cfg, url, response)
    except (ValueError, DataError, IntegrityError):
        logger.exception("Invalid node list from %s", url)
        return SyncResult(synced=0, message=f"Invalid response from hub at {url}", ok=False)
    if error_msg:
        return SyncResult(synced=result.synced, message=error_msg, ok=False)
    return result


def _sync_node(
    session: Session,
    local: NetworkNode | None,
    current: NetworkSettings,
    updated: NetworkSettings | None = None,
    *,
    hide_previous: bool = True,
) -> SyncResult:
    """Serialize saves and worker syncs while switching the local address."""
    cfg = updated or current
    stats = get_local_stats(session)
    target = cfg.app_url
    if hide_previous and local and local.app_url != target and _is_child_node(current):
        same_hub = current.host_url.rstrip("/") == cfg.host_url.rstrip("/")
        previous = current.model_copy(
            update={
                "app_url": local.app_url,
                "shared": False,
                "federation_secret": cfg.federation_secret if same_hub else current.federation_secret,
            }
        )
        # This one-off request must never affect the map, user feedback or future syncs.
        with suppress(Exception):
            _post_registration(previous, stats)

    if local and local.app_url != target:
        network_repository.move_local_node(session, local, target)
    if cfg.host_url != _read_setting(session, _KEY_HOST_URL):
        _write_setting(session, _KEY_HOST_URL, cfg.host_url)
    if cfg.federation_secret != current.federation_secret:
        _write_setting(session, _KEY_FEDERATION_SECRET, cfg.federation_secret)
    network_repository.upsert(
        session,
        app_url=target,
        name=cfg.server_name,
        latitude=cfg.latitude,
        longitude=cfg.longitude,
        is_local=True,
        shared=cfg.shared,
        stats=stats,
    )
    if _is_child_node(cfg):
        result = register_to_host(session, cfg, stats=stats, refresh_on_rejection=updated is None)
    else:
        result = SyncResult(synced=0, message="host node – sync not needed")
    session.commit()
    return result


def delete_node(session: Session, node_id: int) -> None:
    """Delete a network node by ID. Raises HTTPException for not-found or local node."""
    node = network_repository.get_by_id(session, node_id)
    if node is None:
        raise HTTPException(status_code=404, detail="Node not found")
    if node.is_local:
        raise HTTPException(status_code=400, detail="Cannot delete the local node")
    network_repository.delete_by_id(session, node_id)
