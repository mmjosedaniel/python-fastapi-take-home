"""Read CSV records and preserve their physical start lines."""

import csv
import sys
from collections.abc import Iterator
from itertools import chain
from typing import TextIO

from .records import LoadError, Record, Rejection
from .validation import CSV_COLUMNS, InvalidField, normalize_record


def next_csv_row(reader: Iterator[list[str]]) -> list[str] | None:
    try:
        previous_limit = csv.field_size_limit(sys.maxsize)
    except OverflowError:
        # Python 3.12 on Windows takes a 32-bit C long for this setting.
        previous_limit = csv.field_size_limit(2**31 - 1)
    try:
        return next(reader, None)
    finally:
        csv.field_size_limit(previous_limit)


def has_record_boundary(physical_lines: list[str]) -> bool:
    # In permissive mode an invalid character after a closing quote can be
    # read as unquoted text. The sentinel reveals whether a later field would
    # need another physical line before the reader could finish the record.
    probe = csv.reader(chain(physical_lines, ("\n",)))
    try:
        next_csv_row(probe)
    except csv.Error:
        return False
    return probe.line_num == len(physical_lines)


def read_records(source: TextIO) -> Iterator[Record | Rejection]:
    physical_lines: list[str] = []

    def track_lines() -> Iterator[str]:
        for physical_line in source:
            physical_lines.append(physical_line)
            yield physical_line

    reader = csv.reader(track_lines(), strict=True)
    try:
        header = next_csv_row(reader)
    except csv.Error as error:
        raise LoadError(f"Invalid CSV header: {error}") from error
    if not header:
        raise LoadError("Missing CSV header")
    if sorted(header) != sorted(CSV_COLUMNS):
        raise LoadError("Invalid CSV header: expected all 16 dataset columns exactly once")
    column_order = [header.index(name) for name in CSV_COLUMNS]
    physical_lines.clear()

    def records() -> Iterator[Record | Rejection]:
        while True:
            line = reader.line_num + 1
            try:
                row = next_csv_row(reader)
            except csv.Error as error:
                if not has_record_boundary(physical_lines):
                    raise LoadError(
                        f"CSV error at line {line}; record boundary unknown: {error}"
                    ) from error
                physical_lines.clear()
                yield Rejection(line, f"CSV syntax error: {error}")
                continue
            physical_lines.clear()
            if row is None:
                return
            if not row:
                continue
            if len(row) != len(CSV_COLUMNS):
                yield Rejection(line, f"expected {len(CSV_COLUMNS)} fields, found {len(row)}")
                continue
            try:
                yield normalize_record(line, row, column_order)
            except InvalidField as error:
                yield Rejection(line, str(error))

    return records()
