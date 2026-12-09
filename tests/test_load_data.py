import csv
from decimal import Decimal
from io import StringIO
from pathlib import Path

import pytest

from scripts.coffee_loader.csv_reader import read_records
from scripts.coffee_loader.postgres import LoadSummary, write_records
from scripts.coffee_loader.records import LoadError, Record, Rejection
from scripts.coffee_loader.validation import CSV_COLUMNS
from tests.loader_helpers import read_single_row, valid_fields


def test_decimal_requires_valid_digit_separators_before_conversion() -> None:
    invalid = ",".join(valid_fields(ID="09", Coffee_Intake="_1_.__5_"))
    valid = ",".join(valid_fields(ID="+9", Coffee_Intake="+1_2.3_4e-1"))
    source = StringIO(f"{','.join(CSV_COLUMNS)}\n{invalid}\n{valid}\n")
    rejected, accepted = read_records(source)
    assert rejected == Rejection(2, "Coffee_Intake must be a decimal")
    assert isinstance(accepted, Record)
    assert accepted.person_id == 9
    assert accepted.fields[3] == Decimal("1.234")
    assert accepted.cleaned is False
    assert write_records(
        iter([rejected, accepted]), lambda rows: {row.person_id for row in rows}, 500
    ) == LoadSummary(read=2, inserted=1, rejected=1)


def test_large_csv_fields_are_validated_and_a_malformed_record_can_be_skipped() -> None:
    long_age = " " * 131_073 + "30"
    padded = ",".join(valid_fields(ID="1", Age=long_age))
    unknown = ",".join(valid_fields(ID="2", Gender="M" * 131_073))
    malformed = ",".join((*valid_fields(ID="3", Age=long_age)[:-1], '"0"extra'))
    valid = ",".join(valid_fields(ID="4"))
    source = StringIO(f"{','.join(CSV_COLUMNS)}\n{padded}\n{unknown}\n{malformed}\n{valid}\n")
    old_limit = csv.field_size_limit(131_072)
    try:
        cleaned, rejected, malformed_row, last = read_records(source)
        assert csv.field_size_limit() == 131_072
    finally:
        csv.field_size_limit(old_limit)
    assert isinstance(cleaned, Record)
    assert (cleaned.line, cleaned.person_id, cleaned.fields[0], cleaned.cleaned) == (2, 1, 30, True)
    assert rejected == Rejection(3, "Gender has an unknown category")
    assert isinstance(malformed_row, Rejection)
    assert malformed_row.line == 4
    assert malformed_row.reason.startswith("CSV syntax error")
    assert isinstance(last, Record)
    assert (last.line, last.person_id) == (5, 4)


def test_multiple_changes_on_a_valid_row_count_as_one_cleaned_row() -> None:
    row = read_single_row(
        Gender=" female ",
        Country=" South  Korea ",
        Sleep_Quality="gOOd",
        Stress_Level="LOW",
        Health_Issues="none",
        Occupation="OFFICE",
        Smoking="YES",
    )
    assert isinstance(row, Record)
    assert row.fields[1:3] == ("Female", "South  Korea")
    assert row.fields[6] == "Good"
    assert row.fields[9] == "Low"
    assert row.fields[11:14] == ("None", "Office", True)
    assert write_records(iter([row]), lambda rows: {r.person_id for r in rows}, 500) == LoadSummary(
        read=1, inserted=1, cleaned=1
    )


def test_bom_named_header_quoted_fields_and_physical_line_numbers(tmp_path: Path) -> None:
    path = tmp_path / "records.csv"
    order = list(reversed(CSV_COLUMNS))
    first = valid_fields(ID="1", Country='Norway, "North"\nSouth')
    last = valid_fields(ID="2", Country="Germany")
    with path.open("w", encoding="utf-8-sig", newline="") as target:
        writer = csv.writer(target)
        writer.writerow(order)
        writer.writerow(reversed(first))
        writer.writerow([])
        writer.writerow(["   "])
        writer.writerow(reversed(last))
    with path.open(encoding="utf-8-sig", newline="") as source:
        rows = list(read_records(source))
    assert len(rows) == 3
    assert isinstance(rows[0], Record)
    assert rows[0].line == 2
    assert rows[0].person_id == 1
    assert rows[0].fields[2] == 'Norway, "North"\nSouth'
    assert rows[1] == Rejection(5, "expected 16 fields, found 1")
    assert isinstance(rows[2], Record)
    assert rows[2].line == 6
    assert rows[2].person_id == 2


@pytest.mark.parametrize(
    ("header", "message"),
    [
        ("", "Missing CSV header"),
        ("\n", "Missing CSV header"),
        (",".join(CSV_COLUMNS[:-1]), "Invalid CSV header"),
        (",".join((*CSV_COLUMNS[:-1], "ID")), "Invalid CSV header"),
        (",".join((*CSV_COLUMNS[:-1], "Alcohol")), "Invalid CSV header"),
        (",".join((*CSV_COLUMNS, "Extra")), "Invalid CSV header"),
        ('"ID"x,Age', "Invalid CSV header"),
    ],
)
def test_invalid_headers_stop_loading(header: str, message: str) -> None:
    with pytest.raises(LoadError, match=message):
        read_records(StringIO(header))


def test_recoverable_csv_error_counts_as_rejected_and_leaves_id_eligible(
    capsys: pytest.CaptureFixture[str],
) -> None:
    malformed = ",".join((*valid_fields(ID="09")[:-1], '"0"extra'))
    invalid = ",".join(valid_fields(ID="9", Age="17"))
    valid = ",".join(valid_fields(ID="+9"))
    source = StringIO(f"{','.join(CSV_COLUMNS)}\n{malformed}\n{invalid}\n{valid}\n")
    summary = write_records(read_records(source), lambda rows: {r.person_id for r in rows}, 500)
    assert summary == LoadSummary(read=3, inserted=1, rejected=2)
    diagnostics = capsys.readouterr().err
    assert "Rejected line 2: CSV syntax error" in diagnostics
    assert "Rejected line 3: Age must be between 18 and 125" in diagnostics


@pytest.mark.parametrize(
    "malformed",
    [
        '9,30,,"unclosed\n',
        '9,30,"Male"extra,"opens a later field\ncontinued text",2,,,,,,,,,,,\n',
    ],
)
def test_stops_on_csv_errors_without_a_known_record_boundary(malformed: str) -> None:
    source = StringIO(f"{','.join(CSV_COLUMNS)}\n{malformed}")
    with pytest.raises(LoadError, match="CSV error at line 2; record boundary unknown"):
        list(read_records(source))
