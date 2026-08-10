# OpenClaw Runtime

## Agent Topology

The runtime contains one user-facing Main agent and four isolated workers:

| Agent | Responsibility | Shell | Database | Sessions | User messaging |
| --- | --- | --- | --- | --- | --- |
| `main` | Route, review, progress, final response | No | No | Spawn allowlist | Yes |
| `planner` | Metric definitions and task graph | No | No | No | No |
| `sql` | Guarded read-only retrieval | Yes | Read-only | No | No |
| `analyst` | Quality, experiment, anomaly analysis | Yes | No | No | No |
| `reporter` | Evidence-bound report draft | Sandboxed | No | No | No |

Only Main is a channel target. Workers run through `sessions_spawn`, have
separate workspaces and auth directories, and cannot recursively spawn agents.

## Provisioning

Create role workspaces and a config while preserving an existing channel/model
configuration:

```bash
python3 scripts/provision_openclaw.py \
  --state-dir /path/to/openclaw-state \
  --base-config /path/to/openclaw-state/openclaw.json \
  --output-config /path/to/openclaw-state/openclaw.data-analysis.json \
  --feishu-allow-user <open-id> \
  --copy-auth \
  --validate
```

`--copy-auth` copies local model authentication into separate per-agent auth
directories. It never writes credentials into this repository. Existing output
configs require `--force`; the old file is backed up before replacement.

Activate the generated config explicitly:

```bash
export OPENCLAW_STATE_DIR=/path/to/openclaw-state
export OPENCLAW_CONFIG_PATH=/path/to/openclaw-state/openclaw.data-analysis.json
openclaw agents list --bindings
```

## Sandbox

Workers use an agent-scoped Docker sandbox with no network. The project is
mounted read-only at `/project`; only `data-analysis/runs` is mounted read-write
at `/runs`. Build the runtime image with:

```bash
./scripts/build_sandbox.sh
```

The SQL role may receive a read-only database connection at runtime. For this
demo, SQLite avoids credentials. A production deployment should place a query
proxy or credential broker between the agent and the warehouse instead of
exposing long-lived warehouse credentials to a shell-capable agent.

Verify effective policy after the Docker runtime is available:

```bash
openclaw sandbox explain --agent planner --json
openclaw sandbox explain --agent sql --json
openclaw sandbox explain --agent analyst --json
openclaw sandbox explain --agent reporter --json
```

## Dynamic Routing

Main decides whether a request is direct or delegated after planning. The task
graph can be converted into bounded parallel waves with:

```bash
python3 data-analysis/scripts/route_plan.py \
  --input data-analysis/runs/<run-id>/plan.json \
  --output data-analysis/runs/<run-id>/route.json \
  --max-concurrent 4
```

Unknown dependencies, cycles, unsupported roles, and invalid concurrency are
rejected before any worker is spawned.
