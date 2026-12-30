# Office OS as an MCP server

Office OS is the one MCP front door to the office: the brain's tasks, agents and
events, Duet's requests, brief and rules, and the mini worker. It needs nothing
beyond Python 3.9+, and it is checked against the official MCP Python SDK client
over both transports.

## What a client gets

**Tools** (each needs one scope)

| Scope | Tools |
|---|---|
| `read` | `office_health`, `office_needs_you`, `office_tasks`, `office_task`, `office_search`, `office_events`, `office_brief`, `office_digest`, `office_agents`, `office_throughput`, `office_locks`, `office_approvals`, `office_approval`, `office_rules`, `office_audit`, `mini_queue`, `mini_result`, `mini_stats`, `crew_status`, `crew_jobs`, `crew_job`, `crew_reviews` |
| `submit` | `submit_brain_task`, `submit_mini_task`, `crew_queue_job` (they only queue work) |
| `approve` | `approve_request`, `decline_request` |

Dost's task list ([DOST.md](DOST.md)) adds:

| Scope | Tools |
|---|---|
| `read` | `dost_board`, `dost_task`, `dost_drafts`, `dost_outbox`, `dost_brief`, `dost_routines`, `dost_memory`, `dost_memory_recall`, `dost_memory_context`, `dost_review`, `dost_search`, `dost_chat_history`, `dost_handoff`, `dost_doctor`, `dost_docs`, `dost_doc`, `dost_crew_jobs`, `dost_practice` |
| `submit` | `dost_task_add`, `dost_task_note`, `dost_task_steps`, `dost_task_step`, `dost_task_ask`, `dost_task_wait`, `dost_task_block`, `dost_task_resume`, `dost_task_propose_done`, `dost_draft_add`, `dost_draft_edit`, `dost_draft_withdraw`, `dost_draft_sent`, `dost_outbox_ack`, `dost_sync_brain`, `dost_checkin`, `dost_remind`, `dost_reminder_end`, `dost_routine_add`, `dost_watch_add`, `dost_routine_set`, `dost_run_due`, `dost_memory_guess`, `dost_browse`, `dost_task_start`, `dost_doc_write`, `dost_research`, `dost_crew_hand`, `dost_crew_follow`, `dost_practice_run` |
| `approve` | `dost_task_answer`, `dost_draft_approve`, `dost_draft_decline`, `dost_task_close`, `dost_task_reopen`, `dost_remember`, `dost_memory_confirm`, `dost_memory_correct`, `dost_memory_forget`, `dost_browse_answer`, `dost_handoff_set` (each needs `owner_said`), `dost_say` (the owner's own message), `dost_practice_rollback` |

Every tool carries MCP annotations (read-only, idempotent) so a client can show
what it does before it runs, and object results come back as structured content.

**Resources**: `office://health`, `office://needs-you`, `office://brief/latest`,
`office://digest`, `office://agents`, `office://rules`, and the templates
`office://tasks/{task_id}`, `office://approvals/{id}`, `office://mini/results/{id}`.

**Prompts**: `morning_review`, `triage_failures` (hours), `decide_approval` (id),
`weekly_report`.

Also: `logging/setLevel` (acting calls are reported as log notifications on
stdio), and `completion/complete` for approval ids, task ids and hours.

## Handing jobs to the free crew

The `crew_*` tools make Office one connector for every client: Claude, ChatGPT, Codex or anything else that speaks MCP can see Office's free NVIDIA NIM crew and hand it work. `crew_status`, `crew_jobs`, `crew_job` and `crew_reviews` only read; `crew_reviews` gives a PASS or FAIL with reasons for every PR the crew reviewed. `crew_queue_job` (scope `submit`) queues a build job or a plan. A build job lists 1 to 6 files under `office_os/`, `tests/` or `docs/`. A worker writes those files, runs every test and opens a draft PR. A plan is a short build plan. Queueing never merges, deploys, sends, pays or deletes anything. Give each client its own token with only the scopes it needs, for example `office_os token add chatgpt --scopes read,submit`.

## Approving through Office OS

Office OS never writes `brain.db`. `approve_request` and `decline_request` run
the office's own `brain/duet.py approve|decline ID NOTE`, so Duet stays the only
writer of the approvals table and still logs the decision as a brain event.
Office OS adds three guards:

1. The connection needs the `approve` scope. Nothing has it by default.
2. `owner_said` is required: the owner's own words that decide the request.
   They go into Duet's note and the audit log.
3. The request must still be pending, checked before and after Duet runs.

Set `OFFICE_DUET_CLI` and `OFFICE_DUET_PYTHON` if Duet isn't at
`~/office/brain/duet.py` with its `.venv` beside it.

## Connect a client on the Mac (stdio)

Nothing listens on a port. Print the exact lines for this machine with:

```sh
python3 -m office_os mcp-config
```

Claude Code:

```sh
claude mcp add office-os --env PYTHONPATH=/path/to/office-os -- python3 -m office_os mcp
```

Claude Desktop, in `claude_desktop_config.json`:

```json
{"mcpServers": {"office-os": {"command": "python3", "args": ["-m", "office_os", "mcp"],
  "env": {"PYTHONPATH": "/path/to/office-os"}}}}
```

A stdio connection gets `read` and `submit`. Use `mcp --read-only` for read
only, or `mcp --scopes read,submit,approve` (or `OFFICE_OS_MCP_SCOPES`) to let
that client approve.

## Connect over HTTP (streamable HTTP)

Run the server (the LaunchAgent in `deploy/` does this on port 4748), then make
a token with only the scopes that client needs:

```sh
python3 -m office_os token add claude-code --scopes read,submit > ~/.office-os/claude-code.token
claude mcp add --transport http office-os http://127.0.0.1:4748/mcp \
  --header "Authorization: Bearer $(cat ~/.office-os/claude-code.token)"
```

- The token is printed once. Only its SHA-256 hash is kept, in
  `~/.office-os/tokens.json` (mode 600). `token list` shows names and scopes;
  `token revoke NAME` cuts that client off on its next call.
- Each MCP session belongs to the token that opened it and lasts up to a day.
- The older single `OFFICE_OS_TOKEN` still works and means `read,submit`. It
  never approves.
- Acting calls are limited to 30 a minute per token.
- Requests with a browser `Origin` other than localhost are refused, and on
  loopback a `Host` that isn't localhost is refused too (DNS rebinding).
- `GET /healthz` answers `{"ok": true}` with no office data and no sign-in.
- Bound to anything but loopback, the `/api/` reads need a `read` token as
  well, and those reads are logged under the token's name.

The server binds to 127.0.0.1. It refuses another address unless a token
exists. Reaching it from outside the Mac (a tunnel, Tailscale Funnel) is a
separate step for the owner to decide; Office OS doesn't open one.

## Audit log

Every MCP tool call, and every acting call from the HTTP API, is one JSON line
in `~/.office-os/audit.jsonl`: time, token name, transport, tool, arguments
(long text trimmed, secrets hidden), result and duration. Read it with
`python3 -m office_os audit` or the `office_audit` tool.

## Where `brain/duet_mcp.py` fits

The office repo has its own MCP server, `brain/duet_mcp.py`, with six Duet tools
and an OAuth passphrase sign-in for cloud clients. Office OS covers all six
(`office_needs_you`, `office_approval`, `approve_request`, `decline_request`,
`office_brief`, `office_rules`) plus the rest of the office, without the MCP SDK
or PyYAML. The suggested split: point local clients at Office OS, and keep
`duet_mcp.py` only while a cloud client needs its OAuth sign-in.
