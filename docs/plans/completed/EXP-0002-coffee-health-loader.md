# EXP-0002 — Coffee health CSV loader

Implement [Part 1, step 2](../../../README.md#part-1--load-the-data-with-python) in [scripts/load_data.py](../../../scripts/load_data.py). Use `uv run python scripts/load_data.py <csv_path>` and the existing [make load](../../../Makefile) target with the repository's `DATABASE_URL` configuration. Verify the resulting database and summary as called for in Part 1, steps 3 and 4. The [accepted schema plan](EXP-0001-coffee-health-schema.md#column-definitions) explains the types and bounds. The [table definition](../../../db/init/002_coffee_health_records.sql) is the authority for what can be stored.

## Approved duplicate policy — first valid row wins

Validate the whole record before using its normalized integer `ID` to decide whether it is a duplicate. An invalid row is rejected even when its ID matches another row. It leaves that ID available to a later valid record. For an ID new to the table, keep the first valid occurrence in file order. Preserve any stored row, including when an incoming copy has different values. The export carries no date or version that would justify replacing stored values, and preserving them makes an unchanged rerun safe.

Report each duplicate with its original physical start line, its normalized ID, and a reason. A reason can identify an earlier valid candidate in the same chunk or a key conflict in the table. A table conflict can refer to a row already present when the run started or one inserted by an earlier chunk.

## Implementation order

1. **Read records and keep their source lines.** Open the file with `encoding="utf-8-sig"` and `newline=""`. Consume it in one pass with Python's `csv.reader` in strict mode so quoted commas, quotes and embedded newlines are handled by the CSV parser. Require all 16 [dataset column names](../../../README.md#dataset) exactly once in the header and bind values by name. Stop and report why if the header is missing or invalid. Capture the reader's physical line count plus one before reading each record so a quoted multiline record is reported at its start line. Check each record's field count. If the reader raises a syntax error and the failed record's end is known, count that record as read and rejected, log its start line and reason, and resume at the next record.
2. **Normalize and validate records in memory.** Match the table's integer ranges and measurement bounds, including the required `ID`, `Age` and `Coffee_Intake`. Convert decimal text directly to `Decimal` and check finiteness, bounds and exact PostgreSQL representability before binding it. Map empty optional values to SQL `NULL` and keep the category label `None` for a reported absence of health issues. A missing required value, an unknown fixed-category label, an invalid type or range, or a value the column cannot store is a row rejection. Report each rejection with its original start line and a field-specific reason. Apply the cleaning rules before checking for duplicates.
3. **Write valid rows in bounded, sequential chunks.** Start with a limit of 500 validated input rows per chunk, counted before deduplication. Rejected rows stay out of the chunk. Write any final partial chunk. Within each chunk, keep the first valid candidate for each normalized ID with its source line and classify later valid copies as duplicates. With one writer and one psycopg connection, send a parameterized bulk `INSERT` into `public.coffee_health_records` with `ON CONFLICT (person_id) DO NOTHING RETURNING person_id`. Match returned IDs to the unique candidates by ID. Count a candidate as inserted when its ID is returned, and report a duplicate when its ID is absent. The unique key handles matches in previous chunks and the preexisting table. Release each chunk after reporting and accounting for it. Use only the current chunk and counters in memory, with no global set of IDs, full-file staging or per-row database lookup.
4. **Commit and report.** Keep all chunk writes in one transaction. Stop if a CSV error leaves the record boundary uncertain, such as an unclosed quote at end of file. Also stop on invalid UTF-8, unreadable input or database errors. Roll back any open transaction on failure, report the error without credentials, and exit nonzero. Emit the successful load summary only after commit succeeds. If a connection fails during commit and leaves the outcome uncertain, report it and exit nonzero. The duplicate policy makes reruns safe.

In a local insert test with 10,000 synthetic rows, 500 was among the faster batch sizes.

### Summary accounting

| Counter | Meaning on a successful run |
| --- | --- |
| Read | Every data record with a known boundary, including syntax errors the reader reports without returning a row. Exclude the header and empty records (`[]` from `csv.reader`). Records with whitespace or empty fields still go through field-count and value checks. |
| Inserted (loaded) | Valid candidates whose IDs PostgreSQL returned and whose inserts committed. |
| Rejected | Records with recoverable CSV syntax errors, wrong field counts or invalid values. |
| Duplicated | Valid later copies within a chunk and valid candidates skipped by PostgreSQL's ID conflict check. |
| Rows that needed cleaning | Valid records that needed at least one change under the cleaning rules below, counted once per record. |

Reconcile `read = inserted + rejected + duplicated`. Rows that needed cleaning can overlap with inserted or duplicated rows.

Use five synthetic records to check the counts. Put an invalid record for ID `9` first, then three valid records for ID `9` and one valid record for ID `10`. With an empty table, expect five read, two inserted, one rejected and two duplicated. On an unchanged rerun, expect five read, zero inserted, one rejected and four duplicated.

For new ID `42`, use two otherwise valid rows with `Smoking` set to `1` and `YES` in that order. Expect two read, one inserted, one duplicate, zero rejected and one row that needed cleaning.

### Cleaning rules

Trim surrounding whitespace before parsing field values.

| Area | Rule |
| --- | --- |
| Booleans | Match `1`, `true`, `yes` and `y` to true, and `0`, `false`, `no` and `n` to false, ignoring case. Map blanks to SQL `NULL` and reject other values such as `2` or `-1`. |
| Country | Trim surrounding whitespace and map blanks to SQL `NULL`. Reject a trimmed value longer than 255 Unicode code points before checking for duplicate IDs. Preserve spelling, case, abbreviations and internal spaces. An exact country filter can distinguish `Sweden` from `SWEDEN`. |
| Fixed categories | Match listed labels case-insensitively to their stored spelling. |
| Cleaning count | Count a valid row once if trimming changed a field, a listed category needed its stored spelling, or a boolean word alias was used. Count it once even if several fields changed or the row is a duplicate. Exact `0` and `1` are ordinary boolean encodings. Converting ordinary numeric text or an already empty optional field to its stored value adds no cleaning. |

## Planned verification

The candidate reports that the local assessment database contains no information to preserve and approved using it for verification. Use the existing `db` service in the repository's local Compose project and the configured `DATABASE_URL` for `localhost:5433/coffee`. Before running any synthetic database fixtures, run `make db-reset` once in that project to recreate its database volume and apply the schema. This setup assumes the database still contains no information to preserve when the reset runs.

| Check | Procedure and evidence |
| --- | --- |
| Validation and accounting without PostgreSQL | Add focused loader unit tests and run them with `uv run pytest tests/test_loader_validation.py tests/test_load_data.py`. Cover numeric boundaries, exact decimals, nonfinite inputs and zero cups with a positive in-range caffeine value. Check required and optional blanks, `None` versus SQL `NULL`, valid and invalid categories, all accepted boolean forms and casing, rejection of `2` and `-1`, country preservation, and one cleaning count when multiple fields change. Exercise a BOM, quoted and multiline fields, physical start lines, empty records, wrong field counts and invalid headers. Use a malformed record with extra text after the closing quote of its last field, followed by a valid record. Verify that both count as read, the malformed record is rejected with its start line, and processing continues. Verify that an invalid record leaves a later valid record with the same normalized ID eligible. |
| Chunk and rerun behavior on local PostgreSQL | Verify both summary examples. Use a small chunk limit to test three valid copies of one normalized ID in one chunk and across chunks. Give the later copies different values. Also preload a separate ID whose values differ from the input. Run each fixture twice. Check each duplicate's line, ID and reason, reconcile the summaries and confirm that the first valid row and the preloaded row retain their values. Verify zero inserts on rerun. Trigger an unrecoverable input error after the first chunk writes and confirm rollback, a nonzero exit and absence of a success summary. Testing a forced database write failure is optional. Clean up all rows belonging to each independent case, including preloaded rows, after both passes for rerun fixtures and before starting another case. |
| Real CSV through the normal target | After fixture cleanup, confirm that `public.coffee_health_records` is empty. Time two `make load` runs on the same local database without a reset between or after them. Run `SELECT count(*) FROM public.coffee_health_records` before and after each load and record the counts, summaries and per-row reasons. Confirm each count increase matches `inserted`, reconcile all read rows, and account for every rejection and duplicate. Confirm zero inserts on the second run and leave the loaded dataset available. |
| Project checks | Run `make test` against the local `db` service and require it to pass. Run `make lint` and explain any remaining exceptions. Record the commands and exit statuses. |
| Scale | Limit planned performance measurements to the two `make load` runs with the real CSV and the default 500-row chunk limit. Record the chunk limit and the end-to-end wall-clock duration of each run, from command start to exit. Explain how the current chunk and largest parsed record bound Python memory. State the assumptions and trade-offs for tens of millions of rows, including database key checks and the cost of a single transaction. [Assessment scale requirements](../../../README.md#part-4--think-about-scale) |

## Progress and evidence

- [x] Candidate approved keeping the first valid row for new IDs and preserving stored rows.
- [x] Candidate approved the boolean aliases, country handling and the count of rows that needed cleaning.
- [x] Candidate approved the complete design on 2026-12-09 and authorized implementation on `assessment-solution`.
- [x] Worker implemented the loader in [scripts/load_data.py](../../../scripts/load_data.py), added [field validation tests](../../../tests/test_loader_validation.py) and [CSV and accounting tests](../../../tests/test_load_data.py) and ran the planned verification.
- [x] The independent reviewer reviewed the implementation and evidence, then rechecked the original worker's fixes. All three findings are resolved.
- [x] On 2026-12-09 the candidate accepted the final loader implementation and requested that EXP-0002 be archived. The candidate documented the cleaning and duplicate policy in [NOTES.md](../../../NOTES.md#loading-and-cleaning-the-data). [Assessment workflow](../../agent-workflow.md)

### Local database and input on 2026-12-09

The worker confirmed that `localhost:5433/coffee` belonged to the `python-fastapi-take-home` Compose project on Windows Docker Desktop (`desktop-linux`). Its `db` container was the sole consumer of `python-fastapi-take-home_pgdata`. Before the reset, the only application table was `notes`, with three starter rows. One `make db-reset` exited 0 and recreated the volume with the approved schema.

The real input was `data/coffee_health_raw.csv` (761,773 bytes, SHA-256 `aef77da16b17c77127f9ce49120c9b6bed7550f20095b9373ce807ed6c214c35`).

### Synthetic verification

Each tuple gives **read / inserted / rejected / duplicated / cleaned**. SQL counts include any preloaded row.

| Fixture | First pass | Second pass | SQL counts before, after first, after second, after cleanup |
| --- | --- | --- | --- |
| Invalid ID 9 record, three valid copies of ID 9, one ID 10 | 5 / 2 / 1 / 2 / 0 | 5 / 0 / 1 / 4 / 0 | 0 → 2 → 2 → 0 |
| ID 42 with `Smoking` values `1` and `YES` | 2 / 1 / 0 / 1 / 1 | 2 / 0 / 0 / 2 / 1 | 0 → 1 → 1 → 0 |
| Chunk size 2, three copies of ID 201, preloaded ID 202, final partial chunk | 5 / 2 / 0 / 3 / 0 | 5 / 0 / 0 / 5 / 0 | 1 → 3 → 3 → 0 |

All six fixture loads exited 0. SQL reads confirmed that ID 9 kept age 35, ID 42 stored `true`, and ID 201 retained the first record's age 21 and country `Sweden`. Preloaded ID 202 retained age 78, country `Finland` and coffee intake 4. ID 203 preserved `1e-16383` exactly. Each duplicate diagnostic identified its physical start line, normalized ID and reason.

In a fourth fixture the first chunk returned IDs 301 and 302. An unclosed quote starting on line 4 caused exit 1. The loader reported the fatal error, emitted no success summary, and a separate SQL query counted zero rows after rollback. The fixture outputs and cleanup counts are in [the local verification log](../../../temp/exp-0002-loader/fixtures.log).

### Real CSV loads

Both `make load` commands used the default limit of 500 valid input rows per chunk and exited 0. The timer covered command launch through exit, including diagnostics written to the local log. A separate PostgreSQL connection ran `SELECT count(*) FROM public.coffee_health_records` immediately before and after each command, outside the timer. The first count confirmed an empty table after synthetic fixture cleanup.

| Load | SQL count before | Read | Inserted | Rejected | Duplicated | Cleaned | SQL count after | Wall time |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| First | 0 | 10,012 | 9,979 | 21 | 12 | 50 | 9,979 | 1.627986 s |
| Unchanged rerun | 9,979 | 10,012 | 0 | 21 | 9,991 | 50 | 9,979 | 1.812679 s |

On the first load, 9,979 inserts + 21 rejections + 12 duplicates account for all 10,012 records. On the rerun, all 9,991 valid records matched stored IDs and the same 21 records failed validation. The 50 cleaned records on each run are included in the valid records. After the project tests, SQL still counted 9,979 rows available for Part 2. [Local counts and timing log](../../../temp/exp-0002-loader/real-loads.log)

### Rows skipped by the real loads

The following physical CSV lines were rejected on both runs. Values appear alongside their line numbers.

| Rejection reason | Source lines and input values |
| --- | --- |
| Age must be an integer | 816 (`thirty`), 1918 (`4O`, digit four and letter O), 3240 (`unknown`) |
| Age outside 18–125 | 1114 (`212`), 2128 (`150`), 6606 (`-3`) |
| Age is required | 1154 (empty) |
| Sleep hours outside 0–24 | 107 (`-1`), 3187 (`25.0`) |
| Sleep hours must be a decimal | 7089 (`seven`) |
| Wrong number of fields, expected 16 | 2659 (17 fields), 4869 and 7175 (13 fields each) |
| Unknown smoking value | 3388 (`-1`), 8226 (`2`) |
| Unknown gender | 4128 (`?`), 4380 (`N/A`) |
| Heart rate outside 1–250 | 5894 (`0`), 9872 (`350`) |
| BMI must be positive | 6803 (`0`) |
| BMI must be a decimal | 7902 (`n/a`) |

All 12 duplicates on the first run matched IDs inserted by an earlier chunk. Their physical lines and normalized IDs follow. The rerun logged the line and normalized ID of every valid record skipped because its key was already in the table. [First load output](../../../temp/exp-0002-loader/make-load-1.log) · [Rerun output](../../../temp/exp-0002-loader/make-load-2.log)

| Line | ID | Line | ID | Line | ID |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 3516 | 3338 | 7650 | 4729 | 9362 | 555 |
| 6309 | 5458 | 8087 | 6049 | 9373 | 4654 |
| 6939 | 5989 | 8480 | 620 | 9737 | 7494 |
| 7240 | 6115 | 9278 | 6748 | 9990 | 8789 |

### Test and lint results

The initial implementation passed 60 focused tests and all 62 project tests. The worker reran these commands after adding the three regression tests requested in review.

| Command | Exit | Result |
| --- | ---: | --- |
| `uv run pytest tests/test_load_data.py` | 0 | 63 database-independent validation, parser and accounting tests passed. [Focused pytest output](../../../temp/exp-0002-loader/review-focused-pytest.log) |
| `make test` | 0 | 65 tests passed, including the two existing API tests against the local database. [Project pytest output](../../../temp/exp-0002-loader/review-make-test.log) |
| `make lint` | 0 | Ruff checks passed, Ruff verified formatting on 18 files, and strict mypy passed on 10 source files. [Lint output](../../../temp/exp-0002-loader/review-make-lint.log) |

### Memory and throughput at larger sizes

The loader streams the file once. Python retains up to 500 validated rows and the current CSV record's fields and physical lines. The candidates keyed by ID, bound SQL parameters and returned IDs all fit within that same chunk. At a fixed row width, increasing the total number of records leaves the Python working set bounded. A wide or multiline record increases the space needed for a single record.

One bulk insert per chunk limits database round trips. PostgreSQL still probes the primary-key index for each candidate and maintains both the primary-key and country indexes for each new row. At tens of millions of records, throughput depends on row width, available memory for the indexes, storage and WAL throughput, and the volume of per-row diagnostics on duplicate-heavy runs. The single transaction makes a late input failure atomic across all chunks. It holds locks until commit and can leave substantial database cleanup after a large rollback. The measured durations apply to this local 10,012-record file.

### Independent review

The reviewer checked both verification scripts, the fixture assertions, both command timings and the saved output against the source CSV. Every rejected line and every duplicate line and normalized ID matched. An independent read-only SQL query counted 9,979 retained rows.

The reviewer reproduced three parsing defects on inputs outside the supplied file. A field exceeding Python's default CSV limit of 131,072 characters stopped the run, including when trimming the field would yield a valid age. The decimal parser accepted misplaced underscores such as `_1_.__5_` as `1.5`. The integer parser rejected a valid ID with 4,400 leading zeros. The orchestrator returned all three findings to the original worker for correction and regression tests.

The worker raised the CSV field limit during each read and applied the same limit when checking malformed record boundaries. Integers now pass a syntax check and lose leading zero padding before range checking. Numeric fields accept single underscores between digits, and reject misplaced underscores before conversion. All three regression tests failed on the original code and passed after correction. The wide-field check also passed on Windows with Python 3.12.10. [Before correction](../../../temp/exp-0002-loader/review-regressions-before.log) · [After correction](../../../temp/exp-0002-loader/review-regressions-after.log) · [Python 3.12 check](../../../temp/exp-0002-loader/review-csv-limit-python312.log)

The two measured loads preceded these parser corrections. A read-only replay of the supplied CSV confirmed identical ordered parser output for all 10,012 records, including source lines, normalized values, cleaning flags and rejection reasons. Both streams had SHA-256 `d2cf32591d8f44bf3d76d1b68c1fecdd623dc7035dc35ed5ab2a79e9e682ff0a`. The database writer stayed the same, and a final read-only SQL count returned 9,979. [Parser comparison](../../../temp/exp-0002-loader/review-parser-digest.log) · [Retained row count](../../../temp/exp-0002-loader/review-retained-sql-count.log)

On recheck, the same reviewer reran the three regression cases, independently recomputed the matching parser digest, and checked the final test, lint and SQL results. The reviewer closed all three findings and reported no outstanding verification gaps.

### Loader modules

The candidate requested a split by responsibility during final review. The [command](../../../scripts/load_data.py) reads the CSV path and database settings, calls the loader, and prints the outcome.

| Module | Responsibility |
| --- | --- |
| [csv_reader.py](../../../scripts/coffee_loader/csv_reader.py) | Checks the header, tracks physical source lines and handles CSV syntax errors. Passes complete rows to validation. |
| [validation.py](../../../scripts/coffee_loader/validation.py) | Defines the dataset columns and field rules. Converts raw values into typed records and tracks cleaning. |
| [records.py](../../../scripts/coffee_loader/records.py) | Defines the records, rejected rows and fatal error type shared between stages. |
| [postgres.py](../../../scripts/coffee_loader/postgres.py) | Runs the import transaction, writes batches, identifies duplicates and counts the outcomes. |

After the split, the parser produced identical output for all 10,012 real CSV records. The existing test cases needed only import updates. All 65 project tests passed, including 63 loader tests, and `make lint` passed. [Parser comparison](../../../temp/exp-0002-loader/module-split-parser-comparison.log) · [Tests](../../../temp/exp-0002-loader/module-split-make-test.log) · [Lint](../../../temp/exp-0002-loader/module-split-make-lint.log)

The direct script and module commands both displayed help. Running the direct script against PostgreSQL with a header-only CSV exited 0 with zero in every summary counter. SQL counted 9,979 records before and after. [CLI output](../../../temp/exp-0002-loader/module-split-cli.log) · [Database counts](../../../temp/exp-0002-loader/module-split-database-count.log)

The independent reviewer replayed the supplied CSV through the new modules using an in-memory insert callback. Both summaries and every diagnostic matched the original PostgreSQL runs in order (33 diagnostics on the first pass and 10,012 on the rerun). The reviewer reported no findings or verification gaps.

### Loader test organization

The candidate approved grouping the existing tests by responsibility. The validation module contains 49 cases covering individual field values. The loader module contains 14 cases covering CSV records, source lines, error recovery and summary counts. Both use the same [test helpers](../../../tests/loader_helpers.py). Pytest collected the same 63 case names and parameter combinations after the move.

The independent reviewer compared the test bodies, decorators and helpers with the original file and found no changes to the assertions or coverage. All 63 focused cases passed, all 65 project tests passed against the local database, and `make lint` passed. [Focused tests](../../../temp/exp-0002-loader/test-split-focused-tests.log) · [Project tests](../../../temp/exp-0002-loader/test-split-project-tests.log) · [Lint](../../../temp/exp-0002-loader/test-split-make-lint.log)

### Fresh database run after the module and test splits

The candidate authorized one more `make db-reset` on the existing local `coffee` database. The command exited 0, PostgreSQL 17.12 reported healthy, and SQL confirmed zero coffee records and three starter notes after initialization. [Reset output](../../../temp/exp-0002-loader/module-split-final/make-db-reset.log) · [Post-reset counts](../../../temp/exp-0002-loader/module-split-final/post-reset-check.log)

| Command | SQL count before → after | Read | Inserted | Rejected | Duplicated | Cleaned | Wall time | Exit |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| First `make load` | 0 → 9,979 | 10,012 | 9,979 | 21 | 12 | 50 | 1.611130 s | 0 |
| Second `make load` | 9,979 → 9,979 | 10,012 | 0 | 21 | 9,991 | 50 | 1.601871 s | 0 |

Each load used the default 500-row chunk limit. The complete output of each command matched its earlier run byte for byte, including every skipped line and reason. PostgreSQL retained all 9,979 records for Part 2. [Final verification log](../../../temp/exp-0002-loader/module-split-final/real-loads.log)

### Candidate's independent review findings

An additional review identified a country-size failure and a gap in the repository tests for duplicates and transaction rollback. The worker reproduced the import failure against an isolated copy of the actual table and indexes. On the local PostgreSQL 17.12 instance, one 3,000-byte country value produced a 3,016-byte index entry, exceeding the reported 2,704-byte limit. The loader exited with SQLSTATE `54000`, rolling back a valid row from an earlier chunk. A repeated-character value of the same length compressed and loaded successfully. The supplied CSV's longest trimmed country in a full-width row is 11 characters. [Local reproduction](../../../temp/exp-0002-loader/country-review/oversized-country-reproduction.log) · [PostgreSQL B-tree size limits](https://www.postgresql.org/docs/17/btree.html)

The candidate delegated the choice of a loader rule after verification. The loader accepts up to 255 Unicode code points after trimming. The longest English country or area name in the UN M49 table reviewed was 52 characters. At four UTF-8 bytes per code point, 255 code points occupy at most 1,020 bytes, leaving room for the person ID and index overhead on the local 8 KiB pages. This makes validation predictable even when a longer input would compress enough to fit. Oversized values are rejected in full and leave their IDs available to later valid rows. [UN M49 country and area names](https://unstats.un.org/unsd/methodology/m49/overview/) · [PostgreSQL encoding sizes](https://www.postgresql.org/docs/17/multibyte.html)

The field tests accept 255 ASCII or four-byte characters after trimming and reject 256. With the original 3,000-byte failure input on the corrected loader, PostgreSQL retained the preceding chunk, the loader rejected line 4, and the later valid copy of that ID was stored. The five-record fixture yielded four inserts and one rejection. Its rerun yielded four duplicates, one rejection and zero inserts. [Field tests](../../../tests/test_loader_validation.py) · [PostgreSQL regression tests](../../../tests/test_loader_postgres.py)

The PostgreSQL tests run under `make test` on the documented local setup. Each test clones the table, constraints and indexes into its own schema. They verify first-valid-row selection within and across chunks, preservation of preloaded values, zero inserts on rerun, and rollback after two IDs were returned from an earlier insert. All 70 project tests and `make lint` passed. The public table contained 9,979 rows before and after the suite, and all fixture schemas were removed. A read-only replay of the 10,012 real CSV records matched the earlier parser output. [Test run](../../../temp/exp-0002-loader/country-review/make-test.log) · [Lint](../../../temp/exp-0002-loader/country-review/make-lint.log) · [CSV comparison](../../../temp/exp-0002-loader/country-review/parser-comparison.log)

On recheck, the independent reviewer verified the four-byte character boundary, matched the full real CSV parser output, inspected the database tests and confirmed the retained count with read-only SQL. Both review findings are resolved.
