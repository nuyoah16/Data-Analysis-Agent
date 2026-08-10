# Acceptance Results

Acceptance was run on 2026-08-10 with OpenClaw 2026.3.28.

## Automated Verification

- 63 unit and integration tests pass.
- The committed multi-agent config passes `openclaw config validate`.
- A clean provision creates five isolated agent workspaces and separate auth
  directories without storing credentials in Git.
- The generated Feishu config uses a one-user DM allowlist and keeps group
  access disabled.

## Experiment Workflow

Run: `data-analysis/runs/acceptance-experiment-final/`

- 80 row-level observations passed required-column, missing-value, and duplicate
  checks.
- Fixed-task conversion: 10%; algorithm conversion: 40%.
- Absolute uplift: 30 percentage points; relative uplift: 300%.
- Two-sided p-value: 0.00195; 95% confidence interval: [0.1197, 0.4803].
- SQL, quality, analysis, review, report, progress, and metrics artifacts were
  produced; all three tasks reached `completed`.

## Anomaly Workflow

Run: `data-analysis/runs/acceptance-anomaly-final/`

- Revenue moved from 210 to 160, a decline of 50 or 23.81%.
- The largest region-channel contributor was `north / organic`, down 30 and
  explaining 60% of the total decline.
- The two-level contribution table, causal limitation, artifact hashes, and
  review records appear in the final report.

## Remaining Runtime Acceptance

Docker is not installed on the current machine. The image, no-network sandbox,
read-only project mount, role tool policies, and provisioning are implemented,
but live `sessions_spawn` execution inside containers has not been run. Feishu
credentials and routing are preserved in the generated local config, but no
test message was sent automatically to avoid unsolicited external actions.
