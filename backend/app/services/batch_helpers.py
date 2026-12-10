from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import Any

from fastapi import HTTPException


def ensure_batch_updates(updates: Mapping[str, Any] | set[str]) -> None:
    """Reject empty batch update payloads before querying or checking permissions."""
    if not updates:
        raise HTTPException(
            status_code=422,
            detail="At least one field must be provided for batch update",
        )


def reject_null_fields(
    updates: Mapping[str, Any],
    non_nullable_fields: Iterable[str],
) -> None:
    """Reject explicit null values for database NOT NULL columns."""
    null_fields = [
        field for field in non_nullable_fields if field in updates and updates[field] is None
    ]
    if null_fields:
        raise HTTPException(
            status_code=422,
            detail=f"Field(s) cannot be null: {', '.join(null_fields)}",
        )


def resolve_batch_records[T](
    ids: Sequence[int],
    fetcher: Callable[[list[int]], Sequence[T]],
    id_getter: Callable[[T], int | None],
    entity_label: str,
) -> tuple[list[int], dict[int, T]]:
    """Deduplicate IDs preserving order, fetch rows in batch, and fail with 404 on missing IDs."""
    unique_ids = list(dict.fromkeys(ids))
    records = fetcher(unique_ids)
    by_id: dict[int, T] = {}
    for record in records:
        record_id = id_getter(record)
        if record_id is not None:
            by_id[record_id] = record
    missing_ids = [record_id for record_id in unique_ids if record_id not in by_id]
    if missing_ids:
        raise HTTPException(
            status_code=404,
            detail=f"{entity_label} not found: {missing_ids}",
        )
    return unique_ids, by_id


def parse_positive_int_csv(
    raw: str,
    param_name: str,
    *,
    max_items: int = 500,
) -> list[int]:
    """Parse comma-separated positive integers into deduplicated IDs."""
    tokens = [token.strip() for token in raw.split(",") if token.strip()]
    if not tokens:
        raise HTTPException(
            status_code=422,
            detail=f"{param_name} must include at least one positive integer",
        )
    parsed: list[int] = []
    for token in tokens:
        if not token.isdigit() or int(token) <= 0:
            raise HTTPException(
                status_code=422,
                detail=f"{param_name} must be a comma-separated list of positive integers",
            )
        parsed.append(int(token))
    unique = list(dict.fromkeys(parsed))
    if len(unique) > max_items:
        raise HTTPException(
            status_code=422,
            detail=f"{param_name} cannot exceed {max_items} items",
        )
    return unique
