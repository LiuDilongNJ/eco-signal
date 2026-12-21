from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
from fastapi import HTTPException
from sqlalchemy.exc import IntegrityError

from app.csv_import import ImportResult, ImportRowResult
from app.models import User
from app.services.tabular_import_service import _execute, import_tasks


@pytest.mark.parametrize(
    ("header", "error"),
    [
        ("type,assignee_id,media_name", "missing required column(s): media_id"),
        ("type,assignee_id,media_id,assignr_id", "unrecognized column 'assignr_id'"),
        ("type,assignee_id,media_id,MEDIA_ID", "duplicate column 'MEDIA_ID'"),
        ("type,assignee_id,media_id,status,Status", "duplicate column 'Status'"),
    ],
)
def test_task_import_rejects_invalid_headers(header: str, error: str) -> None:
    session = MagicMock()
    report = import_tasks(
        session, f"{header}\nmedia,7,1,2\n", User(user_id=7), 1, 2,
        can_set_assigner=False, dry_run=False,
    )
    assert error in report.global_errors[0]
    assert not report.committed
    session.commit.assert_not_called()


@pytest.mark.parametrize(
    ("row", "field"),
    [
        ("1,media,2,,7", "annotation_id"),
        ("1,media,,-1,7", "assigner_id"),
        ("1,audio,,,7", "type"),
        ("1,annotation,2,5,0", "assignee_id"),
    ],
)
def test_task_import_identifies_invalid_field(row: str, field: str) -> None:
    report = import_tasks(
        MagicMock(), f"media_id,type,annotation_id,assigner_id,assignee_id\n{row}\n",
        User(user_id=7), 1, 2, can_set_assigner=False, dry_run=True,
    )
    assert report.failed == 1
    assert report.rows[0].field == field


def _report_with_succeeded_rows(*row_numbers: int) -> ImportResult:
    return ImportResult(
        rows=[ImportRowResult(row_number=number, status="succeeded") for number in row_numbers]
    )


def test_execute_keeps_write_error_on_failing_row() -> None:
    session = MagicMock()
    report = _report_with_succeeded_rows(2, 3)
    rows = [(2, SimpleNamespace(value=1)), (3, SimpleNamespace(value=2))]

    def writer(item: SimpleNamespace) -> None:
        if item.value == 2:
            raise HTTPException(status_code=404, detail="Assignee not found")

    result = _execute(session, report, rows, writer, dry_run=False)
    by_row = {row.row_number: row for row in result.rows}

    assert result.committed is False
    assert by_row[3].status == "failed"
    assert by_row[3].reason == "Assignee not found"
    assert by_row[2].status == "failed"
    assert by_row[2].reason == "No data was written because another row failed validation"
    session.rollback.assert_called_once()
    session.commit.assert_not_called()


def test_execute_reports_constraint_violation_on_write() -> None:
    session = MagicMock()
    report = _report_with_succeeded_rows(2)

    def writer(_item: SimpleNamespace) -> None:
        raise IntegrityError("INSERT", {}, Exception("fk"))

    result = _execute(session, report, [(2, SimpleNamespace())], writer, dry_run=False)

    assert result.rows[0].status == "failed"
    assert result.rows[0].reason == "Record violates a data constraint"
    session.rollback.assert_called_once()
    session.commit.assert_not_called()
