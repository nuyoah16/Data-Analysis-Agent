# Feishu Progress Integration

The existing Feishu channel configuration is merged into the generated
multi-agent config outside Git. Main is the default channel target and the only
role with messaging permission. Planner, SQL, Analyst, and Reporter cannot send
messages to users directly.

## Restrict Direct Messages

Provision with an explicit Feishu `open_id` allowlist:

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

This changes only the generated config to `dmPolicy: allowlist`; the original
channel config and credentials remain untouched. Group access stays disabled
unless it is explicitly configured in the base config. Document, drive, wiki,
permission-management, and scope-diagnostic tools are disabled in the analysis
runtime. Role tool allowlists exclude other Feishu content operations; Main
retains channel messaging for progress delivery.

## Progress Events

Main sends concise updates for these stages:

- `started`: request accepted and run initialized.
- `planned`: metrics and task graph ready.
- `data_ready`: guarded SQL completed.
- `analysis_ready`: quality and analysis artifacts created.
- `analysis_approved`: Main review passed.
- `report_ready`: report draft ready for final review.
- `completed`: final report approved.

Sub-agents report status to Main through their session announcements and the
shared run artifacts. The deterministic demos persist the same event model in
`progress.jsonl`, which provides a testable fallback when no channel is active.
