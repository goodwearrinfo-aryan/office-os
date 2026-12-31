# Office: commands, settings and the API

The details that used to open the front page. They cover the paid parts, whose code anyone can read; see [LICENSE](../LICENSE) for what that allows.

## Quick start

```
python3 -m office_os status            # health at a glance
python3 -m office_os needs-you         # approvals, failed and stuck tasks
python3 -m office_os tasks --status FAILED
python3 -m office_os brain "Audit the screener" --category audit
python3 -m office_os mini "Summarise today's paper P&L" --type summary
python3 -m office_os result <id>       # the mini worker's answer
python3 -m office_os search "screener" # find brain tasks by text
python3 -m office_os digest            # one markdown page on the whole office
python3 -m office_os doctor            # setup checks
python3 -m office_os think "prompt" --level deep   # one call on NVIDIA NIM
python3 -m office_os dost board        # Dost's Tasks page
python3 -m office_os serve             # dashboard on http://127.0.0.1:4747
python3 -m office_os mcp               # MCP server on stdio
```

Connect an MCP client: `python3 -m office_os mcp-config` prints the exact
lines for Claude Code and Claude Desktop. Tokens for HTTP clients:
`python3 -m office_os token add NAME --scopes read,submit`.

## Where it looks

| What | Default | Override |
|---|---|---|
| Brain database | `~/office/brain/brain.db` | `OFFICE_BRAIN_DB` |
| Brain inbox | `~/office/brain/inbox/` | `OFFICE_BRAIN_INBOX` |
| Daily briefs | `~/office/reports/brief-YYYY-MM-DD.md` | `OFFICE_REPORTS` |
| Mini worker | `~/ai-office/data/office-inbox`, `office-outbox` | `MINI_OFFICE_ROOT` |
| Office tree | `~/office` | `OFFICE_TREE` |

If `~/office/brain/config.yaml` has a `paths:` block, its `db`, `inbox` and
`reports` are used before the defaults. Environment variables win over both.

## HTTP API

Server: `OFFICE_OS_HOST` (default `127.0.0.1`), `OFFICE_OS_PORT` (default
`4747`). If something else holds that port, set `OFFICE_OS_PORT` or use
`serve --port 4748`.

GET: `/api/health`, `/api/needs-you`, `/api/tasks?status=&limit=`,
`/api/tasks/<task_id>`, `/api/events?agent=&limit=`, `/api/brief`,
`/api/mini`, `/api/mini/<id>`, `/api/search?q=`, `/api/digest?hours=`,
`/api/agents`, `/api/throughput?hours=`, `/api/locks`, `/api/mini/stats`,
`/api/approvals?recent=`, `/api/rules`, `/api/audit?tool=&limit=`,
`/api/tools`. `/` is the dashboard: health, needs-you, Duet requests, your
rules, agents, the mini worker, recent tasks, the brief and Office OS's own
activity log.

POST (JSON, `Authorization: Bearer $OFFICE_OS_TOKEN`): `/api/brain/tasks`
`{"title", "body", "category"}` and `/api/mini/tasks` `{"prompt", "type",
"priority", "repeat", "chain"}`.

Safety: writes are off unless `OFFICE_OS_TOKEN` is set (32+ characters).
Listening on anything other than loopback needs a token, or the server refuses
to start, and in that mode every `/api/` read needs a token with the `read`
scope too (the dashboard asks for one and keeps it for that browser tab). On
loopback, requests with a non-localhost `Host` header are refused
(DNS rebinding).

## Teams: roles, single sign-on and audit export

Tokens can expire and name their owner; people can sign in through your
identity provider via an identity-aware proxy (`OFFICE_OS_SSO=proxy`) and get
a role (viewer, operator, approver, admin). The audit log is hash-chained,
exportable as CSV or JSON lines, and kept for `OFFICE_OS_AUDIT_RETAIN_DAYS`.
See [IDENTITY.md](IDENTITY.md).

## Several customers on one install

`office-os tenant add acme --tree /srv/acme/office` gives a customer its own
office, tokens, roles and audit log at `/t/acme/`. See
[TENANTS.md](TENANTS.md).

## Upgrades the company controls

`office-os upgrade policy` sets how an office moves to new releases: a pinned
version or line, a canary or general ring with a soak time, approval by an
approver (or automatic), a maintenance window, a health check and rollback.
Every step is audited. See [UPGRADES.md](UPGRADES.md).

## Run it for a team (Linux, Docker)

`deploy/docker/compose.yaml` runs Office OS behind oauth2-proxy so people sign
in with your identity provider; `deploy/systemd/office-os.service` is a
hardened unit for hosts without containers. `office-os backup` and
`office-os restore` cover state. See [ADMIN.md](ADMIN.md),
[PRODUCT.md](PRODUCT.md) and
[SECURITY-OVERVIEW.md](SECURITY-OVERVIEW.md).

## Notices and metrics

`python3 -m office_os notify` shows a macOS notice for each new Duet request,
task that failed in the last day, or task stuck in progress, once each (seen
items are kept in `~/.office-os/notified.json`). `--print` prints instead,
`--dry-run` lists what's new without marking it, `--every 300` keeps checking.
`deploy/install-notify.sh` runs it on a timer. It only reads.

`GET /metrics` (and `python3 -m office_os metrics`) gives the office's numbers
in Prometheus text format: checks, tasks by status, what needs you, 24-hour
throughput per agent, mini worker state. Counts only, no titles or prompts.

## MCP

22 tools split by scope (`read`, `submit`, `approve`), 6 resources and 3
resource templates under `office://`, 4 prompts, logging and completion.
[MCP.md](MCP.md) has the full list, how approving works, and how to
connect over stdio or HTTP.

## Tests

```
python3 -m pip install pytest
python3 -m pytest -q
```
