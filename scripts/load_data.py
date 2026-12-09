"""Load the coffee health CSV into PostgreSQL."""

import argparse
import sys
from pathlib import Path

from pydantic import ValidationError
from pydantic_settings import SettingsError


def main() -> int:
    from scripts.coffee_loader.postgres import load_csv
    from scripts.coffee_loader.records import LoadError

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("csv_path", type=Path)
    args = parser.parse_args()
    try:
        from app.config import settings
    except (SettingsError, ValidationError, OSError):
        print("Load failed: could not read the database configuration", file=sys.stderr)
        return 1
    try:
        summary = load_csv(args.csv_path, settings.database_url)
    except LoadError as error:
        print(f"Load failed: {error}", file=sys.stderr)
        return 1
    print(
        f"Read: {summary.read} | Inserted: {summary.inserted} | Rejected: {summary.rejected} | "
        f"Duplicated: {summary.duplicated} | Rows that needed cleaning: {summary.cleaned}"
    )
    return 0


if __name__ == "__main__":
    if not __package__:
        # The direct script command starts with scripts/ on the Python import path.
        sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
    raise SystemExit(main())
