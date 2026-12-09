"""Load validated rows in chunks and account for inserts and duplicates."""

import sys
from collections.abc import Callable, Iterator
from dataclasses import dataclass
from functools import partial
from pathlib import Path

import psycopg
from psycopg import sql
from psycopg.rows import TupleRow

from .csv_reader import read_records
from .records import LoadError, Record, Rejection
from .validation import CSV_COLUMNS

CHUNK_SIZE = 500
INSERT = sql.SQL("""
    INSERT INTO public.coffee_health_records (
        person_id, age, gender, country, coffee_intake, caffeine_mg, sleep_hours,
        sleep_quality, bmi, heart_rate, stress_level, physical_activity_hours,
        health_issues, occupation, smoking, alcohol_consumption
    ) VALUES {}
    ON CONFLICT (person_id) DO NOTHING
    RETURNING person_id
""")
ROW_PLACEHOLDERS = sql.SQL("({})").format(
    sql.SQL(", ").join(sql.Placeholder() for _ in CSV_COLUMNS)
)


@dataclass
class LoadSummary:
    read: int = 0
    inserted: int = 0
    rejected: int = 0
    duplicated: int = 0
    cleaned: int = 0


def insert_records(connection: psycopg.Connection[TupleRow], rows: list[Record]) -> set[int]:
    statement = INSERT.format(sql.SQL(", ").join([ROW_PLACEHOLDERS] * len(rows)))
    parameters = [field for row in rows for field in (row.person_id, *row.fields)]
    with connection.cursor() as cursor:
        cursor.execute(statement, parameters)
        return {person_id for (person_id,) in cursor}


def write_chunk(
    chunk: list[Record],
    insert: Callable[[list[Record]], set[int]],
    summary: LoadSummary,
) -> None:
    candidates: dict[int, Record] = {}
    for row in chunk:
        candidates.setdefault(row.person_id, row)
    inserted = insert(list(candidates.values()))
    summary.inserted += len(inserted)
    for row in chunk:
        candidate = candidates[row.person_id]
        if row is not candidate:
            reason = f"earlier valid candidate at line {candidate.line} in this chunk"
        elif row.person_id not in inserted:
            reason = "person_id conflict in the table"
        else:
            continue
        summary.duplicated += 1
        print(f"Duplicate line {row.line} (ID {row.person_id}): {reason}", file=sys.stderr)


def write_records(
    records: Iterator[Record | Rejection],
    insert: Callable[[list[Record]], set[int]],
    chunk_size: int,
) -> LoadSummary:
    summary = LoadSummary()
    chunk: list[Record] = []
    for record in records:
        summary.read += 1
        if isinstance(record, Rejection):
            summary.rejected += 1
            print(f"Rejected line {record.line}: {record.reason}", file=sys.stderr)
            continue
        summary.cleaned += record.cleaned
        chunk.append(record)
        if len(chunk) == chunk_size:
            write_chunk(chunk, insert, summary)
            chunk.clear()
    if chunk:
        write_chunk(chunk, insert, summary)
    return summary


def load_csv(csv_path: Path, database_url: str) -> LoadSummary:
    committing = False
    try:
        with csv_path.open(encoding="utf-8-sig", newline="") as source:
            records = read_records(source)
            with psycopg.connect(database_url) as connection:
                summary = write_records(records, partial(insert_records, connection), CHUNK_SIZE)
                committing = True
            return summary
    except UnicodeDecodeError as error:
        raise LoadError("CSV input is not valid UTF-8") from error
    except OSError as error:
        raise LoadError(
            f"Could not read CSV input ({error.strerror or type(error).__name__})"
        ) from error
    except psycopg.Error as error:
        # Connection diagnostics can include configuration or server-provided values.
        detail = f" (SQLSTATE {error.sqlstate})" if error.sqlstate else ""
        if committing:
            raise LoadError(
                f"PostgreSQL commit failed{detail}; outcome may be uncertain"
            ) from error
        raise LoadError(f"PostgreSQL load failed{detail} ({type(error).__name__})") from error
