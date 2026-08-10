---
name: sql-query
description: Inspect database schemas, generate guarded read-only SQL, execute it through the project query runner, and register traceable query artifacts.
---

# SQL Query

## Inputs

- An approved task from `plan.json`.
- The task attempt workspace created by `run_manager.py`.
- Database connection supplied through `.env` or runtime environment variables.

## Procedure

1. Inspect relevant table structures before selecting columns or join keys.
2. Confirm metric numerator, denominator, time field, timezone, grouping grain,
   and partition filters.
3. Write SQL to `<attempt>/sql/query.sql` using explicit columns.
4. Execute only through `{baseDir}/../data-analyst/scripts/query.sh`.
5. Save query output under `<attempt>/data/` and record row count, columns,
   source tables, filters, and execution status in `query-manifest.json`.
6. Register SQL, result, and manifest with `run_manager.py register-artifact`.

## Hard Constraints

- Never execute INSERT, UPDATE, DELETE, DDL, multiple statements, or client
  commands.
- Never bypass the guarded query runner after it rejects a statement.
- Never place credentials in SQL, reports, logs, or registered artifacts.
- A successful database response is not proof of a correct metric definition.

## Failure Handling

- Preserve the rejected SQL and sanitized error in the attempt logs. Correct
  syntax or scope only when the approved plan supports the change; otherwise
  return the blocked dependency to Main.
