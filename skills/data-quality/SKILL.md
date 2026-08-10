---
name: data-quality
description: Validate completeness, uniqueness, ranges, grouping balance, and analysis readiness of a query result before statistical analysis.
---

# Data Quality

## Inputs

- Registered query result and query manifest from the current attempt.
- Required columns and expected grain from `plan.json`.

## Procedure

1. Run `{baseDir}/scripts/profile_csv.py` for deterministic row, column, null,
   and duplicate checks.
2. Verify expected grain and primary-key uniqueness when a key is available.
3. Validate date coverage, group values, metric ranges, and denominator rules.
4. For experiments, check sample allocation, pre-period comparability when
   available, and whether users appear in multiple groups.
5. Write `quality.json` following
   `data-analysis/contracts/quality.schema.json` and register it.

## Decision Rules

- `fail`: required columns, valid rows, group definitions, or key constraints
  are missing. Downstream analysis must stop.
- `warn`: analysis can continue, but nulls, duplicates, imbalance, small samples,
  or limited coverage must appear in the final limitations.
- `pass`: all required checks pass. This does not certify causal validity.

## Failure Handling

- Register failed checks with evidence and stop dependent analysis tasks. Never
  silently drop invalid rows solely to make the quality status pass.
