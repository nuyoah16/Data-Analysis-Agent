---
name: live-demo-workflow
description: Run the deterministic interview demo as four role-owned stages over mock SQLite data. Use only for explicit experiment or anomaly demo requests.
---

# Live Demo Workflow

## Supported Scenarios

- `experiment`: 80 mock users split between `fixed_task` and `algorithm`; the
  binary metric is `converted`.
- `anomaly`: baseline and current mock revenue split by `region` and `channel`.

State clearly that the source is mock SQLite data. Never describe it as MySQL,
Hive, production data, or a real business decision.

## Stage Contract

Each role executes exactly one stage with
`/project/examples/live_demo_stage.py`. All worker paths use `/runs`.

1. Planner:
   `python3 /project/examples/live_demo_stage.py plan --scenario <scenario> --runs-dir /runs`
2. SQL:
   `python3 /project/examples/live_demo_stage.py query --scenario <scenario> --run-id <run-id> --runs-dir /runs`
3. Analyst:
   `python3 /project/examples/live_demo_stage.py analyze --scenario <scenario> --run-id <run-id> --runs-dir /runs`
4. Reporter:
   `python3 /project/examples/live_demo_stage.py report --scenario <scenario> --run-id <run-id> --runs-dir /runs`

Do not manually recreate calculations or skip the stage command. A stage is
successful only when the command exits zero and its JSON contains the expected
`stage`, `run_id`, and `status: completed`. Return the complete JSON to Main.

## Main Orchestration

Use OpenClaw `sessions_spawn` with the explicit stage owner, `runtime:
"subagent"`, `mode: "run"`, and `sandbox: "require"`. Start the next stage only
after receiving the runtime completion event for the current child and checking
its JSON. Preserve the `run_id` returned by Planner for all later stages.

After Reporter completes, Main reads `<runs-dir>/<run-id>/final/report.md` and
returns a concise Chinese summary covering data source, quality status, method,
key result, limitation, and run id.

## Failure Handling

- Stop when a spawn is not accepted, a completion event reports failure, the
  command exits non-zero, JSON is missing, or the returned run id changes.
- Report the exact failed stage. Never turn a timeout or tool error into a
  successful demo result.
- Never reuse a completed run id. Planner creates a new run for every demo.
