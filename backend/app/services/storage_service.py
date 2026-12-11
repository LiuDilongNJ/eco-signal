"""Capacity reporting and pre-flight free space guards."""

import logging
import shutil
from datetime import UTC, datetime
from pathlib import Path

from fastapi import HTTPException, status

from app.core.config import settings
from app.media_paths import media_root
from app.schemas.storage import FilesystemStatus, StorageHealth, StorageStatus

logger = logging.getLogger(__name__)
WARNING_PERCENT = 80.0
CRITICAL_PERCENT = 90.0


class StorageStatusUnavailableError(RuntimeError):
    pass


def format_storage_bytes(num_bytes: int) -> str:
    """Format a byte count into a human-readable binary size string."""
    value = max(int(num_bytes), 0)
    if value < 1024:
        return f"{value} B"
    amount = float(value)
    for unit in ("KB", "MB", "GB", "TB"):
        amount /= 1024.0
        if amount < 1024.0 or unit == "TB":
            return f"{amount:.1f} {unit}" if amount >= 10 else f"{amount:.2f} {unit}"
    return f"{value} B"


def _existing_path_for_usage(path: Path) -> Path:
    """Walk up to the nearest existing directory so disk_usage works for new subpaths."""
    current = path
    while not current.exists():
        parent = current.parent
        if parent == current:
            return Path("/")
        current = parent
    return current


def reserved_free_bytes(
    total_bytes: int,
    min_free_percent: float | None = None,
    max_reserve_gb: float | None = None,
) -> int:
    """Return the byte threshold reserved from the filesystem's total capacity."""
    percent = settings.STORAGE_MIN_FREE_PERCENT if min_free_percent is None else min_free_percent
    cap_gb = settings.STORAGE_MIN_FREE_MAX_GB if max_reserve_gb is None else max_reserve_gb
    if total_bytes <= 0 or percent <= 0:
        return 0
    percent_bytes = int(total_bytes * percent / 100.0)
    if cap_gb > 0:
        return min(percent_bytes, int(cap_gb * (1024**3)))
    return percent_bytes


def estimate_offline_import_required_bytes(bundle_size_bytes: int) -> int:
    """Estimate peak media volume space needed to upload, extract, and import a bundle."""
    required = max(int(bundle_size_bytes), 0)
    if required == 0:
        return 0
    # Peak occupies uploaded chunks + merged zip (or zip + extracted payload) plus ~5% previews/metadata.
    return required * 2 + int(required * 0.05)


def ensure_available_storage(
    required_bytes: int,
    *,
    path: Path | None = None,
    operation: str = "storage operation",
    min_free_percent: float | None = None,
    max_reserve_gb: float | None = None,
) -> None:
    """Verify the target filesystem can hold required_bytes while keeping the configured reserve free."""
    target_path = _existing_path_for_usage(Path(path) if path is not None else media_root())
    try:
        usage = shutil.disk_usage(target_path)
        if usage.total <= 0 or not 0 <= usage.free <= usage.total:
            raise OSError("Invalid filesystem capacity")
    except OSError as exc:
        logger.warning(
            "Failed to verify storage capacity for %s (%s): %s",
            operation,
            target_path,
            exc,
        )
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Storage capacity could not be verified",
        ) from exc

    percent = settings.STORAGE_MIN_FREE_PERCENT if min_free_percent is None else min_free_percent
    cap_gb = settings.STORAGE_MIN_FREE_MAX_GB if max_reserve_gb is None else max_reserve_gb
    percent_bytes = int(usage.total * percent / 100.0) if percent > 0 else 0
    reserve = reserved_free_bytes(usage.total, percent, cap_gb)
    is_capped = cap_gb > 0 and reserve < percent_bytes
    required = max(int(required_bytes), 0)
    usable_free = max(usage.free - reserve, 0)

    if usage.free - required < reserve:
        logger.warning(
            "Rejected %s due to insufficient disk space at %s: required=%s free=%s reserve=%s total=%s min_free_percent=%s max_reserve_gb=%s",
            operation,
            target_path,
            required,
            usage.free,
            reserve,
            usage.total,
            percent,
            cap_gb,
        )
        if is_capped:
            if required > 0:
                detail = (
                    f"Insufficient disk space for {operation}: requires {format_storage_bytes(required)}, "
                    f"only {format_storage_bytes(usable_free)} available "
                    f"(with {format_storage_bytes(reserve)} reserved)."
                )
            else:
                detail = (
                    f"Insufficient disk space for {operation}: only {format_storage_bytes(usage.free)} free, "
                    f"below the {format_storage_bytes(reserve)} reserve."
                )
        elif required > 0:
            detail = (
                f"Insufficient disk space for {operation}: requires {format_storage_bytes(required)}, "
                f"only {format_storage_bytes(usable_free)} available "
                f"(with {percent:g}% of {format_storage_bytes(usage.total)} reserved)."
            )
        else:
            detail = (
                f"Insufficient disk space for {operation}: only {format_storage_bytes(usage.free)} free, "
                f"below the {percent:g}% reserve ({format_storage_bytes(reserve)})."
            )
        raise HTTPException(
            status_code=status.HTTP_507_INSUFFICIENT_STORAGE,
            detail=detail,
        )


def _storage_status(used_percent: float) -> StorageHealth:
    if used_percent >= CRITICAL_PERCENT:
        return "critical"
    if used_percent >= WARNING_PERCENT:
        return "warning"
    return "healthy"


def get_storage_status() -> StorageStatus:
    filesystems = []
    for scope, path in (("container_root", "/"), ("media", str(media_root()))):
        try:
            usage = shutil.disk_usage(path)
            if usage.total <= 0 or not 0 <= usage.free <= usage.total:
                raise OSError("Invalid filesystem capacity")
            used = usage.total - usage.free
            percent = used / usage.total * 100
            filesystems.append(
                FilesystemStatus(
                    scope=scope,
                    path=path,
                    available=True,
                    total_bytes=usage.total,
                    used_bytes=used,
                    free_bytes=usage.free,
                    used_percent=round(percent, 1),
                    status=_storage_status(percent),
                )
            )
        except OSError as exc:
            logger.warning(
                "Failed to read filesystem capacity for %s (%s): %s",
                scope,
                path,
                exc,
            )
            filesystems.append(
                FilesystemStatus(
                    scope=scope, path=path, available=False, status="unavailable"
                )
            )
    if not any(item.available for item in filesystems):
        logger.error("Storage status is unavailable for all monitored filesystems")
        raise StorageStatusUnavailableError("Storage status is unavailable")
    severity = {"healthy": 0, "unavailable": 1, "warning": 2, "critical": 3}
    return StorageStatus(
        checked_at=datetime.now(UTC).strftime("%Y-%m-%d %H:%M:%S"),
        status=max((item.status for item in filesystems), key=severity.__getitem__),
        filesystems=filesystems,
    )
