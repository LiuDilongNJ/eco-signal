from pathlib import Path
from types import SimpleNamespace

import pytest
from fastapi import HTTPException

from app.core.config import settings
from app.services import storage_service


def test_default_storage_min_free_percent_is_five() -> None:
    assert settings.STORAGE_MIN_FREE_PERCENT == 5.0
    assert settings.STORAGE_MIN_FREE_MAX_GB == 20.0
    assert storage_service.reserved_free_bytes(10_000) == 500


def test_ensure_available_storage_allows_exact_reserve_boundary(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "STORAGE_MIN_FREE_PERCENT", 5.0)
    usage = SimpleNamespace(total=10_000, free=2_500)
    monkeypatch.setattr(storage_service.shutil, "disk_usage", lambda _path: usage)

    storage_service.ensure_available_storage(2_000, path=tmp_path, operation="bundle import")


def test_ensure_available_storage_rejects_below_reserve_with_507(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "STORAGE_MIN_FREE_PERCENT", 5.0)
    usage = SimpleNamespace(total=10_000, free=2_499)
    monkeypatch.setattr(storage_service.shutil, "disk_usage", lambda _path: usage)

    with pytest.raises(HTTPException) as exc_info:
        storage_service.ensure_available_storage(2_000, path=tmp_path, operation="bundle import")

    assert exc_info.value.status_code == 507
    assert "Insufficient disk space for bundle import" in str(exc_info.value.detail)
    assert "5%" in str(exc_info.value.detail)


def test_ensure_available_storage_respects_custom_percent_override(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "STORAGE_MIN_FREE_PERCENT", 10.0)
    usage = SimpleNamespace(total=10_000, free=999)
    monkeypatch.setattr(storage_service.shutil, "disk_usage", lambda _path: usage)

    with pytest.raises(HTTPException) as exc_info:
        storage_service.ensure_available_storage(0, path=tmp_path, operation="file upload")

    assert exc_info.value.status_code == 507
    assert "below the 10% reserve" in str(exc_info.value.detail)

    monkeypatch.setattr(settings, "STORAGE_MIN_FREE_PERCENT", 0.0)
    storage_service.ensure_available_storage(999, path=tmp_path, operation="file upload")


def test_ensure_available_storage_walks_up_to_existing_parent(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    seen_paths: list[Path] = []
    usage = SimpleNamespace(total=10_000, free=5_000)

    def fake_disk_usage(path: Path):
        seen_paths.append(Path(path))
        return usage

    monkeypatch.setattr(storage_service.shutil, "disk_usage", fake_disk_usage)
    nested = tmp_path / "does" / "not" / "exist"

    storage_service.ensure_available_storage(100, path=nested, operation="nested write")

    assert seen_paths == [tmp_path]


def test_ensure_available_storage_raises_503_when_disk_usage_fails(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        storage_service.shutil,
        "disk_usage",
        lambda _path: (_ for _ in ()).throw(OSError("statvfs failed")),
    )

    with pytest.raises(HTTPException) as exc_info:
        storage_service.ensure_available_storage(100, path=tmp_path, operation="bundle export")

    assert exc_info.value.status_code == 503
    assert exc_info.value.detail == "Storage capacity could not be verified"


def test_reserved_free_bytes_caps_at_20gb_on_large_disks(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "STORAGE_MIN_FREE_PERCENT", 5.0)
    monkeypatch.setattr(settings, "STORAGE_MIN_FREE_MAX_GB", 20.0)
    ten_tb = 10 * 1024**4
    twenty_gb = 20 * 1024**3
    thirty_gb = 30 * 1024**3

    assert storage_service.reserved_free_bytes(ten_tb) == twenty_gb

    usage = SimpleNamespace(total=ten_tb, free=thirty_gb)
    monkeypatch.setattr(storage_service.shutil, "disk_usage", lambda _path: usage)

    # Leaving exactly 20 GB free succeeds even though 5% of 10 TB would be 512 GB.
    storage_service.ensure_available_storage(10 * 1024**3, path=tmp_path, operation="bundle export")

    with pytest.raises(HTTPException) as exc_info:
        storage_service.ensure_available_storage(11 * 1024**3, path=tmp_path, operation="bundle export")

    assert exc_info.value.status_code == 507
    assert "20.0 GB reserved" in str(exc_info.value.detail)


def test_reserved_free_bytes_supports_zero_to_disable_cap_and_custom_gb_cap(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "STORAGE_MIN_FREE_PERCENT", 5.0)
    ten_tb = 10 * 1024**4

    monkeypatch.setattr(settings, "STORAGE_MIN_FREE_MAX_GB", 0.0)
    assert storage_service.reserved_free_bytes(ten_tb) == int(ten_tb * 0.05)

    monkeypatch.setattr(settings, "STORAGE_MIN_FREE_MAX_GB", 50.0)
    assert storage_service.reserved_free_bytes(ten_tb) == 50 * 1024**3

