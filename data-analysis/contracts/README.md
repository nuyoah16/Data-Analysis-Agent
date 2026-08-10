# Analysis Contracts

These JSON Schemas define the artifacts exchanged between the main agent and
specialized sub-agents.

| Contract | Producer | Consumer |
| --- | --- | --- |
| `request.schema.json` | Main | Planner |
| `plan.schema.json` | Planner | Main, SQL, Analyst |
| `route.schema.json` | Main routing policy | Main orchestrator |
| `manifest.schema.json` | Run manager | All agents |
| `quality.schema.json` | Analyst | Main, Reporter |
| `analysis.schema.json` | Analyst | Main, Reporter |
| `review.schema.json` | Main | Assigned sub-agent |

Contract version `1.0` is intentionally small. Add fields through a new schema
version when a change is not backward compatible.
