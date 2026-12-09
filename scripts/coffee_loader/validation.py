"""Validate dataset fields and normalize their values for PostgreSQL."""

import re
from decimal import Decimal, InvalidOperation
from unicodedata import decimal as digit_value

from .records import FieldValue, Record

CSV_COLUMNS = (
    "ID",
    "Age",
    "Gender",
    "Country",
    "Coffee_Intake",
    "Caffeine_mg",
    "Sleep_Hours",
    "Sleep_Quality",
    "BMI",
    "Heart_Rate",
    "Stress_Level",
    "Physical_Activity_Hours",
    "Health_Issues",
    "Occupation",
    "Smoking",
    "Alcohol_Consumption",
)
REQUIRED_FIELDS = {"ID", "Age", "Coffee_Intake"}
INTEGER_BOUNDS = {"ID": (-(2**31), 2**31 - 1), "Age": (18, 125), "Heart_Rate": (1, 250)}
DECIMAL_MAXIMUMS = {
    "Coffee_Intake": 30,
    "Caffeine_mg": 5000,
    "Sleep_Hours": 24,
    "BMI": 150,
    "Physical_Activity_Hours": 168,
}
FIXED_CATEGORIES = {
    "Gender": ("Male", "Female", "Other"),
    "Sleep_Quality": ("Poor", "Fair", "Good", "Excellent"),
    "Stress_Level": ("Low", "Medium", "High"),
    "Health_Issues": ("None", "Mild", "Moderate", "Severe"),
    "Occupation": ("Office", "Healthcare", "Service", "Student", "Other"),
}
BOOLEAN_FIELDS = {"Smoking", "Alcohol_Consumption"}
BOOLEAN_VALUES = {
    "1": True,
    "true": True,
    "yes": True,
    "y": True,
    "0": False,
    "false": False,
    "no": False,
    "n": False,
}
# Allow an underscore only between digits, as in Python integer literals.
DIGITS = r"\d++(?:_\d++)*+"
INTEGER_TEXT = re.compile(rf"[+-]?{DIGITS}")
DECIMAL_TEXT = re.compile(
    rf"[+-]?(?:{DIGITS}(?:\.(?:{DIGITS})?)?|\.{DIGITS})(?:[eE][+-]?{DIGITS})?"
)
POSTGRES_NUMERIC_MAX_SCALE = 16_383
# At four UTF-8 bytes per code point, this stays within the B-tree key size limit.
COUNTRY_MAX_LENGTH = 255


class InvalidField(ValueError):
    """An input field that prevents its record from loading."""


def parse_integer(name: str, value: str) -> int:
    if not INTEGER_TEXT.fullmatch(value):
        raise InvalidField(f"{name} must be an integer")
    minimum, maximum = INTEGER_BOUNDS[name]
    range_error = f"{name} must be between {minimum} and {maximum}"

    # Remove zero padding and check the width before calling int() so even
    # enormous inputs require only a small integer conversion.
    digits = value.lstrip("+-").replace("_", "")
    first_significant = 0
    while first_significant < len(digits) and digit_value(digits[first_significant]) == 0:
        first_significant += 1
    max_digits = len(str(max(abs(minimum), maximum)))
    if len(digits) - first_significant > max_digits:
        raise InvalidField(range_error)
    number = int(digits[first_significant:] or "0")
    if value.startswith("-"):
        number = -number
    if not minimum <= number <= maximum:
        raise InvalidField(range_error)
    return number


def parse_decimal(name: str, value: str) -> Decimal:
    if not DECIMAL_TEXT.fullmatch(value):
        raise InvalidField(f"{name} must be a decimal")
    try:
        number = Decimal(value)
    except InvalidOperation as error:
        raise InvalidField(f"{name} must be a decimal") from error
    if not number.is_finite():
        raise InvalidField(f"{name} must be finite")
    maximum = DECIMAL_MAXIMUMS[name]
    if not 0 <= number <= maximum or (name == "BMI" and number == 0):
        lower_bound = "greater than zero" if name == "BMI" else "at least zero"
        raise InvalidField(f"{name} must be {lower_bound} and at most {maximum}")

    # The measurement bounds already fit the integer part of PostgreSQL numeric.
    # Dropping excess trailing zeros allows exact values at PostgreSQL's scale limit.
    if number.is_zero():
        return Decimal(0)
    sign, digits, exponent = number.as_tuple()
    assert isinstance(exponent, int)
    excess_scale = -exponent - POSTGRES_NUMERIC_MAX_SCALE
    if excess_scale > 0:
        if any(digits[-excess_scale:]):
            raise InvalidField(f"{name} exceeds PostgreSQL numeric precision after the decimal")
        number = Decimal((sign, digits[:-excess_scale], -POSTGRES_NUMERIC_MAX_SCALE))
    return number


def parse_field(name: str, value: str) -> FieldValue:
    if not value:
        if name in REQUIRED_FIELDS:
            raise InvalidField(f"{name} is required")
        return None
    if name in INTEGER_BOUNDS:
        return parse_integer(name, value)
    if name in DECIMAL_MAXIMUMS:
        return parse_decimal(name, value)
    if name in BOOLEAN_FIELDS:
        try:
            return BOOLEAN_VALUES[value.casefold()]
        except KeyError as error:
            raise InvalidField(f"{name} must be a recognized boolean") from error
    if name in FIXED_CATEGORIES:
        for label in FIXED_CATEGORIES[name]:
            if value.casefold() == label.casefold():
                return label
        raise InvalidField(f"{name} has an unknown category")
    if "\x00" in value:
        raise InvalidField(f"{name} contains a NUL character, which PostgreSQL text cannot store")
    if name == "Country" and len(value) > COUNTRY_MAX_LENGTH:
        raise InvalidField(f"{name} must be at most {COUNTRY_MAX_LENGTH} characters")
    return value


def normalize_record(line: int, row: list[str], column_order: list[int]) -> Record:
    values: list[FieldValue] = []
    cleaned = False
    for name, index in zip(CSV_COLUMNS, column_order, strict=True):
        raw = row[index]
        text = raw.strip()
        value = parse_field(name, text)
        spelling_changed = isinstance(value, str) and value != text
        used_boolean_alias = isinstance(value, bool) and text not in {"0", "1"}
        cleaned |= raw != text or spelling_changed or used_boolean_alias
        values.append(value)
    person_id, *fields = values
    assert isinstance(person_id, int)
    return Record(line, person_id, tuple(fields), cleaned)
