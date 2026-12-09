# Assessment notes

I started this assessment by adapting a lightweight version of an agent workflow I developed for an earlier project. I’m sharing it to show one way I use AI tools in software development. You can find the details in the [development workflow](docs/agent-workflow.md).

## Database schema

I used one table for the coffee and health records, with the source ID as the primary key to keep one row per person. I made age and coffee intake required and allowed the other fields to be missing.

I set ranges for the numeric fields so the database can reject values that fall outside them. For example, sleep must be between 0 and 24 hours per night.

I added one index alongside the primary key. I chose `(country, person_id)` to help PostgreSQL find the next page of records for one country as the table grows.

See all column definitions and checks in the [completed schema plan](docs/plans/completed/EXP-0001-coffee-health-schema.md).

## Loading and cleaning the data

I read the CSV one row at a time and sent valid rows to PostgreSQL in batches of 500. This let me process the file without keeping it all in memory. I fixed clear formatting issues, such as extra spaces, differences in capitalization for known categories, and `yes` or `no` in boolean fields. When a row was invalid, the loader reported its CSV line number and the reason, then continued. For example, it rejected a row that reported 25 hours of sleep per night.

The assessment left it up to me to decide how to handle repeated IDs. I kept the first valid row for each ID because the CSV had no date or version to show whether a later row was an update. If the first row was invalid, a later valid row with the same ID could still be loaded. This approach also works for larger files. I could read the CSV once, check for repeated IDs within each batch, and rely on PostgreSQL’s primary key to catch IDs already stored.

## Filtering and pagination

Clients can filter records by country, sleep quality, stress level, age, coffee intake, caffeine, and hours of sleep. A record must match every filter the client sends. For text filters, capital letters matter: `High` and `high` are different. For numbers, clients can set a minimum, a maximum, or both. An age range of 20 to 30 includes people aged 20 and 30.

I chose to report mistakes in filter names. For example, if someone sends `contry=Colombia`, the API returns `422` and points to `contry`. This helps them fix the typo. If they use `country` correctly and no records match, the API returns `200` with an empty list.

I return one page at a time, sorted by person ID. To get the next page, the client keeps the same filters and sends the `next_after_id` value back as `after_id`. This lets PostgreSQL start after the last ID on the previous page. I read one extra matching row to check whether there is another page.

The primary key helps PostgreSQL find records in ID order. The `(country, person_id)` index helps it do the same for one country. I kept the number of indexes small because each one takes space and adds work when loading data. Searches using other filters may need to check more rows. Each API process shares a pool of up to 10 database connections across requests.

## Testing

I used the same agent workflow for testing. One agent wrote and ran the tests while building the loader and API, and another agent reviewed them.

## Scalability

I designed the loader and API to work with larger amounts of data. The loader reads the CSV one row at a time and saves valid rows in batches, so the whole file never needs to fit in memory. It keeps the first valid row for each ID and skips later copies without keeping a list of every ID. The API returns one page at a time and uses the last ID to find the next page, so PostgreSQL can continue where it left off even as the table grows.
