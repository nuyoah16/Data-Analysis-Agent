---
name: request-planning
description: Decompose a data-analysis request into metrics, definitions, dimensions, assumptions, dependencies, and executable tasks. Use for ambiguous or multi-step requests before querying data.
---

# Request Planning

## Inputs

- `request.json` following `data-analysis/contracts/request.schema.json`.
- Available metric definitions, table descriptions, and business context.

## Procedure

1. Restate the decision the analysis must support.
2. Identify the population, time window, treatment/control definition, metrics,
   denominators, dimensions, and exclusions.
3. Mark unresolved definitions as assumptions. Do not silently invent a metric
   definition.
4. Choose an analysis SOP such as experiment evaluation, anomaly attribution,
   funnel, cohort, or descriptive analysis.
5. Split work into tasks with explicit dependencies. Only independent tasks may
   run in parallel.
6. Write `plan.json` following `data-analysis/contracts/plan.schema.json`.

## Output Rules

- Each task has a stable `task_id`, assigned agent role, description, and list
  of dependency task IDs.
- A plan is not executable when a required metric definition or comparison
  group remains ambiguous. Return the ambiguity to Main for clarification.
- Do not execute SQL or state analytical conclusions in this skill.

## Failure Handling

- Return unresolved definitions and the blocked task IDs to Main. Do not mark
  the plan executable until required definitions are supplied.
