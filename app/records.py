from decimal import Decimal
from typing import Annotated, Literal, Self

from fastapi import APIRouter, Depends, Query
from psycopg import Connection
from psycopg.rows import DictRow
from pydantic import BaseModel, ConfigDict, Field, model_validator

from app.db import get_conn
from app.records_queries import fetch_records

router = APIRouter()

SleepQuality = Literal["Poor", "Fair", "Good", "Excellent"]
StressLevel = Literal["Low", "Medium", "High"]
Age = Annotated[int, Field(ge=18, le=125)]
CoffeeIntake = Annotated[Decimal, Field(ge=0, le=30, allow_inf_nan=False)]
SleepHours = Annotated[Decimal, Field(ge=0, le=24, allow_inf_nan=False)]
CaffeineMg = Annotated[Decimal, Field(ge=0, le=5000, allow_inf_nan=False)]


class RecordsQuery(BaseModel):
    model_config = ConfigDict(extra="forbid")

    country: str | None = None
    sleep_quality: SleepQuality | None = None
    min_age: Age | None = None
    max_age: Age | None = None
    min_coffee_intake: CoffeeIntake | None = None
    max_coffee_intake: CoffeeIntake | None = None
    min_sleep_hours: SleepHours | None = None
    max_sleep_hours: SleepHours | None = None
    stress_level: StressLevel | None = None
    min_caffeine_mg: CaffeineMg | None = None
    max_caffeine_mg: CaffeineMg | None = None
    limit: int = Field(default=50, ge=1, le=100)
    after_id: int | None = Field(
        default=None,
        ge=-(2**31),
        le=2**31 - 1,
        description=(
            "Leave after_id out on the first request. To get the next page, send the previous "
            "response's next_after_id as after_id with the same filters. "
            "Stop when next_after_id is null. If you change filters, start again without after_id. "
            "Accepts signed PostgreSQL integer values from −2,147,483,648 through 2,147,483,647, "
            "including zero and negative values."
        ),
    )

    @model_validator(mode="after")
    def check_ordered_bounds(self) -> Self:
        bounds = (
            ("age", self.min_age, self.max_age),
            ("coffee_intake", self.min_coffee_intake, self.max_coffee_intake),
            ("sleep_hours", self.min_sleep_hours, self.max_sleep_hours),
            ("caffeine_mg", self.min_caffeine_mg, self.max_caffeine_mg),
        )
        for name, minimum, maximum in bounds:
            if minimum is not None and maximum is not None and minimum > maximum:
                raise ValueError(f"min_{name} must be less than or equal to max_{name}")
        return self


class RecordItem(BaseModel):
    person_id: int
    age: int
    gender: str | None
    country: str | None
    coffee_intake: Decimal
    caffeine_mg: Decimal | None
    sleep_hours: Decimal | None
    sleep_quality: SleepQuality | None
    bmi: Decimal | None
    heart_rate: int | None
    stress_level: StressLevel | None
    physical_activity_hours: Decimal | None
    health_issues: str | None
    occupation: str | None
    smoking: bool | None
    alcohol_consumption: bool | None


class RecordsPage(BaseModel):
    items: list[RecordItem]
    next_after_id: int | None


@router.get("/records")
def list_records(
    query: Annotated[RecordsQuery, Query()],
    conn: Annotated[Connection[DictRow], Depends(get_conn)],
) -> RecordsPage:
    rows = fetch_records(conn, query)
    items = [RecordItem.model_validate(row) for row in rows[: query.limit]]
    next_after_id = items[-1].person_id if len(rows) > query.limit else None
    return RecordsPage(items=items, next_after_id=next_after_id)
