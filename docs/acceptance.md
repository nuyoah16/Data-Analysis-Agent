# Acceptance Results

Acceptance was run on 2026-08-11 with OpenClaw 2026.3.28, Docker 29.7.2,
and a Colima-backed Linux runtime on Apple silicon.

## Automated Verification

- 74 unit and integration tests pass in the project virtual environment.
- The committed multi-agent config passes `openclaw config validate`.
- A clean provision creates five isolated agent workspaces and separate auth
  directories without storing credentials in Git. Generated configs and
  backups have owner-only `0600` permissions.
- The generated Feishu config uses a one-user DM allowlist and keeps group
  access disabled.

## Live Multi-Agent Runtime

- The `data-analysis-agent-sandbox:bookworm` image builds and runs as a
  non-root user with Python, SQLite, PostgreSQL/MySQL clients, and `rg`.
- Worker containers run with `network: none`; the project mount is read-only
  and the run-artifact mount is writable.
- Planner completed a sandboxed write/read check. SQL and Analyst completed
  real sandboxed process executions. Reporter completed a write/read check.
- Main spawned Planner through OpenClaw's native `sessions_spawn` runtime and
  received its completion event.
- Main then accepted four independent Planner, SQL, Analyst, and Reporter jobs
  in one fan-out. All four workers returned their expected markers, and Main's
  transcript recorded four successful completion events.
- A concrete business request about the increment of algorithmic task scheduling
  completed a sequential Planner -> SQL -> Analyst -> Reporter workflow on an
  isolated channel-disabled gateway. The request did not contain demo or mock
  keywords. All workers executed their role-owned stage inside Docker, and Main
  returned the evidence-backed experiment result in Chinese.

## Experiment Workflow

Run: `data-analysis/runs/acceptance-experiment-final/`

- 4,000 row-level observations passed required-column, missing-value, and duplicate
  checks.
- Fixed-rule 24-hour task completion: 18.0%; algorithm completion: 21.5%.
- Absolute uplift: 3.5 percentage points; relative uplift: 19.4%.
- Two-sided p-value: 0.00543; 95% confidence interval: [0.0103, 0.0597].
- SQL, quality, analysis, review, report, progress, and metrics artifacts were
  produced; all three tasks reached `completed`.

## Anomaly Workflow

Run: `data-analysis/runs/acceptance-anomaly-final/`

- Revenue moved from 1,750,000 to 1,575,000, a decline of 175,000 or 10%.
- The largest region-channel contributor was `north / organic`, down 140,000 and
  explaining 80% of the total decline.
- The two-level contribution table, causal limitation, artifact hashes, and
  review records appear in the final report.

## Channel And Security Acceptance

- One clearly labelled Feishu progress message was delivered to the sole
  allowlisted user; no group message was sent.
- `openclaw security audit` reports 0 critical, 2 warnings, and 1 informational
  finding. The warnings concern trusted proxy configuration for a future
  reverse proxy and ineffective legacy node command names inherited from the
  base config; the current gateway remains loopback-only.
- The project-specific generated config was validated without replacing or
  restarting the existing OpenClaw service.

## User Acceptance Boundary

The outbound Feishu path is verified. A request initiated by the user from
Feishu and a real warehouse-backed analysis remain interactive acceptance
items; deterministic SQLite/CSV workflows cover the repository regression
suite without requiring enterprise credentials.
