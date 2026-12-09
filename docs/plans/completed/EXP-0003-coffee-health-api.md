# EXP-0003 — Coffee health records API

**Status** — Completed and accepted on 2026-12-09. [Assessment workflow](../../agent-workflow.md)

Implement `GET /records` so clients can filter and page through the loaded coffee health records. [Part 2 requirements](../../../README.md#part-2--serve-the-data-with-fastapi)

## API contract

| Query parameter | Behavior |
| --- | --- |
| `country` | Optional exact, case-sensitive match using the stored spelling. For example, `Sweden` and `SWEDEN` are distinct values. |
| `sleep_quality` | Optional exact match for one of `Poor`, `Fair`, `Good` or `Excellent`. |
| `min_age`, `max_age` | Independently optional inclusive bounds in whole years from 18 through 125. |
| `min_coffee_intake`, `max_coffee_intake` | Independently optional inclusive bounds in finite decimal cups per day from 0 through 30. |
| `min_sleep_hours`, `max_sleep_hours` | Independently optional inclusive bounds in finite decimal hours per night from 0 through 24. |
| `stress_level` | Optional exact, case-sensitive match for one of `Low`, `Medium` or `High`. |
| `min_caffeine_mg`, `max_caffeine_mg` | Independently optional inclusive bounds in finite decimal milligrams per day from 0 through 5000. These apply to `caffeine_mg` independently of the coffee intake bounds. |
| `limit` | Integer from 1 through 100. Defaults to 50. |
| `after_id` | Leave `after_id` out on the first request. To get the next page, send the previous response's `next_after_id` as `after_id` with the same filters. Stop when `next_after_id` is `null`. If you change filters, start again without `after_id`. Accepts signed PostgreSQL `integer` values from −2,147,483,648 through 2,147,483,647, including zero and negative values. |

Combine supplied filters with `AND`. Omit a filter or bound when its parameter is absent. A record can satisfy a supplied filter only if it has a value in that field. Records with a missing value in an unfiltered field remain eligible. Return `422` with a message naming the offending parameter or pair for invalid values or a minimum greater than its maximum.

If a request includes an unknown query parameter, return HTTP `422` and identify the unknown parameter by name in the error detail.

Return records in ascending `person_id` order. With a cursor, select IDs strictly greater than `after_id`. Fetch up to `limit + 1` matches. Return up to `limit` items and set `next_after_id` to the last delivered ID if the extra row exists. The final page has a null cursor. An empty page returns `200` with `{"items": [], "next_after_id": null}`.

Use typed Pydantic models for the page and its items. The page has `items` and nullable `next_after_id`. Each item matches all 16 SQL columns by name, type, and nullability. Serialize decimal values as JSON strings to preserve their precision. Represent missing values as JSON `null`. [Table definition](../../../db/init/002_coffee_health_records.sql)

## Implementation

1. Define the Pydantic query and response models and the thin synchronous `GET /records` handler in `app/records.py`. Validate query parameters with FastAPI and Pydantic. Use the client instructions from the `after_id` row as its OpenAPI parameter description in `/docs`. The handler receives a pooled connection through the existing `get_conn` dependency in `app/db.py`, calls `fetch_records()` with the connection and validated parameters, and builds the response page and cursor from the returned rows. Register the route in `app/main.py` so it appears in `/docs`. [App entry point](../../../app/main.py) · [Database dependency](../../../app/db.py)
2. Define a typed `fetch_records()` function in `app/records_queries.py` that takes the connection, validated filters, cursor, and limit. Return the 16 fields from one SQL query with bound parameters that applies the documented filtering and pagination in PostgreSQL.
3. Give the candidate the verified behavior and trade-offs for a short addition to `NOTES.md`. Explain exact matching and inclusive ranges, how the cursor lets PostgreSQL seek from the last ID without counting earlier matches, and how the existing primary key and `(country, person_id)` index support ordered reads. Cover storage and insert costs for those indexes, possible extra row scans when filtering by sleep quality, stress level or any numeric range, and how the pool lends one connection per request with up to 10 connections per application process. [Scale requirements](../../../README.md#part-4--think-about-scale) · [Assessment notes](../../../NOTES.md)

## Planned verification

Use `TestClient` against local PostgreSQL with a small isolated fixture. Remove fixture data during cleanup and preserve the populated table and database volume.

| Check | Expected result |
| --- | --- |
| Filters and response | With all seven filters supplied, each can exclude a row independently. Country matching is case-sensitive, numeric bounds include their endpoints, and caffeine filtering works independently of coffee intake. Missing values in each filtered nullable field exclude the affected rows. Returned items include all 16 fields, use JSON `null` for missing values in unfiltered fields, and preserve decimal precision as JSON strings. |
| Pagination | Two pages with the same filters return matching IDs once in ascending order across gaps. Following the first page's cursor of `0` resumes strictly after ID `0`. The exactly full final page returns a null cursor. |
| Empty result | Send one request with no matches and assert HTTP `200` with `{"items": [], "next_after_id": null}`. |
| Validation | Use parameterized Pydantic query-model tests without a database for one-sided ranges, reversed and out-of-range bounds, non-finite values for decimal filters, and invalid sleep quality, stress level, limit and cursor values. Send one invalid HTTP request and assert `422` with a useful detail naming the offending parameter or pair. |
| Unknown query parameter | Send `GET /records?contry=Colombia`. Assert HTTP `422` and check that the error detail names `contry`. |
| Interactive API docs | After implementation, start `make dev` with the already populated local assessment database. In the [interactive API docs](http://localhost:8000/docs), confirm that the `after_id` description shows the client instructions. Execute `GET /records?limit=1` and confirm HTTP `200` with exactly one loaded record in `items`. [Delivery requirements](../../../README.md#what-to-deliver) |
| Project checks | Run `make test` and `make lint`. Record the results and explain any lint or typing exceptions. [Part 3 requirements](../../../README.md#part-3--tests-and-code-quality) |

## Progress and evidence

- [x] Candidate approved the API contract for implementation.
- [x] Worker verified the implementation. Results are recorded below.
- [x] Independent reviewer checked the implementation and verification results.
- [x] The original worker implemented and verified the unknown-parameter rule. The original independent reviewer checked the updated diff and results.
- [x] On 2026-12-09, the candidate approved the filtering and pagination notes in `NOTES.md` and gave final acceptance of EXP-0003.

### Observed results on 2026-12-09

The worker implemented the [route and Pydantic models](../../../app/records.py), the [parameterized PostgreSQL query](../../../app/records_queries.py), and [route registration](../../../app/main.py) on `assessment-solution`, based on `8f84053`.

| Check | Observed result |
| --- | --- |
| Database-independent validation | `uv run --offline --no-sync pytest tests/test_records_validation.py` passed all 53 cases. They covered defaults, one-sided bounds, reversed ranges, invalid categories, non-finite decimals, limits, and signed cursor boundaries. [Validation tests](../../../tests/test_records_validation.py) |
| TestClient against PostgreSQL | `uv run --offline --no-sync pytest tests/test_records_postgres.py` passed all 7 cases. Removing individual filters or bounds admitted the corresponding fixture rows. Checks covered case-sensitive matches, inclusive decimal endpoints, independent caffeine and coffee intake filters, all 16 response fields, and JSON strings and nulls. An unmatched country returned the empty page with HTTP 200. A reversed age range returned HTTP 422 and named both parameters. [Integration tests](../../../tests/test_records_postgres.py) |
| Cursor pagination | With the same filters and a limit of 2, the first page returned IDs `[-7, 0]` and cursor `0`. Using that cursor returned `[7, 15]` and a null cursor on the exactly full final page. A request after `-7` returned `[0, 7]`. |
| Project checks | `make test` passed all 130 tests. The GNU Make `lint` target passed Ruff checks, the format check on 31 files, and strict mypy on 22 source files. No lint or typing exceptions were needed. |
| Interactive API docs | Started the API with `make dev` and expanded `GET /records` in [Swagger UI](http://localhost:8000/docs). The displayed `after_id` instructions covered the first request, continuing with the same filters, stopping at a null cursor, and restarting after a filter change. Executing `GET /records?limit=1` returned HTTP 200 with one item, `person_id=1`, and `next_after_id=1`. A separate live request matched the first stored row across all 16 fields. |
| Database preservation | The PostgreSQL tests used isolated schemas and copies of the table definition. Before and after the suite, the public table contained 9,979 rows with IDs from 1 through 10,000. The fingerprint over all 16 columns in `person_id` order matched both times (`47ff4b25bdd6d7dd70c272ab92b4dbf2`). A final catalog query found zero remaining API or loader fixture schemas. |

PostgreSQL has B-tree indexes on `person_id` and `(country, person_id)`. For `after_id=5000` and a fetch limit of 51, `EXPLAIN` chose the primary-key index both for an unfiltered page and for a page restricted to Sweden. In the latter plan, PostgreSQL applied the country filter while scanning the primary key. The composite index also supports ordered reads within a country. The [pool configuration](../../../app/db.py) allows up to 10 connections per application process.

The independent reviewer matched the frozen five-file implementation diff to the working tree and checked it against the contract, schema, tests, and recorded results. That review found no defects or missing verification and took place before the candidate added the unknown-parameter rule.

### Unknown query parameters

The new endpoint test initially received HTTP 200 for `GET /records?contry=Colombia`. After the worker set `extra="forbid"` on [RecordsQuery](../../../app/records.py), the request returned HTTP 422. The error identified `contry` at `detail[0].loc == ["query", "contry"]`. The running API returned the same error when the request also included the supported `country=Colombia` parameter.

All eight [PostgreSQL TestClient cases](../../../tests/test_records_postgres.py) passed, including the regression and three exact-match searches with no results. A live request with a supported `country` filter and no matches also returned HTTP 200 with `{"items": [], "next_after_id": null}`. The final `make test` run passed all 131 tests. The GNU Make `lint` target passed Ruff checks, formatting on 31 files, and strict mypy on 22 source files. The 9,979 loaded rows retained the fingerprint recorded above, and zero fixture schemas remained.

The same independent reviewer compared the original and updated implementation diffs, checked the regression and verification results, and found no defects or missing evidence.
