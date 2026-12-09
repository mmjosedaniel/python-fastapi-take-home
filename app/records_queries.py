from decimal import ROUND_CEILING, ROUND_FLOOR, Context, Decimal
from typing import TYPE_CHECKING

from psycopg import Connection, sql
from psycopg.rows import DictRow

if TYPE_CHECKING:
    from app.records import RecordsQuery

RECORDS_TABLE = sql.Identifier("public", "coffee_health_records")
SELECT_RECORDS = sql.SQL("""
    SELECT person_id, age, gender, country, coffee_intake, caffeine_mg,
           sleep_hours, sleep_quality, bmi, heart_rate, stress_level,
           physical_activity_hours, health_issues, occupation, smoking, alcohol_consumption
    FROM {}
""")
POSTGRES_NUMERIC_MAX_SCALE = 16_383


def _numeric_bound(value: Decimal | None, rounding: str) -> Decimal | None:
    if value is None:
        return None
    if value.is_zero():
        return Decimal(0)
    exponent = value.as_tuple().exponent
    assert isinstance(exponent, int)
    if exponent >= -POSTGRES_NUMERIC_MAX_SCALE:
        return value

    # PostgreSQL cannot represent finer increments. Round a minimum up and a
    # maximum down so the set of matching stored values stays the same.
    unit = Decimal((0, (1,), -POSTGRES_NUMERIC_MAX_SCALE))
    context = Context(prec=4 + POSTGRES_NUMERIC_MAX_SCALE)
    return value.quantize(unit, rounding=rounding, context=context)


def fetch_records(conn: Connection[DictRow], query: "RecordsQuery") -> list[DictRow]:
    filters = (
        (sql.SQL("sleep_quality = %s"), query.sleep_quality),
        (sql.SQL("age >= %s"), query.min_age),
        (sql.SQL("age <= %s"), query.max_age),
        (sql.SQL("coffee_intake >= %s"), _numeric_bound(query.min_coffee_intake, ROUND_CEILING)),
        (sql.SQL("coffee_intake <= %s"), _numeric_bound(query.max_coffee_intake, ROUND_FLOOR)),
        (sql.SQL("sleep_hours >= %s"), _numeric_bound(query.min_sleep_hours, ROUND_CEILING)),
        (sql.SQL("sleep_hours <= %s"), _numeric_bound(query.max_sleep_hours, ROUND_FLOOR)),
        (sql.SQL("stress_level = %s"), query.stress_level),
        (sql.SQL("caffeine_mg >= %s"), _numeric_bound(query.min_caffeine_mg, ROUND_CEILING)),
        (sql.SQL("caffeine_mg <= %s"), _numeric_bound(query.max_caffeine_mg, ROUND_FLOOR)),
        (sql.SQL("person_id > %s"), query.after_id),
    )
    conditions = []
    parameters: list[str | int | Decimal | None] = []
    if query.country is not None:
        conditions.append(sql.SQL("country = %s"))
        # PostgreSQL text cannot contain NUL. This exact match cannot find a row.
        parameters.append(query.country if "\x00" not in query.country else None)
    for condition, value in filters:
        if value is not None:
            conditions.append(condition)
            parameters.append(value)

    statement: sql.Composable = SELECT_RECORDS.format(RECORDS_TABLE)
    if conditions:
        statement += sql.SQL(" WHERE ") + sql.SQL(" AND ").join(conditions)
    statement += sql.SQL(" ORDER BY person_id LIMIT %s")
    parameters.append(query.limit + 1)
    return conn.execute(statement, parameters).fetchall()
