# Specialized Data Analysis Skills

The main agent routes work to the smallest skill set that can satisfy the
request. Skills define the SOP; tools and scripts perform deterministic work.

| Skill | Use when | Primary artifact |
| --- | --- | --- |
| `request-planning` | A request needs metric, scope, or method decomposition | `plan.json` |
| `sql-query` | A plan requires database data | `query.sql`, query result, query manifest |
| `data-quality` | A new data artifact must be validated | `quality.json` |
| `experiment-analysis` | Two or more groups need increment evaluation | `analysis.json` |
| `anomaly-attribution` | A metric change needs dimensional attribution | `analysis.json` |
| `report-generation` | Reviewed evidence needs a user-facing report | `report.md` |
| `business-analysis-workflow` | A supported bundled business request needs end-to-end orchestration | full run directory |

Deterministic entry points are provided for guarded SQL execution, CSV quality
profiling, two-group experiment evaluation, and additive-metric contribution
decomposition. The original `data-analyst` skill remains as a broad reference
during migration; new orchestration should prefer the specialized skills above.
