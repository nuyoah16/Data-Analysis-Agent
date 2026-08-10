# Review and Retry

## Deterministic Review Gate

Before semantic review, verify registered artifacts, checksums, required kinds,
quality status, conclusion evidence, and causal wording:

```bash
python3 data-analysis/scripts/review_gate.py \
  --run-dir data-analysis/runs/<run-id> \
  --task-id <task-id> \
  --attempt-id <attempt-id> \
  --require-kind quality \
  --require-kind analysis \
  --output data-analysis/runs/<run-id>/tasks/<task-id>/attempts/<attempt-id>/review/gate.json
```

The gate recommends `approve` or `revise`; Main remains responsible for metric
definitions, method suitability, business interpretation, and the final review
decision.

## Main Review Decision

Move the attempt and run into `review`, then record Main's decision:

```bash
python3 data-analysis/scripts/run_manager.py review-attempt \
  --run-id <run-id> \
  --task-id <task-id> \
  --attempt-id 001 \
  --decision revise \
  --issue "Metric denominator does not match the approved plan"
```

`approve` completes the attempt. `revise` records the review, returns the run
to `running`, and enables a child attempt. `reject` fails the task and run.

## Branch Retry

Create a child attempt without modifying the rejected result:

```bash
python3 data-analysis/scripts/run_manager.py create-attempt \
  --run-id <run-id> \
  --task-id <task-id> \
  --agent analyst \
  --parent-attempt 001 \
  --reason "Correct the denominator and rerun"
```

The child receives copies of the parent's inputs, SQL, data, analysis, and
report files plus the parent review under `inputs/`. Registered checksums make
subsequent changes explicit. The default maximum is two revisions per task.

## Report Rendering

After all required evidence passes review, generate a structured first draft:

```bash
python3 skills/report-generation/scripts/render_report.py \
  --run-dir data-analysis/runs/<run-id> \
  --output data-analysis/runs/<run-id>/final/report.md
```

The renderer refuses missing analysis, missing quality checks, failed quality,
missing checksums, tampered artifacts, and output paths outside the run.
