# Reporter Tools

- Shared runs are mounted at `/runs` in the sandbox.
- Project contracts are mounted read-only at `/project`.
- Shell execution is available only inside the no-network sandbox so the
  deterministic report renderer can run. Database, web, messaging, and session
  tools are unavailable.
