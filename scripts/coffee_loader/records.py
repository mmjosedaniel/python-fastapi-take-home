"""Records and errors passed between loader stages."""

from dataclasses import dataclass
from decimal import Decimal

type FieldValue = int | Decimal | str | bool | None


class LoadError(ValueError):
    """A failure that prevents a complete load."""


@dataclass(frozen=True)
class Record:
    line: int
    person_id: int
    fields: tuple[FieldValue, ...]
    cleaned: bool


@dataclass(frozen=True)
class Rejection:
    line: int
    reason: str
