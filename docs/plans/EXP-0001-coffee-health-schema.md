# EXP-0001 — Coffee health schema

Create `public.coffee_health_records` in PostgreSQL 17 to store one record per person and support filtering and pagination. [Assessment requirements](../../README.md#dataset)

## Design decisions

| Decision | Why |
| --- | --- |
| Use one table for the 16 fields in the README, with its `ID` field stored as `person_id PRIMARY KEY`. | The README identifies each person by that ID. The key enforces one record per person and supports direct lookup. |
| Require `person_id`, `age` and `coffee_intake`. Allow `NULL` in the other 13 columns. | The three required values identify the person, establish adult eligibility and record coffee consumption. A missing secondary measurement leaves the other answers usable. |
| Store category labels on the person’s record. Keep the starter `notes` table independent. | Queries can filter by these attributes directly. |
| For the five fields with a fixed vocabulary, enforce the exact labels listed in the README. | One stored spelling per value keeps equality filters and grouped results consistent. |
| Store decimal measurements as `numeric` without a fixed scale. Require all supplied values to be finite. | This preserves measurement precision and excludes `NaN` and infinities. [PostgreSQL numeric types](https://www.postgresql.org/docs/17/datatype-numeric.html) |
| Use lower bounds alone for finite coffee intake, caffeine and BMI measurements. | The README gives no upper cutoff for these measures. The table can therefore retain unusually large finite readings. |

## Column definitions

| Column | PostgreSQL type | Presence | Rule and reason |
| --- | --- | --- | --- |
| `person_id` | `integer` | Required | Keep the identifier defined in the README. A PostgreSQL integer has room for the assessment’s projected tens of millions of people. |
| `age` | `smallint` | Required | Enforce `age BETWEEN 18 AND 125` in years. The lower bound selects adults. The upper bound screens out implausibly high ages. |
| `gender` | `text` | Nullable | Allow `Male`, `Female`, `Other`. Only an explicit answer supplies `Other`. |
| `country` | `text` | Nullable | A stored name must be nonempty and have no leading or trailing whitespace. The README gives examples and leaves the country list open. |
| `coffee_intake` | `numeric` | Required | Allow zero or more cups per day. Coffee intake is the main measure, and zero is a valid reported amount. |
| `caffeine_mg` | `numeric` | Nullable | Allow zero or more mg per day independently of cup count. The README defines the two measurements in different units and gives no fixed conversion between them. |
| `sleep_hours` | `numeric` | Nullable | Allow 0 to 24 hours per night, inclusive. |
| `sleep_quality` | `text` | Nullable | Allow `Poor`, `Fair`, `Good`, `Excellent`. |
| `bmi` | `numeric` | Nullable | Require a positive value when present. |
| `heart_rate` | `smallint` | Nullable | Enforce `heart_rate BETWEEN 1 AND 250` in resting beats per minute. The lower bound requires a positive pulse, and the ceiling screens unusually high resting values. |
| `stress_level` | `text` | Nullable | Allow `Low`, `Medium`, `High`. |
| `physical_activity_hours` | `numeric` | Nullable | Allow 0 to 168 hours per week, inclusive. |
| `health_issues` | `text` | Nullable | Allow `None`, `Mild`, `Moderate`, `Severe`. The label `None` means the person reported no issues. SQL `NULL` means the answer is missing. |
| `occupation` | `text` | Nullable | Allow `Office`, `Healthcare`, `Service`, `Student`, `Other`. |
| `smoking` | `boolean` | Nullable | Store true, false or unknown. Defaulting a missing answer to false would count it as a reported “no”. |
| `alcohol_consumption` | `boolean` | Nullable | Use the same three states so counts can distinguish an unanswered question from a reported “no”. |

## Indexes

Use the primary key’s B-tree on `person_id` to fetch unfiltered pages in ID order. Add one B-tree on `(country, person_id)` so a query for one country can continue from the last ID returned. These two indexes cover both access patterns while limiting storage and write costs. [Filtering](../../README.md#part-2--serve-the-data-with-fastapi) · [Scale](../../README.md#part-4--think-about-scale)

## Implementation and verification

Add the table, constraints and index in `db/init/002_coffee_health_records.sql`. Verify them on a disposable instance of the repository’s PostgreSQL 17 service. In that instance, `make db-reset` recreates the volume and applies the SQL in filename order. Use `make db-shell` for the synthetic SQL cases below. Start each case with a fresh ID except when testing duplicates. Isolate expected failures with savepoints or separate transactions and record which constraint rejected each row. [Database setup](../../README.md#database)

| Check | Expected result |
| --- | --- |
| Inspect the initialized table with `\d+ public.coffee_health_records` in `psql`. | All 16 columns have the types and nullability listed above. The two indexes are the primary key on `person_id` and the B-tree on `(country, person_id)`. |
| Insert a row with only an ID, age 30 and 0 cups. Repeat the ID. Try a missing value for each required column. | The first row is stored with unknown optional fields. The repeated ID and each missing required value are rejected. |
| Try ages 17, 18, 125 and 126. For sleep, heart rate and activity, try both endpoints and a value just outside each bound. | Ages 18 and 125 are accepted. Ages 17 and 126 are rejected. Each of the other three measurements accepts its endpoints and rejects values outside them. |
| Store 7.55 hours of sleep and, in another record, zero cups with a positive caffeine dose. Try zero BMI, negative intake and nonfinite decimals. | The sleep value retains its precision. The independent intake and dose are accepted. Zero BMI, negative intake and each nonfinite value are rejected. |
| Insert the listed category labels. Try `Good`, `GOOD` and an unlisted sleep rating directly in SQL. | Listed labels are accepted, including `Good`. Both `GOOD` and the unlisted rating are rejected. |
| Insert a country name, then try an empty name and one with leading whitespace. Read back both `health_issues = 'None'` and SQL `NULL`. | A nonempty name without surrounding whitespace is accepted. The empty and padded names are rejected. The two health-issue answers remain distinguishable. |
| Insert people from two countries and fetch successive pages for one country in ID order. | The index lists `country` first and `person_id` second. The pages return only the requested country, in order, without repeating an ID. |

## Progress and evidence

- [x] 2026-12-08 — Schema design accepted.
- [ ] Worker implements the schema and records the commands and observed results for the checks above.
- [ ] Complete independent review and record final acceptance of the implementation. [Assessment workflow](../agent-workflow.md)
