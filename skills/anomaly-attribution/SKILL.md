---
name: anomaly-attribution
description: Diagnose metric movements through time baselines, dimensional contribution analysis, experiment and strategy checks, seasonality, and external-context hypotheses.
---

# Anomaly Attribution

## Inputs

- Target metric, anomaly interval, comparison baseline, and business scope.
- Quality-checked time-series and dimensional query results.

## Procedure

1. Confirm the anomaly is real by checking logging completeness, metric
   definition changes, delayed data, and confidence bands.
2. Compare against adjacent periods and an appropriate seasonal baseline such
   as the same weekday or prior-year period when available.
3. Decompose the total change by major dimensions and rank absolute contribution
   rather than only percentage change.
   For additive metrics, use `{baseDir}/scripts/analyze_anomaly.py` to produce a
   deterministic first-pass decomposition.
4. Drill into the largest contributors until a concrete segment, event, or data
   issue is identified.
5. Check experiment launches, strategy changes, releases, incidents, holidays,
   and relevant external events in the same interval.
6. Separate evidence-backed causes from hypotheses requiring more data.

## Output Rules

- Write `analysis.json` with claims linked to registered evidence artifacts.
- Quantify how much of the overall movement each claimed contributor explains.
- Do not infer causality from temporal coincidence alone.
- Record unexplained residual change and all comparison limitations.
- Do not directly decompose a ratio metric. Query and decompose its numerator
  and denominator separately before explaining the ratio movement.

## Failure Handling

- If the baseline, current interval, or additive components are unavailable,
  return the missing dependency to Main and do not rank speculative causes.
