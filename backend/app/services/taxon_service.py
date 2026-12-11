from fastapi import HTTPException
from pydantic import ValidationError
from sqlmodel import Session

from app.csv_export import CsvColumn, export_columns_csv
from app.csv_import import (
    ImportResult,
    ImportRowResult,
    effective_header_width,
    ensure_row_width,
    parse_csv,
    read_cell,
    resolve_header_positions,
)
from app.repositories.taxon_repository import RemoteTaxonLookupError, taxon_repository
from app.schemas.taxon import TaxonImportRow, TaxonListItem

_TAXON_EXPORT_COLUMNS = [
    CsvColumn("taxon_id"), CsvColumn("cached_scientific_name"),
    CsvColumn("cached_common_name"), CsvColumn("col_species_id"),
    CsvColumn("col_genus_id"), CsvColumn("col_family_id"),
    CsvColumn("col_order_id"), CsvColumn("col_class_id"),
    CsvColumn("col_species_name"), CsvColumn("col_genus_name"),
    CsvColumn("col_family_name"), CsvColumn("col_order_name"),
    CsvColumn("col_class_name"), CsvColumn("taxonomy_source"),
    CsvColumn("creation_date"), CsvColumn("last_synced"),
]


def export_taxons_csv(
    session: Session,
    filters: dict | None = None,
    order_by: str = "scientific_name",
    order_dir: str = "asc",
) -> str:
    try:
        records = taxon_repository.export_taxons(
            session=session,
            filters=filters,
            order_by=order_by,
            order_dir=order_dir,
        )
    except RemoteTaxonLookupError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    items = [TaxonListItem.model_validate(item) for item in records]
    return export_columns_csv(_TAXON_EXPORT_COLUMNS, items)


def _is_explicit_custom(row: TaxonImportRow) -> bool:
    return (row.source or "").casefold() == "custom"


def _build_custom_import_values(row: TaxonImportRow) -> dict[str, object]:
    return {
        "cached_scientific_name": row.binomial,
        "cached_common_name": row.common_name,
        "taxonomy_source": "custom",
    }


def import_taxons_csv(
    session: Session,
    text: str,
    *,
    dry_run: bool = False,
    skip_col_validation: bool = False,
) -> ImportResult:
    # CSV headers use the settings list display labels and are matched by name,
    # so an exported taxon CSV (with extra ID/Species/timestamp columns) can be
    # re-imported directly.
    field_headers = {
        "binomial": "cached_scientific_name",
        "common_name": "cached_common_name",
        "genus": "col_genus_name",
        "family": "col_family_name",
        "taxon_order": "col_order_name",
        "class": "col_class_name",
        "source": "taxonomy_source",
    }
    fields = list(field_headers.keys())
    required_fields = ("binomial", "common_name")
    template_headers = {header for header in field_headers.values()}
    ignored_headers = [
        column.header
        for column in _TAXON_EXPORT_COLUMNS
        if column.header not in template_headers
    ]
    report = ImportResult()
    try:
        parsed_rows = parse_csv(text)
    except HTTPException as exc:
        report.global_errors.append(str(exc.detail))
        return report.finalize()
    if not parsed_rows:
        report.global_errors.append("CSV file is empty")
        return report.finalize()
    header, *data_rows = parsed_rows
    try:
        width = effective_header_width(header)
        positions = resolve_header_positions(header, field_headers, required_fields, ignored_headers)
    except HTTPException as exc:
        report.global_errors.append(str(exc.detail))
        report.reject_data_rows(data_rows, str(exc.detail))
        return report.finalize()
    rows: list[tuple[int, TaxonImportRow]] = []
    for row_number, row in enumerate(data_rows, start=2):
        if not row or not any(value.strip() for value in row):
            report.rows.append(ImportRowResult(row_number=row_number, status="skipped", reason="Blank row"))
            continue
        try:
            ensure_row_width(row, row_number, width)
        except HTTPException as exc:
            report.rows.append(ImportRowResult(row_number=row_number, status="failed", reason=str(exc.detail)))
            continue
        payload = {field: read_cell(row, positions, field) for field in fields}
        try:
            rows.append((row_number, TaxonImportRow(**payload)))
            report.rows.append(ImportRowResult(row_number=row_number, status="succeeded"))
        except ValidationError as exc:
            error = exc.errors()[0]
            report.rows.append(ImportRowResult(row_number=row_number, status="failed", field=str(error["loc"][-1]), reason=str(error["msg"])))
    if report.failed:
        if not dry_run:
            report.reject_candidates()
        return report
    if not rows:
        report.committed = not dry_run
        return report.finalize()

    # Probe the remote dictionary and fetch all COL candidates once, instead of one
    # remote lookup per row. / 一次性探测远端字典并批量拉取候选，替代逐行远程查询。
    col_lookup_rows = [(row_number, row) for row_number, row in rows if not _is_explicit_custom(row)]
    candidates: dict[str, list[dict[str, object]]] = {}
    dictionary_available = False
    if col_lookup_rows:
        try:
            taxon_repository.ensure_import_dictionary()
            candidates = taxon_repository.prefetch_import_candidates(
                {row.binomial for _, row in col_lookup_rows}
            )
            dictionary_available = True
        except RemoteTaxonLookupError as exc:
            if not skip_col_validation:
                report.global_errors.append(exc.detail)
                if not dry_run:
                    report.reject_candidates()
                return report

    results = {item.row_number: item for item in report.rows}
    seen_col: set[str] = set()
    seen_custom: set[str] = set()
    pending_col: list[tuple[int, str, dict[str, object]]] = []
    pending_custom: list[tuple[int, str, dict[str, object]]] = []
    for row_number, row in rows:
        result = results[row_number]
        if _is_explicit_custom(row):
            custom_key = row.binomial.casefold()
            if custom_key in seen_custom:
                result.status, result.field, result.reason = "skipped", "binomial", "Duplicate taxon in file"
                continue
            seen_custom.add(custom_key)
            pending_custom.append((row_number, custom_key, _build_custom_import_values(row)))
            result.field = "taxonomy_source"
            result.reason = "Will be imported as custom taxon" if dry_run else "Imported as custom taxon"
            continue

        values: dict[str, object] | None = None
        if dictionary_available:
            try:
                values = taxon_repository.match_import_taxon(row, candidates)
            except RemoteTaxonLookupError as exc:
                if not skip_col_validation:
                    result.status, result.field, result.reason = "failed", "binomial", exc.detail
                    continue

        if values is not None:
            col_key = str(values["lowest_col_id"]).casefold()
            if col_key in seen_col:
                result.status, result.field, result.reason = "skipped", "binomial", "Duplicate taxon in file"
                continue
            seen_col.add(col_key)
            pending_col.append((row_number, col_key, values))
            continue

        # skip_col_validation fallback for unmatched, mismatched, ambiguous, or offline rows.
        custom_key = row.binomial.casefold()
        if custom_key in seen_custom:
            result.status, result.field, result.reason = "skipped", "binomial", "Duplicate taxon in file"
            continue
        seen_custom.add(custom_key)
        pending_custom.append((row_number, custom_key, _build_custom_import_values(row)))
        result.field = "taxonomy_source"
        result.reason = (
            "Will be imported as custom taxon (not matched in COL)"
            if dry_run
            else "Imported as custom taxon (not matched in COL)"
        )

    # Batched existence checks for both COL IDs and custom scientific names.
    existing_col = taxon_repository.get_existing_lowest_col_ids(session, {key for _, key, _ in pending_col})
    existing_custom = taxon_repository.get_existing_custom_scientific_names(
        session, {key for _, key, _ in pending_custom}
    )
    kept_by_row: dict[int, dict[str, object]] = {}
    for row_number, col_key, values in pending_col:
        if col_key in existing_col:
            results[row_number].status, results[row_number].field, results[row_number].reason = (
                "skipped",
                "binomial",
                "Taxon already exists",
            )
            continue
        kept_by_row[row_number] = values
    for row_number, custom_key, values in pending_custom:
        if custom_key in existing_custom:
            results[row_number].status, results[row_number].field, results[row_number].reason = (
                "skipped",
                "binomial",
                "Taxon already exists",
            )
            continue
        kept_by_row[row_number] = values
    kept_rows = [kept_by_row[row_number] for row_number in sorted(kept_by_row)]

    report.finalize()
    if report.failed:
        if not dry_run:
            report.reject_candidates()
        return report
    if dry_run:
        return report.finalize()
    if kept_rows:
        taxon_repository.create_imported_taxons(session, kept_rows)
    report.committed = True
    return report.finalize()
