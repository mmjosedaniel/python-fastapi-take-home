import csv
import string
import sys
from collections.abc import Iterator
from pathlib import Path
from random import Random
from uuid import uuid4

import psycopg
import pytest
from psycopg import sql
from psycopg.rows import TupleRow

from app.config import settings
from scripts.coffee_loader import postgres
from scripts.coffee_loader.postgres import LoadSummary
from scripts.coffee_loader.records import Record
from scripts.coffee_loader.validation import CSV_COLUMNS
from scripts.load_data import main
from tests.loader_helpers import valid_fields


@pytest.fixture
def isolated_records(monkeypatch: pytest.MonkeyPatch) -> Iterator[sql.Identifier]:
    # Copy the real constraints and indexes into an isolated schema so the
    # loader can open and close its normal connections during the tests.
    schema = f"loader_test_{uuid4().hex}"
    schema_name = sql.Identifier(schema)
    table = sql.Identifier(schema, "coffee_health_records")
    with psycopg.connect(settings.database_url) as connection:
        connection.execute(sql.SQL("CREATE SCHEMA {}").format(schema_name))
        connection.execute(
            sql.SQL("CREATE TABLE {} (LIKE public.coffee_health_records INCLUDING ALL)").format(
                table
            )
        )

    try:
        statement = postgres.INSERT.as_string().replace(
            "INSERT INTO public.coffee_health_records", f"INSERT INTO {table.as_string()}", 1
        )
        assert statement != postgres.INSERT.as_string()
        monkeypatch.setattr(postgres, "INSERT", sql.SQL(statement))
        monkeypatch.setattr(postgres, "CHUNK_SIZE", 2)
        yield table
    finally:
        with psycopg.connect(settings.database_url) as connection:
            connection.execute(sql.SQL("DROP TABLE {}").format(table))
            connection.execute(sql.SQL("DROP SCHEMA {}").format(schema_name))


def write_csv(path: Path, rows: list[list[str]]) -> None:
    with path.open("w", encoding="utf-8", newline="") as target:
        writer = csv.writer(target)
        writer.writerow(CSV_COLUMNS)
        writer.writerows(rows)


def test_first_valid_id_wins_across_chunks_and_reruns(
    isolated_records: sql.Identifier, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "duplicates.csv"
    write_csv(
        path,
        [
            valid_fields(ID="0009", Age="17"),
            valid_fields(ID="09", Age="35", Country="Sweden"),
            valid_fields(ID="+9", Age="40", Country="SWEDEN", Smoking="YES"),
            valid_fields(ID="9", Age="60", Country="Norway"),
            valid_fields(ID="10", Age="45", Country="Denmark"),
            valid_fields(ID="11", Age="31", Country="Japan"),
        ],
    )
    with psycopg.connect(settings.database_url) as connection:
        connection.execute(
            sql.SQL(
                "INSERT INTO {} (person_id, age, country, coffee_intake) VALUES (%s, %s, %s, %s)"
            ).format(isolated_records),
            (10, 78, "Finland", 4),
        )

    rejected = "Rejected line 2: Age must be between 18 and 125"
    duplicates = [
        "Duplicate line 4 (ID 9): earlier valid candidate at line 3 in this chunk",
        "Duplicate line 5 (ID 9): person_id conflict in the table",
        "Duplicate line 6 (ID 10): person_id conflict in the table",
    ]
    cases = [
        (
            LoadSummary(read=6, inserted=2, rejected=1, duplicated=3, cleaned=1),
            [rejected, *duplicates],
        ),
        (
            LoadSummary(read=6, inserted=0, rejected=1, duplicated=5, cleaned=1),
            [
                rejected,
                "Duplicate line 3 (ID 9): person_id conflict in the table",
                *duplicates,
                "Duplicate line 7 (ID 11): person_id conflict in the table",
            ],
        ),
    ]
    for summary, diagnostics in cases:
        assert postgres.load_csv(path, settings.database_url) == summary
        assert capsys.readouterr().err.splitlines() == diagnostics
        with psycopg.connect(settings.database_url) as connection:
            stored = connection.execute(
                sql.SQL(
                    "SELECT person_id, age, country, coffee_intake FROM {} ORDER BY person_id"
                ).format(isolated_records)
            ).fetchall()
        assert stored == [(9, 35, "Sweden", 2), (10, 78, "Finland", 4), (11, 31, "Japan", 2)]


def test_load_continues_after_oversized_country(
    isolated_records: sql.Identifier, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = tmp_path / "oversized_country.csv"
    boundary_country = "🌎" * 255
    # This deterministic input reproduced the B-tree index error.
    oversized = "".join(Random(12345).choices(string.ascii_letters + string.digits, k=3_000))
    write_csv(
        path,
        [
            valid_fields(ID="1", Country="Sweden"),
            valid_fields(ID="2", Country=f" {boundary_country}\t"),
            valid_fields(ID="003", Country=oversized),
            valid_fields(ID="+3", Country="Finland"),
            valid_fields(ID="4", Country="Japan"),
        ],
    )

    rejection = "Rejected line 4: Country must be at most 255 characters"
    assert postgres.load_csv(path, settings.database_url) == LoadSummary(
        read=5, inserted=4, rejected=1, duplicated=0, cleaned=1
    )
    assert capsys.readouterr().err.splitlines() == [rejection]

    assert postgres.load_csv(path, settings.database_url) == LoadSummary(
        read=5, inserted=0, rejected=1, duplicated=4, cleaned=1
    )
    assert capsys.readouterr().err.splitlines() == [
        "Duplicate line 2 (ID 1): person_id conflict in the table",
        "Duplicate line 3 (ID 2): person_id conflict in the table",
        rejection,
        "Duplicate line 5 (ID 3): person_id conflict in the table",
        "Duplicate line 6 (ID 4): person_id conflict in the table",
    ]
    with psycopg.connect(settings.database_url) as connection:
        stored = connection.execute(
            sql.SQL("SELECT person_id, country FROM {} ORDER BY person_id").format(isolated_records)
        ).fetchall()
    assert stored == [(1, "Sweden"), (2, boundary_country), (3, "Finland"), (4, "Japan")]


def test_fatal_csv_rolls_back_a_successfully_written_chunk(
    isolated_records: sql.Identifier,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    path = tmp_path / "unclosed_quote.csv"
    write_csv(path, [valid_fields(ID="1"), valid_fields(ID="2")])
    with path.open("a", encoding="utf-8", newline="") as target:
        target.write('3,30,,"unclosed\n')

    insert_records = postgres.insert_records
    returned_ids: set[int] = set()

    def observe_insert(connection: psycopg.Connection[TupleRow], records: list[Record]) -> set[int]:
        inserted_ids = insert_records(connection, records)
        returned_ids.update(inserted_ids)
        return inserted_ids

    monkeypatch.setattr(postgres, "insert_records", observe_insert)
    monkeypatch.setattr(sys, "argv", ["scripts/load_data.py", str(path)])
    assert main() == 1
    assert returned_ids == {1, 2}
    captured = capsys.readouterr()
    assert captured.out == ""
    assert (
        captured.err
        == "Load failed: CSV error at line 4; record boundary unknown: unexpected end of data\n"
    )
    with psycopg.connect(settings.database_url) as connection:
        stored = connection.execute(sql.SQL("SELECT count(*) FROM {}").format(isolated_records))
        assert stored.fetchone() == (0,)
