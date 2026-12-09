from collections.abc import Iterator
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg import sql

from app import records_queries
from app.config import settings

type RecordValue = str | int | bool | None

FULL_ROW: dict[str, RecordValue] = {
    "person_id": -7,
    "age": 25,
    "gender": "Other",
    "country": "Sweden",
    "coffee_intake": "1.123456789012345678901234567891",
    "caffeine_mg": "25.000",
    "sleep_hours": "6.7500",
    "sleep_quality": "Good",
    "bmi": "22.100",
    "heart_rate": 72,
    "stress_level": "Medium",
    "physical_activity_hours": "1.250",
    "health_issues": "None",
    "occupation": "Other",
    "smoking": False,
    "alcohol_consumption": True,
}
UPPER_BOUND_ROW = dict(
    FULL_ROW,
    person_id=0,
    age=45,
    gender=None,
    coffee_intake="4.2000",
    caffeine_mg="150.9876543210987654321098765432",
    sleep_hours="8.25",
    bmi=None,
    heart_rate=None,
    physical_activity_hours=None,
    health_issues=None,
    occupation=None,
    smoking=None,
    alcohol_consumption=None,
)
FILTERS = {
    "country": "Sweden",
    "sleep_quality": "Good",
    "min_age": "25",
    "max_age": "45",
    "min_coffee_intake": "1.123456789012345678901234567891",
    "max_coffee_intake": "4.2000",
    "min_sleep_hours": "6.7500",
    "max_sleep_hours": "8.25",
    "stress_level": "Medium",
    "min_caffeine_mg": "25.000",
    "max_caffeine_mg": "150.9876543210987654321098765432",
}
MATCHING_IDS = [-7, 0, 7, 15]


@pytest.fixture
def isolated_api_records(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    schema = f"records_test_{uuid4().hex}"
    schema_name = sql.Identifier(schema)
    table = sql.Identifier(schema, "coffee_health_records")
    with psycopg.connect(settings.database_url) as connection:
        connection.execute(sql.SQL("CREATE SCHEMA {}").format(schema_name))
        connection.execute(
            sql.SQL("CREATE TABLE {} (LIKE public.coffee_health_records INCLUDING ALL)").format(
                table
            )
        )
        insert = sql.SQL("INSERT INTO {} ({}) VALUES ({})").format(
            table,
            sql.SQL(", ").join(sql.Identifier(column) for column in FULL_ROW),
            sql.SQL(", ").join(sql.Placeholder(column) for column in FULL_ROW),
        )
        rows = [
            dict(FULL_ROW, person_id=15),
            dict(FULL_ROW, person_id=7),
            UPPER_BOUND_ROW,
            FULL_ROW,
            dict(FULL_ROW, person_id=101, country="SWEDEN"),
            dict(FULL_ROW, person_id=102, country=None),
            dict(FULL_ROW, person_id=103, sleep_quality="Poor"),
            dict(FULL_ROW, person_id=104, sleep_quality=None),
            dict(FULL_ROW, person_id=105, age=24),
            dict(FULL_ROW, person_id=106, age=46),
            dict(FULL_ROW, person_id=107, coffee_intake="1.123456789012345678901234567890"),
            dict(FULL_ROW, person_id=108, coffee_intake="4.2001"),
            dict(FULL_ROW, person_id=109, sleep_hours="6.7499"),
            dict(FULL_ROW, person_id=110, sleep_hours="8.2501"),
            dict(FULL_ROW, person_id=111, sleep_hours=None),
            dict(FULL_ROW, person_id=112, stress_level="Low"),
            dict(FULL_ROW, person_id=113, stress_level=None),
            dict(FULL_ROW, person_id=114, caffeine_mg="24.999"),
            dict(FULL_ROW, person_id=115, caffeine_mg="150.9876543210987654321098765433"),
            dict(FULL_ROW, person_id=116, caffeine_mg=None),
            dict(FULL_ROW, person_id=201, country="Precision", coffee_intake="0"),
            dict(FULL_ROW, person_id=202, country="Precision", coffee_intake="1e-16383"),
        ]
        with connection.cursor() as cursor:
            cursor.executemany(insert, rows)

    try:
        monkeypatch.setattr(records_queries, "RECORDS_TABLE", table)
        yield
    finally:
        with psycopg.connect(settings.database_url) as connection:
            connection.execute(sql.SQL("DROP TABLE {}").format(table))
            connection.execute(sql.SQL("DROP SCHEMA {}").format(schema_name))


@pytest.mark.usefixtures("isolated_api_records")
def test_combines_exact_filters_and_inclusive_bounds(client: TestClient) -> None:
    response = client.get("/records", params=FILTERS)
    assert response.status_code == 200
    page = response.json()
    assert [item["person_id"] for item in page["items"]] == MATCHING_IDS
    assert page["items"][:2] == [FULL_ROW, UPPER_BOUND_ROW]
    assert page["next_after_id"] is None

    # Each listed row differs from FULL_ROW only in the removed filter.
    excluded_by = [
        (("country",), [101, 102]),
        (("sleep_quality",), [103, 104]),
        (("min_age",), [105]),
        (("max_age",), [106]),
        (("min_coffee_intake",), [107]),
        (("max_coffee_intake",), [108]),
        (("min_sleep_hours",), [109]),
        (("max_sleep_hours",), [110]),
        (("min_sleep_hours", "max_sleep_hours"), [109, 110, 111]),
        (("stress_level",), [112, 113]),
        (("min_caffeine_mg",), [114]),
        (("max_caffeine_mg",), [115]),
        (("min_caffeine_mg", "max_caffeine_mg"), [114, 115, 116]),
    ]
    for removed, expected in excluded_by:
        params = {name: value for name, value in FILTERS.items() if name not in removed}
        response = client.get("/records", params=params)
        assert response.status_code == 200
        assert [item["person_id"] for item in response.json()["items"]] == MATCHING_IDS + expected


@pytest.mark.usefixtures("isolated_api_records")
def test_pages_across_gaps_and_resumes_from_signed_cursors(client: TestClient) -> None:
    params = dict(FILTERS, limit="2")
    first = client.get("/records", params=params)
    assert first.status_code == 200
    first_page = first.json()
    assert [item["person_id"] for item in first_page["items"]] == [-7, 0]
    assert first_page["next_after_id"] == 0

    second = client.get("/records", params=dict(params, after_id=str(first_page["next_after_id"])))
    assert second.status_code == 200
    second_page = second.json()
    assert [item["person_id"] for item in second_page["items"]] == [7, 15]
    assert second_page["next_after_id"] is None

    after_negative = client.get("/records", params=dict(params, after_id="-7"))
    assert after_negative.status_code == 200
    assert [item["person_id"] for item in after_negative.json()["items"]] == [0, 7]
    assert after_negative.json()["next_after_id"] == 7


@pytest.mark.usefixtures("isolated_api_records")
@pytest.mark.parametrize("country", ["sweden", "Nobody's country", "Sweden\x00"])
def test_empty_page_for_unmatched_country(client: TestClient, country: str) -> None:
    response = client.get("/records", params={"country": country})
    assert response.status_code == 200
    assert response.json() == {"items": [], "next_after_id": None}


@pytest.mark.usefixtures("isolated_api_records")
def test_bounds_finer_than_postgresql_scale_still_compare_exactly(client: TestClient) -> None:
    for bound, expected in [
        ({"min_coffee_intake": "1e-16384"}, [202]),
        ({"max_coffee_intake": "1e-16384"}, [201]),
        ({"min_coffee_intake": "0e-100000000"}, [201, 202]),
        ({"max_coffee_intake": "0e+10000000000"}, [201]),
        ({"min_coffee_intake": "10e-16384", "max_coffee_intake": "10e-16384"}, [202]),
    ]:
        response = client.get("/records", params={"country": "Precision", **bound})
        assert response.status_code == 200
        assert [item["person_id"] for item in response.json()["items"]] == expected


def test_invalid_range_returns_useful_422(client: TestClient) -> None:
    response = client.get("/records", params={"min_age": "40", "max_age": "30"})
    assert response.status_code == 422
    assert "min_age must be less than or equal to max_age" in response.json()["detail"][0]["msg"]


def test_unknown_query_parameter_returns_useful_422(client: TestClient) -> None:
    response = client.get("/records", params={"contry": "Colombia"})
    assert response.status_code == 422
    locations = [error["loc"] for error in response.json()["detail"]]
    assert ["query", "contry"] in locations
