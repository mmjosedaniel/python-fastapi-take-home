from decimal import Decimal

import pytest
from pydantic import ValidationError

from app.records import RecordsQuery


@pytest.mark.parametrize(
    ("name", "value", "expected"),
    [
        ("min_age", "18", 18),
        ("max_age", "125", 125),
        ("min_coffee_intake", "0", Decimal("0")),
        ("max_coffee_intake", "30", Decimal("30")),
        ("min_sleep_hours", "0", Decimal("0")),
        ("max_sleep_hours", "24", Decimal("24")),
        ("min_caffeine_mg", "0", Decimal("0")),
        ("max_caffeine_mg", "5000", Decimal("5000")),
        ("after_id", "-2147483648", -2147483648),
        ("after_id", "0", 0),
        ("after_id", "2147483647", 2147483647),
        ("limit", "1", 1),
        ("limit", "100", 100),
    ],
)
def test_accepts_independent_bounds_and_pagination_values(
    name: str, value: str, expected: int | Decimal
) -> None:
    query = RecordsQuery.model_validate({name: value})
    assert query.model_dump(exclude_unset=True) == {name: expected}
    assert type(getattr(query, name)) is type(expected)


def test_defaults_to_the_first_page_without_filters() -> None:
    query = RecordsQuery()
    assert query.model_dump(exclude_none=True) == {"limit": 50}


@pytest.mark.parametrize(
    ("name", "minimum", "maximum"),
    [
        ("age", "40", "30"),
        ("coffee_intake", "2.000000000000000000000000000001", "2"),
        ("sleep_hours", "7.5", "7.49"),
        ("caffeine_mg", "120.002", "120.001"),
    ],
)
def test_rejects_reversed_bounds(name: str, minimum: str, maximum: str) -> None:
    with pytest.raises(ValidationError, match=rf"min_{name}.*max_{name}"):
        RecordsQuery.model_validate({f"min_{name}": minimum, f"max_{name}": maximum})


@pytest.mark.parametrize(
    ("name", "value"),
    [
        ("min_age", "17"),
        ("max_age", "126"),
        ("min_age", "19.5"),
        ("min_coffee_intake", "-0.01"),
        ("max_coffee_intake", "30.01"),
        ("min_sleep_hours", "-0.01"),
        ("max_sleep_hours", "24.01"),
        ("min_caffeine_mg", "-0.01"),
        ("max_caffeine_mg", "5000.01"),
        ("sleep_quality", "good"),
        ("stress_level", "high"),
        ("limit", "0"),
        ("limit", "101"),
        ("limit", "1.5"),
        ("after_id", "-2147483649"),
        ("after_id", "2147483648"),
        ("after_id", "0.1"),
    ],
)
def test_rejects_invalid_query_values(name: str, value: str) -> None:
    with pytest.raises(ValidationError) as error:
        RecordsQuery.model_validate({name: value})
    assert error.value.errors()[0]["loc"] == (name,)


@pytest.mark.parametrize(
    "name",
    [
        "min_coffee_intake",
        "max_coffee_intake",
        "min_sleep_hours",
        "max_sleep_hours",
        "min_caffeine_mg",
        "max_caffeine_mg",
    ],
)
@pytest.mark.parametrize("value", ["NaN", "Infinity", "-Infinity"])
def test_rejects_nonfinite_decimal_bounds(name: str, value: str) -> None:
    with pytest.raises(ValidationError) as error:
        RecordsQuery.model_validate({name: value})
    assert error.value.errors()[0]["loc"] == (name,)
