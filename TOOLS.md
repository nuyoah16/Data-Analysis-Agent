# Notes for Skills

## Data Sources
- Primary DB: configured through `DB_TYPE` and `DB_CONNECTION`
- Access path: use `scripts/query.sh`
- Password policy: never print or store the raw password in chat or this file

## SQL Safety Rules
- Allowed: SHOW, DESCRIBE, EXPLAIN, SELECT, and read-only CTE queries
- Rejected by the query tool: writes, DDL, multiple statements, and known side-effect functions
- Database credentials must also be read-only; prompt and query validation are defense-in-depth only
- First inspect schema, then sample rows, then write the analysis query
- For every business question:
  1. clarify metric definition if ambiguous
  2. inspect relevant tables/columns
  3. show planned SQL briefly
  4. execute query
  5. summarize findings in plain language

## SQL conventions
- Prefer explicit column names
- The query runner enforces a maximum returned row count
- For time filtering, confirm timezone/date field first
