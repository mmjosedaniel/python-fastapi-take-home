import csv
from io import StringIO

from scripts.coffee_loader.csv_reader import read_records
from scripts.coffee_loader.records import Record, Rejection
from scripts.coffee_loader.validation import CSV_COLUMNS


def valid_fields(**overrides: str) -> list[str]:
    required = {"ID": "9", "Age": "30", "Coffee_Intake": "2"}
    return [overrides.get(name, required.get(name, "")) for name in CSV_COLUMNS]


def read_single_row(**overrides: str) -> Record | Rejection:
    source = StringIO(newline="")
    writer = csv.writer(source)
    writer.writerow(CSV_COLUMNS)
    writer.writerow(valid_fields(**overrides))
    source.seek(0)
    return next(read_records(source))
