# EXP-0001 — Coffee health schema

Create `public.coffee_health_records` in PostgreSQL 17 to store one record per person and support filtering and pagination. [Assessment requirements](../../../README.md#dataset)

## Design decisions

| Decision | Why |
| --- | --- |
| Use one table for the 16 fields in the README, with its `ID` field stored as `person_id PRIMARY KEY`. | The README identifies each person by that ID. The key enforces one record per person and supports direct lookup. |
| Require `person_id`, `age` and `coffee_intake`. Allow `NULL` in the other 13 columns. | The three required values identify the person, establish adult eligibility and record coffee consumption. A missing secondary measurement leaves the other answers usable. |
| Store category labels on the person’s record. Keep the starter `notes` table independent. | Queries can filter by these attributes directly. |
| For the five fields with a fixed vocabulary, enforce the exact labels listed in the README. | One stored spelling per value keeps equality filters and grouped results consistent. |
| Store decimal measurements as `numeric` without a fixed scale. Require all supplied values to be finite. | This preserves measurement precision and excludes `NaN` and infinities. [PostgreSQL numeric types](https://www.postgresql.org/docs/17/datatype-numeric.html) |
| Cap coffee intake at 30 cups per day, caffeine at 5,000 mg per day and BMI at 150. Include each maximum. | The assessment asks for physically plausible values. These ceilings reject unusually high finite records while retaining precise values within the approved ranges. |

## Column definitions

| Column | PostgreSQL type | Presence | Rule and reason |
| --- | --- | --- | --- |
| `person_id` | `integer` | Required | Keep the identifier defined in the README. A PostgreSQL integer has room for the assessment’s projected tens of millions of people. |
| `age` | `smallint` | Required | Enforce `age BETWEEN 18 AND 125` in years. The lower bound selects adults. The upper bound screens out implausibly high ages. |
| `gender` | `text` | Nullable | Allow `Male`, `Female`, `Other`. Only an explicit answer supplies `Other`. |
| `country` | `text` | Nullable | A stored name must be nonempty and have no leading or trailing whitespace. The README gives examples and leaves the country list open. |
| `coffee_intake` | `numeric` | Required | Allow 0 to 30 cups per day, inclusive. Zero is a valid reported amount. |
| `caffeine_mg` | `numeric` | Nullable | Allow 0 to 5,000 mg per day, inclusive, independently of cup count. The README defines the two measurements in different units and gives no fixed conversion between them. |
| `sleep_hours` | `numeric` | Nullable | Allow 0 to 24 hours per night, inclusive. |
| `sleep_quality` | `text` | Nullable | Allow `Poor`, `Fair`, `Good`, `Excellent`. |
| `bmi` | `numeric` | Nullable | Require a value greater than 0 and at most 150 when present. |
| `heart_rate` | `smallint` | Nullable | Enforce `heart_rate BETWEEN 1 AND 250` in resting beats per minute. The lower bound requires a positive pulse, and the ceiling screens unusually high resting values. |
| `stress_level` | `text` | Nullable | Allow `Low`, `Medium`, `High`. |
| `physical_activity_hours` | `numeric` | Nullable | Allow 0 to 168 hours per week, inclusive. |
| `health_issues` | `text` | Nullable | Allow `None`, `Mild`, `Moderate`, `Severe`. The label `None` means the person reported no issues. SQL `NULL` means the answer is missing. |
| `occupation` | `text` | Nullable | Allow `Office`, `Healthcare`, `Service`, `Student`, `Other`. |
| `smoking` | `boolean` | Nullable | Store true, false or unknown. Defaulting a missing answer to false would count it as a reported “no”. |
| `alcohol_consumption` | `boolean` | Nullable | Use the same three states so counts can distinguish an unanswered question from a reported “no”. |

## Indexes

Use the primary key’s B-tree on `person_id` to fetch unfiltered pages in ID order. Add one B-tree on `(country, person_id)` so a query for one country can continue from the last ID returned. These two indexes cover both access patterns while limiting storage and write costs. [Filtering](../../../README.md#part-2--serve-the-data-with-fastapi) · [Scale](../../../README.md#part-4--think-about-scale)

## Implementation and verification

Add the table, constraints and index in `db/init/002_coffee_health_records.sql`. Verify them on a disposable instance of the repository’s PostgreSQL 17 service. In that instance, `make db-reset` recreates the volume and applies the SQL in filename order. Use `make db-shell` for the synthetic SQL cases below. Start each case with a fresh ID except when testing duplicates. Isolate expected failures with savepoints or separate transactions and record which constraint rejected each row. [Database setup](../../../README.md#database)

| Check | Expected result |
| --- | --- |
| Inspect the initialized table with `\d+ public.coffee_health_records` in `psql`. | All 16 columns have the types and nullability listed above. The two indexes are the primary key on `person_id` and the B-tree on `(country, person_id)`. |
| Insert a row with only an ID, age 30 and 0 cups. Repeat the ID. Try a missing value for each required column. | The first row is stored with unknown optional fields. The repeated ID and each missing required value are rejected. |
| Try ages 17, 18, 125 and 126. For sleep, heart rate and activity, try both endpoints and a value just outside each bound. | Ages 18 and 125 are accepted. Ages 17 and 126 are rejected. Each of the other three measurements accepts its endpoints and rejects values outside them. |
| Store 7.55 hours of sleep and, in another record, zero cups with a positive caffeine dose. Test the maxima of 30 cups, 5,000 mg of caffeine and 150 BMI. For each measure, try a value 0.01 above its maximum and `1e30`. Try zero BMI, negative intake and caffeine, and all three nonfinite values for each numeric column. | The sleep value retains its precision. The independent intake and dose are accepted. The maxima are stored. Each above-maximum value, zero BMI, negative intake and caffeine, and `NaN`, `Infinity` and `-Infinity` are rejected. |
| Insert the listed category labels. Try `Good`, `GOOD` and an unlisted sleep rating directly in SQL. | Listed labels are accepted, including `Good`. Both `GOOD` and the unlisted rating are rejected. |
| Insert a country name, then try an empty name and one with leading whitespace. Read back both `health_issues = 'None'` and SQL `NULL`. | A nonempty name without surrounding whitespace is accepted. The empty and padded names are rejected. The two health-issue answers remain distinguishable. |
| Insert people from two countries and fetch successive pages for one country in ID order. | The index lists `country` first and `person_id` second. The pages return only the requested country, in order, without repeating an ID. |

## Progress and evidence

- [x] 2026-12-08 — Initial schema design accepted.
- [x] 2026-12-09 — Worker implemented the initial design and passed all seven checks on PostgreSQL 17.12.
- [x] 2026-12-09 — Independent reviewer checked the initial SQL and verification evidence for all seven cases and reported no findings.
- [x] 2026-12-09 — Candidate approved inclusive upper bounds for coffee intake, caffeine and BMI.
- [x] 2026-12-09 — Worker passed all seven checks for the amended schema on PostgreSQL 17.12.
- [x] 2026-12-09 — The independent reviewer rechecked the amended SQL, the 67 passing assertions across all seven cases, and the volume isolation and cleanup logs. Each ceiling was stored, and each column's named constraint rejected both the value `0.01` above its ceiling and `1e30`. The reviewer found no defects or gaps in verification.
- [x] 2026-12-09 — The candidate gave final acceptance of the EXP-0001 implementation, including the amended coffee intake, caffeine and BMI ceilings. [Assessment workflow](../../agent-workflow.md)

### Worker verification of the initial design on 2026-12-09

This run covered the initial design, which used only lower bounds for finite coffee intake, caffeine and BMI values.

Run from the repository root in Ubuntu WSL. Set `scratch` to a temporary directory for the port override and the synthetic `schema-checks.sql` input described below.

```bash
cat > "$scratch/no-host-port.yml" <<'YAML'
services:
  db:
    ports: !reset []
YAML

export COMPOSE_PROJECT_NAME=coffee-schema-exp0001-2b407c65
export COMPOSE_FILE="docker-compose.yml:$scratch/no-host-port.yml"
docker compose -p "$COMPOSE_PROJECT_NAME" config --format json
docker compose -p "$COMPOSE_PROJECT_NAME" create db
container=$(docker compose -p "$COMPOSE_PROJECT_NAME" ps -aq db)
docker inspect --type container "$container"
docker volume inspect "${COMPOSE_PROJECT_NAME}_pgdata"
docker ps -a --filter "volume=${COMPOSE_PROJECT_NAME}_pgdata"
make db-reset
docker compose -p "$COMPOSE_PROJECT_NAME" logs --no-color db
make db-up
make db-shell < "$scratch/schema-checks.sql"
```

Before reset, the resolved configuration and container inspection agreed on the disposable project name and `coffee-schema-exp0001-2b407c65_pgdata` mounted at `/var/lib/postgresql/data`. The disposable container was its only consumer. Both resources carried the disposable project label. The container had zero published ports and a read-only mount of `db/init`. The Windows Docker Desktop development volume was `python-fastapi-take-home_pgdata`.

`make db-reset` recreated the disposable volume. Compose reported a healthy service, and its logs showed `001_notes.sql` running before `002_coffee_health_records.sql` and the schema transaction committing. The first shell attempt found the container stopped between WSL calls. A scoped `make db-up` restarted it with the same initialized volume, and the next shell attempt completed. The live `SHOW server_version` returned `17.12`.

The SQL session used `\set ON_ERROR_STOP on`. Expected failures ran in PL/pgSQL exception blocks, which used subtransactions to isolate the inserts and `GET STACKED DIAGNOSTICS` to check the SQLSTATE and exact constraint or column name. Successful cases asserted stored values with `SELECT`. All synthetic changes rolled back at the end, and the shell exited with code 0.

| Check | Observed result |
| --- | --- |
| 1. Initialized table | `\d+ public.coffee_health_records` and assertions against `pg_attribute` and `pg_index` confirmed the 16 planned columns in order, exact types, nullability and exactly two B-trees. `coffee_health_records_pkey` was on `person_id` and `coffee_health_records_country_person_id_idx` was on `(country, person_id)`. The new table was empty and `public.notes` contained its three starter rows. |
| 2. Required values and duplicate ID | Inserting `(1001, 30, 0)` into `(person_id, age, coffee_intake)` stored all 13 optional values as SQL `NULL`. Repeating ID `1001` produced `23505` from `coffee_health_records_pkey`. Omitting each of `person_id`, `age` and `coffee_intake` produced `23502` identifying that column. |
| 3. Bounds | Age `18` and `125`, sleep `0` and `24`, heart rate `1` and `250`, and activity `0` and `168` were stored. Age `17` and `126`, sleep `-0.01` and `24.01`, heart rate `0` and `251`, and activity `-0.01` and `168.01` produced `23514` from `coffee_health_records_age_check`, `coffee_health_records_sleep_hours_check`, `coffee_health_records_heart_rate_check` and `coffee_health_records_physical_activity_hours_check`, respectively. |
| 4. Numeric precision and finiteness | Sleep returned exactly `7.55` at scale 2. Another row retained 0 cups and `123.4567890123` mg of caffeine at scale 10. All three lower-bound-only measures accepted `1e30`, caffeine accepted zero, and BMI accepted `0.001`. BMI `0`, coffee intake `-0.01` and caffeine `-0.01` produced `23514` from `coffee_health_records_bmi_check`, `coffee_health_records_coffee_intake_check` and `coffee_health_records_caffeine_mg_check`, respectively. Each of `'NaN'::numeric`, `'Infinity'::numeric` and `'-Infinity'::numeric` produced `23514` for each of `coffee_intake`, `caffeine_mg`, `sleep_hours`, `bmi` and `physical_activity_hours` (15 rejections, each from its named column check). |
| 5. Category labels | All 19 listed labels across the five category fields were stored and read back, including `Good`. `GOOD` and `Average` produced `23514` from `coffee_health_records_sleep_quality_check`. The case variants `male`, `LOW`, `NONE` and `office` produced `23514` from `coffee_health_records_gender_check`, `coffee_health_records_stress_level_check`, `coffee_health_records_health_issues_check` and `coffee_health_records_occupation_check`, respectively. Both boolean fields stored true, false and `NULL`. |
| 6. Country and health issues | `South Korea` preserved its internal space and returned two distinct health issue values, the label `None` and SQL `NULL`. The empty string, a whitespace-only string, leading or trailing ASCII spaces, a leading tab, a trailing newline, and leading or trailing U+00A0 each produced `23514` from `coffee_health_records_country_check`. |
| 7. Country keyset pagination | With Colombia IDs `6005`, `6003`, `6001` and Japan IDs `6002`, `6004` inserted out of order, `WHERE country = 'Colombia' ORDER BY person_id LIMIT 2` returned `[6001, 6003]`. Adding `AND person_id > 6003` returned `[6005]`, and the next page was empty. |

After checking the recreated container, its sole data-volume attachment and the network project label, `docker compose -p "$COMPOSE_PROJECT_NAME" down -v` removed the disposable resources. Docker listings filtered by that project label confirmed zero containers, volumes and networks. Windows Docker Desktop still listed the development volume. All seven worker checks completed.

### Independent review of the initial design on 2026-12-09

The reviewer compared the SQL with the approved definitions, inspected `schema-checks.sql` and its 58 passing assertions in `schema-checks.log`, and checked the cleanup log. These local verification files were saved under `%TEMP%\coffee-schema-exp0001-2b407c65` on Windows. The worker supplied the original pre-reset inspection and initialization log excerpts. The orchestrator had confirmed the disposable volume and its sole consumer before authorizing the reset. The reviewer found no defects or gaps requiring a correction or another database run.

### Worker verification of the amended design on 2026-12-09

From the repository root in Ubuntu WSL, the worker reused the port override shown above and ran these commands with `scratch` pointing to a new temporary directory.

```bash
export COMPOSE_PROJECT_NAME=coffee-schema-exp0001-b87f9cd2
export COMPOSE_FILE="docker-compose.yml:$scratch/no-host-port.yml"
bash "$scratch/verify-pre-reset.sh"
make db-reset
docker compose -p "$COMPOSE_PROJECT_NAME" logs --no-color db > "$scratch/init.log" 2>&1
make db-shell < "$scratch/schema-checks.sql"
bash "$scratch/cleanup.sh"
```

The pre-reset script inspected the resolved Compose configuration, created the disposable container and compared its mount and ownership with the named volume. The actual container `coffee-schema-exp0001-b87f9cd2-db-1` was the sole consumer of `coffee-schema-exp0001-b87f9cd2_pgdata`, mounted at `/var/lib/postgresql/data`. The container and volume both carried the project label `coffee-schema-exp0001-b87f9cd2`. The container had no host port bindings and mounted `db/init` read-only. The development volume `python-fastapi-take-home_pgdata` was present on the separate Windows Docker Desktop engine.

After the orchestrator authorized the reset, Compose recreated the isolated volume. The initialization log showed `001_notes.sql` applying before `002_coffee_health_records.sql`, followed by `CREATE TABLE`, `CREATE INDEX` and `COMMIT` for the amended schema. The live server reported PostgreSQL 17.12. The revised SQL input used the initial assertion and subtransaction approach, rolled back the synthetic rows and returned 67 passing assertions in one `make db-shell` run with exit code 0.

| Check | Observed result for the amended design |
| --- | --- |
| 1. Initialized table | The live schema had all 16 planned columns, exactly two planned B-trees and all three revised check definitions. The coffee table started empty and the starter table retained its three rows. |
| 2. Required values and duplicate ID | The minimal row stored 13 SQL `NULL` values. A duplicate raised `23505` for `coffee_health_records_pkey`. Each omitted required column raised `23502` naming that column. |
| 3. Bounds | All eight inclusive endpoints for age, sleep, heart rate and activity were stored. Each input just outside one of those bounds raised `23514` from its named check. |
| 4. Numeric precision, ranges and finiteness | Sleep preserved `7.55` at scale 2. Zero cups and `123.4567890123` mg of caffeine round-tripped at scale 10 for caffeine. Zero cups, zero caffeine and BMI `0.001` were stored. The separate upper-bound inserts and rejections are detailed below. Each of `NaN`, `Infinity` and `-Infinity` was rejected for each of the five numeric columns with `23514` from its named column check. |
| 5. Category labels | All 19 labels and both boolean fields' three states round-tripped. Sleep quality `GOOD` and `Average`, and the case variants in the other four category fields, raised `23514` from their named checks. |
| 6. Country and health issues | `South Korea` retained its internal space. Empty and padded values, including tab, newline and leading or trailing U+00A0, raised `23514` from `coffee_health_records_country_check`. The label `None` and SQL `NULL` remained distinguishable. |
| 7. Country keyset pagination | The Colombia query returned `[6001, 6003]`, then `[6005]`, then an empty page in ID order. Japan IDs `6002` and `6004` were excluded. |

Each input in the rejection column was inserted separately and raised SQLSTATE `23514` from the check shown.

| Measure | Stored upper bound | Rejected values | Rejecting constraint |
| --- | --- | --- | --- |
| Coffee intake | `30` cups per day | `-0.01`, `30.01`, `1e30` | `coffee_health_records_coffee_intake_check` |
| Caffeine | `5000` mg per day with zero cups | `-0.01`, `5000.01`, `1e30` | `coffee_health_records_caffeine_mg_check` |
| BMI | `150` | `0`, `150.01`, `1e30` | `coffee_health_records_bmi_check` |

The cleanup script checked the actual container, volume attachment and project labels again before running `docker compose -p "$COMPOSE_PROJECT_NAME" down -v`. Project-filtered Docker listings confirmed that all disposable containers, volumes and networks were gone. The Windows Docker Desktop development volume remained present. All seven worker checks completed. The pre-reset log, initialization log, amended SQL input, results and cleanup log are in `%TEMP%\coffee-schema-exp0001-b87f9cd2` on Windows.
