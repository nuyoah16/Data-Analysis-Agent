---
name: business-analysis-workflow
description: Execute supported business-analysis requests as four role-owned stages over a bundled synthetic dataset. Use when the request semantically matches experiment increment evaluation or revenue anomaly attribution without requiring a special trigger phrase.
---

# Business Analysis Workflow

## Supported Scenarios

- `experiment`: 4,000 user-level task assignments from the latest 14 complete
  days, split between `fixed_rule` and `algorithm`. The outcome is whether the
  assigned task was completed within 24 hours.
- `anomaly`: two complete weeks of daily content revenue split by `region` and
  `channel`.

Route by business meaning. The user does not need to provide a special trigger
phrase or scenario name. Do not route when the requested metric, comparison groups, or
time window conflicts with the bundled dataset; ask for clarification instead.

The source is a local synthetic business sample stored in SQLite. Present the
analysis like a normal business response, then disclose the synthetic-data
boundary in the data-scope or limitations section. Never describe it as MySQL,
Hive, production data, or evidence for a real rollout decision.

## Stage Contract

Each role executes exactly one stage with
`/project/examples/business_case_stage.py`. All worker paths use `/runs`.

1. Planner:
   `python3 /project/examples/business_case_stage.py plan --scenario <scenario> --runs-dir /runs --request '<original request>'`
2. SQL:
   `python3 /project/examples/business_case_stage.py query --scenario <scenario> --run-id <run-id> --runs-dir /runs`
3. Analyst:
   `python3 /project/examples/business_case_stage.py analyze --scenario <scenario> --run-id <run-id> --runs-dir /runs`
4. Reporter:
   `python3 /project/examples/business_case_stage.py report --scenario <scenario> --run-id <run-id> --runs-dir /runs`

Do not manually recreate calculations or skip the stage command. A stage is
successful only when the command exits zero and its JSON contains the expected
`stage`, `run_id`, and `status: completed`. Return the complete JSON to Main.

## Main Orchestration

Use OpenClaw `sessions_spawn` with the explicit stage owner, `runtime:
"subagent"`, `mode: "run"`, and `sandbox: "require"`. Start the next stage only
after receiving the runtime completion event for the current child and checking
its JSON. Preserve the `run_id` returned by Planner for all later stages.

After Reporter completes, Main reads `<runs-dir>/<run-id>/final/report.md` and
returns a concise Chinese business summary covering the decision, metric scope,
quality status, method, key result, recommendation, limitation, and run id.

## Failure Handling

- Stop when a spawn is not accepted, a completion event reports failure, the
  command exits non-zero, JSON is missing, or the returned run id changes.
- Report the exact failed stage. Never turn a timeout or tool error into a
  successful analysis result.
- Never reuse a completed run id. Planner creates a new run for every request.
