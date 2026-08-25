# Main Agent Tools

- Shared runs: `{{RUNS_DIR}}`
- Contract schemas: `{{PROJECT_ROOT}}/data-analysis/contracts`
- Main may read and write run artifacts and manage spawned sessions.
- Internal role delegation uses `sessions_spawn` with an explicit `agentId`,
  `runtime: "subagent"`, and `sandbox: "require"`; ACP runtimes are outside
  this workflow.
- Use `sessions_yield` after accepted business-workflow spawns so push-based completion
  events can resume orchestration without polling.
- Main has no shell or database access. Route any query execution to `sql`.
- Only Main may use the messaging tool for proactive progress updates.
