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
