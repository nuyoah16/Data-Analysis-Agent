---
name: experiment-analysis
description: Evaluate treatment-control increment with explicit metric definitions, quality checks, confidence intervals, significance, and causal-boundary reporting.
---

# Experiment Analysis

## Inputs

- Approved experiment task from `plan.json`.
- Query result that has not failed `quality.json` checks.
- Explicit treatment, control, analysis unit, metric, and experiment window.

## Procedure

1. Verify randomization unit, exposure eligibility, sample exclusions, and metric
   denominator before computing effects.
2. Use `{baseDir}/scripts/analyze_experiment.py` for a two-group row-level CSV.
3. Report control and treatment sample size and mean, absolute uplift, relative
   uplift, 95% confidence interval, and two-sided p-value.
4. Inspect practical significance and data-quality warnings in addition to the
   p-value.
5. Write and register `analysis.json` following
   `data-analysis/contracts/analysis.schema.json`.

## Interpretation Rules

- Do not call a difference causal unless group assignment was randomized or a
  justified causal method is explicitly part of the plan.
- `p >= 0.05` means the analysis did not detect a significant difference; it
  does not prove that the effect is zero.
- If sample size, assignment balance, logging, or metric definitions are
  unreliable, return the limitation instead of forcing a conclusion.

## Failure Handling

- On invalid groups, non-numeric metrics, or failed quality checks, preserve the
  input reference and error in the attempt. Return the task to Main without an
  effect claim.
