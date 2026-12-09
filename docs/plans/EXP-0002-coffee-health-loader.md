# EXP-0002 — Coffee health CSV loader

Implement [Part 1, step 2](../../README.md#part-1--load-the-data-with-python) in [scripts/load_data.py](../../scripts/load_data.py). Use `uv run python scripts/load_data.py <csv_path>` and the existing [make load](../../Makefile) target with the repository's `DATABASE_URL` configuration. Verify the resulting database and summary as called for in Part 1, steps 3 and 4. The [accepted schema plan](completed/EXP-0001-coffee-health-schema.md#column-definitions) explains the types and bounds. The [table definition](../../db/init/002_coffee_health_records.sql) is the authority for what can be stored.

## Approved duplicate policy — first valid row wins

Validate the whole record before using its normalized integer `ID` to decide whether it is a duplicate. An invalid row is rejected even when its ID matches another row. It leaves that ID available to a later valid record. For an ID new to the table, keep the first valid occurrence in file order. Preserve any stored row, including when an incoming copy has different values. The export carries no date or version that would justify replacing stored values, and preserving them makes an unchanged rerun safe.

Report each duplicate with its original physical start line, its normalized ID, and a reason. A reason can identify an earlier valid candidate in the same chunk or a key conflict in the table. A table conflict can refer to a row already present when the run started or one inserted by an earlier chunk.

## Implementation order

1. **Read records and keep their source lines.** Open the file with `encoding="utf-8-sig"` and `newline=""`. Consume it in one pass with Python's `csv.reader` in strict mode so quoted commas, quotes and embedded newlines are handled by the CSV parser. Require all 16 [dataset column names](../../README.md#dataset) exactly once in the header and bind values by name. Stop and report why if the header is missing or invalid. Capture the reader's physical line count plus one before reading each record so a quoted multiline record is reported at its start line. Check each record's field count. If the reader raises a syntax error and the failed record's end is known, count that record as read and rejected, log its start line and reason, and resume at the next record.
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
| Country | Trim surrounding whitespace only and map blanks to SQL `NULL`. Preserve spelling, case, abbreviations and internal spaces. An exact country filter can distinguish `Sweden` from `SWEDEN`. |
| Fixed categories | Match listed labels case-insensitively to their stored spelling. |
| Cleaning count | Count a valid row once if trimming changed a field, a listed category needed its stored spelling, or a boolean word alias was used. Count it once even if several fields changed or the row is a duplicate. Exact `0` and `1` are ordinary boolean encodings. Converting ordinary numeric text or an already empty optional field to its stored value adds no cleaning. |

## Planned verification

The candidate reports that the local assessment database contains no information to preserve and approved using it for verification. Use the existing `db` service in the repository's local Compose project and the configured `DATABASE_URL` for `localhost:5433/coffee`. Before running any synthetic database fixtures, run `make db-reset` once in that project to recreate its database volume and apply the schema. This setup assumes the database still contains no information to preserve when the reset runs.

| Check | Procedure and evidence |
| --- | --- |
| Validation and accounting without PostgreSQL | Add focused loader unit tests and run them with `uv run pytest tests/test_load_data.py`. Cover numeric boundaries, exact decimals, nonfinite inputs and zero cups with a positive in-range caffeine value. Check required and optional blanks, `None` versus SQL `NULL`, valid and invalid categories, all accepted boolean forms and casing, rejection of `2` and `-1`, country preservation, and one cleaning count when multiple fields change. Exercise a BOM, quoted and multiline fields, physical start lines, empty records, wrong field counts and invalid headers. Use a malformed record with extra text after the closing quote of its last field, followed by a valid record. Verify that both count as read, the malformed record is rejected with its start line, and processing continues. Verify that an invalid record leaves a later valid record with the same normalized ID eligible. |
| Chunk and rerun behavior on local PostgreSQL | Verify both summary examples. Use a small chunk limit to test three valid copies of one normalized ID in one chunk and across chunks. Give the later copies different values. Also preload a separate ID whose values differ from the input. Run each fixture twice. Check each duplicate's line, ID and reason, reconcile the summaries and confirm that the first valid row and the preloaded row retain their values. Verify zero inserts on rerun. Trigger an unrecoverable input error after the first chunk writes and confirm rollback, a nonzero exit and absence of a success summary. Testing a forced database write failure is optional. Clean up all rows belonging to each independent case, including preloaded rows, after both passes for rerun fixtures and before starting another case. |
| Real CSV through the normal target | After fixture cleanup, confirm that `public.coffee_health_records` is empty. Time two `make load` runs on the same local database without a reset between or after them. Run `SELECT count(*) FROM public.coffee_health_records` before and after each load and record the counts, summaries and per-row reasons. Confirm each count increase matches `inserted`, reconcile all read rows, and account for every rejection and duplicate. Confirm zero inserts on the second run and leave the loaded dataset available. |
| Project checks | Run `make test` against the local `db` service and require it to pass. Run `make lint` and explain any remaining exceptions. Record the commands and exit statuses. |
| Scale | Limit planned performance measurements to the two `make load` runs with the real CSV and the default 500-row chunk limit. Record the chunk limit and the end-to-end wall-clock duration of each run, from command start to exit. Explain how the current chunk and largest parsed record bound Python memory. State the assumptions and trade-offs for tens of millions of rows, including database key checks and the cost of a single transaction. [Assessment scale requirements](../../README.md#part-4--think-about-scale) |

## Progress and evidence

- [x] Candidate approved keeping the first valid row for new IDs and preserving stored rows.
- [x] Candidate approved the boolean aliases, country handling and the count of rows that needed cleaning.
- [ ] Candidate completes design review of the plan.
- [ ] Worker implements the loader and records summaries, rejection and duplicate reasons, database reconciliation, the chunk limit and elapsed time for both real CSV runs, and the memory bounds and scale trade-offs.
- [ ] Independent reviewer checks the implementation and evidence. The candidate uses the observed results to write the loader portion of [NOTES.md](../../NOTES.md) and decides final acceptance. [Assessment workflow](../agent-workflow.md)
