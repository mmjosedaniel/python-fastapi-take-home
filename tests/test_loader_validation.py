from decimal import Decimal

import pytest

from scripts.coffee_loader.records import Record, Rejection
from scripts.coffee_loader.validation import POSTGRES_NUMERIC_MAX_SCALE
from tests.loader_helpers import read_single_row


@pytest.mark.parametrize(
    ("fields", "person_id", "age", "coffee", "caffeine", "sleep", "bmi", "heart_rate", "activity"),
    [
        (
            {
                "ID": str(-(2**31)),
                "Age": "18",
                "Coffee_Intake": "0",
                "Caffeine_mg": "0",
                "Sleep_Hours": "0",
                "BMI": "0.001",
                "Heart_Rate": "1",
                "Physical_Activity_Hours": "0",
            },
            -(2**31),
            18,
            "0",
            "0",
            "0",
            "0.001",
            1,
            "0",
        ),
        (
            {
                "ID": str(2**31 - 1),
                "Age": "125",
                "Coffee_Intake": "30",
                "Caffeine_mg": "5000",
                "Sleep_Hours": "24",
                "BMI": "150",
                "Heart_Rate": "250",
                "Physical_Activity_Hours": "168",
            },
            2**31 - 1,
            125,
            "30",
            "5000",
            "24",
            "150",
            250,
            "168",
        ),
    ],
)
def test_inclusive_numeric_boundaries(
    fields: dict[str, str],
    person_id: int,
    age: int,
    coffee: str,
    caffeine: str,
    sleep: str,
    bmi: str,
    heart_rate: int,
    activity: str,
) -> None:
    row = read_single_row(**fields)
    assert row == Record(
        2,
        person_id,
        (
            age,
            None,
            None,
            Decimal(coffee),
            Decimal(caffeine),
            Decimal(sleep),
            None,
            Decimal(bmi),
            heart_rate,
            None,
            Decimal(activity),
            None,
            None,
            None,
            None,
        ),
        False,
    )


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("ID", str(-(2**31) - 1)),
        ("ID", str(2**31)),
        ("ID", "1.0"),
        ("Age", "17"),
        ("Age", "126"),
        ("Coffee_Intake", "-0.01"),
        ("Coffee_Intake", "30.01"),
        ("Caffeine_mg", "-0.01"),
        ("Caffeine_mg", "5000.01"),
        ("Sleep_Hours", "-0.01"),
        ("Sleep_Hours", "24.01"),
        ("BMI", "0"),
        ("BMI", "150.01"),
        ("Heart_Rate", "0"),
        ("Heart_Rate", "251"),
        ("Physical_Activity_Hours", "-0.01"),
        ("Physical_Activity_Hours", "168.01"),
        ("Physical_Activity_Hours", "unknown"),
        ("Coffee_Intake", "NaN"),
        ("Sleep_Hours", "sNaN"),
        ("Caffeine_mg", "Infinity"),
        ("BMI", "-Infinity"),
        ("Coffee_Intake", f"1e-{POSTGRES_NUMERIC_MAX_SCALE + 1}"),
        ("Gender", "Unknown"),
        ("Sleep_Quality", "Average"),
        ("Stress_Level", "None"),
        ("Health_Issues", "Unknown"),
        ("Occupation", "Unemployed"),
        ("Smoking", "2"),
        ("Alcohol_Consumption", "-1"),
        ("Country", "S\x00weden"),
    ],
)
def test_rejects_invalid_field_with_field_name(name: str, value: str) -> None:
    row = read_single_row(**{name: value})
    assert isinstance(row, Rejection)
    assert row.line == 2
    assert row.reason.startswith(name)


@pytest.mark.parametrize("name", ["ID", "Age", "Coffee_Intake"])
def test_rejects_required_blanks(name: str) -> None:
    assert read_single_row(**{name: " \t"}) == Rejection(2, f"{name} is required")


def test_decimal_parsing_keeps_exact_values_and_accepts_zero_cups_with_caffeine() -> None:
    caffeine = "123.4567890123456789012345678901"
    scale_limit = f"1e-{POSTGRES_NUMERIC_MAX_SCALE}"
    trailing_zero = f"10e-{POSTGRES_NUMERIC_MAX_SCALE + 1}"
    row = read_single_row(
        Coffee_Intake="0", Caffeine_mg=caffeine, Sleep_Hours=scale_limit, BMI=trailing_zero
    )
    assert isinstance(row, Record)
    assert row.fields[3:6] == (Decimal(0), Decimal(caffeine), Decimal(scale_limit))
    assert row.fields[7] == Decimal(scale_limit)
    assert row.cleaned is False


def test_long_integer_padding_is_accepted_and_large_integer_is_out_of_range() -> None:
    padded = read_single_row(ID="+" + "0" * 4_400 + "7", Age="٠" * 4_400 + "٣٠")
    assert isinstance(padded, Record)
    assert padded.person_id == 7
    assert padded.fields[0] == 30
    assert padded.cleaned is False
    assert read_single_row(ID="9" * 4_400) == Rejection(
        2, "ID must be between -2147483648 and 2147483647"
    )


def test_optional_blanks_are_null_and_the_health_issues_label_none_is_text() -> None:
    blank = read_single_row()
    reported = read_single_row(Health_Issues="None")
    assert isinstance(blank, Record)
    assert isinstance(reported, Record)
    assert blank.fields.count(None) == 13
    assert reported.fields[11] == "None"
    assert blank.fields[11] is None
    assert not blank.cleaned and not reported.cleaned


@pytest.mark.parametrize(
    ("alias", "expected", "cleaned"),
    [
        ("1", True, False),
        ("TrUe", True, True),
        ("YES", True, True),
        ("y", True, True),
        ("0", False, False),
        ("FaLsE", False, True),
        ("NO", False, True),
        ("n", False, True),
        ("", None, False),
    ],
)
def test_boolean_encodings(alias: str, expected: bool | None, cleaned: bool) -> None:
    row = read_single_row(Smoking=alias, Alcohol_Consumption=alias)
    assert isinstance(row, Record)
    assert row.fields[13] is expected
    assert row.fields[14] is expected
    assert row.cleaned is cleaned


def test_preserves_country_spelling_case_and_internal_spacing() -> None:
    for value in ("Sweden", "SWEDEN", "US", "South  Korea"):
        row = read_single_row(Country=value)
        assert isinstance(row, Record)
        assert row.fields[2] == value
        assert not row.cleaned


@pytest.mark.parametrize("character", ["a", "🌎"])
def test_country_length_is_checked_after_trimming(character: str) -> None:
    country = character * 255
    row = read_single_row(Country=f" \t{country}  ")
    assert isinstance(row, Record)
    assert row.fields[2] == country
    assert row.cleaned

    assert read_single_row(Country=country + character) == Rejection(
        2, "Country must be at most 255 characters"
    )
