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
  --auth-profile openai-codex:default \
  --model-transport openai-codex/gpt-5.4=sse \
  --validate
```

`--copy-auth` copies local model authentication into separate per-agent auth
directories. It never writes credentials into this repository. Existing output
configs require `--force`; the old file is backed up before replacement.
Generated configs and backups are written with owner-only `0600` permissions.
`--auth-profile` is optional and repeatable. It pins profile rotation in the
generated config, which is useful when a copied OAuth store also contains stale
profiles. Re-authenticate the provider if the selected profile itself is
expired.

`--model-transport` is also optional and repeatable. Use `sse` when a local
HTTP proxy does not forward OpenAI WebSocket traffic reliably; use `auto` when
the runtime has direct WebSocket access.

Activate the generated config explicitly:

```bash
export OPENCLAW_STATE_DIR=/path/to/openclaw-state
export OPENCLAW_CONFIG_PATH=/path/to/openclaw-state/openclaw.data-analysis.json
openclaw agents list --bindings
```

## Sandbox

Workers use an agent-scoped Docker sandbox with no network. The project is
mounted read-only at `/project`; only `data-analysis/runs` is mounted read-write
at `/runs`. OpenClaw's external-bind override is enabled only for these explicit
trusted project paths. Build the runtime image with:

```bash
./scripts/build_sandbox.sh
```

When the default Debian mirror is slow, select a mirror for that build only:

```bash
DEBIAN_MIRROR=http://mirrors.aliyun.com ./scripts/build_sandbox.sh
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

## Verified Runtime Path

The 2026-08-11 acceptance run verified direct sandbox execution for all four
workers, native Main-to-Planner spawning, and a four-worker fan-out through
OpenClaw 2026.3.28. The fan-out produced four accepted child sessions and four
successful completion events. See `docs/acceptance.md` for the complete test
boundary.
