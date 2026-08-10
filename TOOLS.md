# Notes for Skills

## Data Sources
- Primary DB: MySQL on localhost:3306
- Database: ip2
- User: openclaw
- Access path: use `scripts/query.sh`
- Password policy: never print or store the raw password in chat or this file

## SQL Safety Rules
- Allowed by default: SHOW, DESCRIBE, EXPLAIN, SELECT
- Never run by default: INSERT, UPDATE, DELETE, ALTER, DROP, TRUNCATE
- First inspect schema, then sample rows, then write the analysis query
- For every business question:
  1. clarify metric definition if ambiguous
  2. inspect relevant tables/columns
  3. show planned SQL briefly
  4. execute query
  5. summarize findings in plain language

## MySQL conventionss
- Use `127.0.0.1` and port `3306`
- Prefer explicit column names
- Add `LIMIT` for exploratory sampling
- For time filtering, confirm timezone/date field first