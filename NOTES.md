# Assessment notes

I started this assessment by adapting a lightweight version of an agent workflow I developed for an earlier project. I’m sharing it to show one way I use AI tools in software development. You can find the details in the [development workflow](docs/agent-workflow.md).

## Database schema

I used one table for the coffee and health records, with the source ID as the primary key to keep one row per person. I made age and coffee intake required and allowed the other fields to be missing.

I set ranges for the numeric fields so the database can reject values that fall outside them. For example, sleep must be between 0 and 24 hours per night.

I added one index alongside the primary key. I chose `(country, person_id)` to help PostgreSQL find the next page of records for one country as the table grows.

See all column definitions and checks in the [completed schema plan](docs/plans/completed/EXP-0001-coffee-health-schema.md).
