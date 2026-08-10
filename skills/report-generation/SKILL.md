---
name: report-generation
description: Generate a structured analysis report only from registered, quality-checked evidence and explicitly reviewed conclusions.
---

# Report Generation

## Inputs

- `request.json`, approved `plan.json`, registered SQL/query manifests,
  `quality.json`, `analysis.json`, and current `review.json` when present.

## Procedure

1. Verify every numerical claim has a registered artifact reference.
2. Lead with the decision-relevant conclusion, then show metric definitions,
   data scope, method, evidence, and limitations.
3. Distinguish observed facts, statistical inferences, and recommendations.
4. Include SQL and artifact references in an appendix rather than copying raw
   data into the narrative.
5. Use `{baseDir}/scripts/render_report.py` for the evidence-bound first draft,
   then improve readability without adding unregistered claims.
6. Write `report.md` inside the current attempt and register it for Main review.

## Hard Constraints

- Do not invent missing values, query results, significance, or business impact.
- Do not suppress failed or warning quality checks.
- Do not present association as causal effect.
- Reporter creates a draft. Only Main can approve and send the final report.

## Failure Handling

- Refuse report completion when required artifacts are absent, unregistered, or
  contradictory. List the missing evidence for Main instead of filling gaps.
