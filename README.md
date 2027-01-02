# Office OS

Office OS is the owner's side of the office agent system. The **office brain**
(the `office` repo) runs the agents and owns its SQLite database. The **mini
worker** (`~/ai-office`) answers prompts with a local model. Office OS sits on
top of both:

* a **dashboard** and **HTTP API** that show health, tasks, events, Duet
  approvals, the daily brief and the mini worker queue
* an **MCP server** (stdio and streamable HTTP) with tools, resources,
  prompts, scoped sign-in tokens, approvals through Duet and an audit log, so
  Claude Code or any MCP client can read the office, queue work and, with the
  owner's word, decide Duet requests. See [docs/MCP.md](docs/MCP.md).
* a **brain**: model calls to NVIDIA NIM (Nemotron 3.5 for everyday work,
  Kimi K3.1 Pro for hard thinking) with daily caps and a token log. See
  [docs/THINK.md](docs/THINK.md).
* **Dost's task list**: tasks with states, steps and questions, drafts that
  wait for the owner's yes (approving never sends), and one message to the
  owner per event. See [docs/DOST.md](docs/DOST.md).
* a **browser** the brain drives (Playwright, optional), with allowed sites,
  no passwords and a stop before anything that pays, sends or signs. See
  [docs/BROWSER.md](docs/BROWSER.md).
* an **agency suite** (`/agency`): WhatsApp agent, accounting, agent
  pipelines and a deploy gate, each waiting on a yes. See [docs/AGENCY.md](docs/AGENCY.md).
* a **front door** that hands new work to the brain and the mini worker
  through their file inboxes, the same way they already take work

It never writes the brain database (it opens it read-only). Approving and
declining go through Duet's own CLI and need the `approve` scope plus the
owner's words. It never trades, sends or deletes.
Standard library only, Python 3.9+.

## Licence: free to read, paid to use

Anyone may read this code on GitHub for free. Running, copying, changing,
hosting or selling it, for a business or for yourself, needs a paid licence
from Aryan Agarwal. To ask for one,
[open an issue](https://github.com/goodwearrinfo-aryan/office-os/issues/new).
Issues are public, so leave out anything private. The setup steps below are
for licence holders. The full terms are in [LICENSE](LICENSE).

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
`4747`). The office reports show Tailscale holding 4747 on the Mac mini; use
`OFFICE_OS_PORT=4748` or `serve --port 4748` there.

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
See [docs/IDENTITY.md](docs/IDENTITY.md).

## Several customers on one install

`office-os tenant add acme --tree /srv/acme/office` gives a customer its own
office, tokens, roles and audit log at `/t/acme/`. See
[docs/TENANTS.md](docs/TENANTS.md).

## Upgrades the company controls

`office-os upgrade policy` sets how an office moves to new releases: a pinned
version or line, a canary or general ring with a soak time, approval by an
approver (or automatic), a maintenance window, a health check and rollback.
Every step is audited. See [docs/UPGRADES.md](docs/UPGRADES.md).

## Run it for a team (Linux, Docker)

`deploy/docker/compose.yaml` runs Office OS behind oauth2-proxy so people sign
in with your identity provider; `deploy/systemd/office-os.service` is a
hardened unit for hosts without containers. `office-os backup` and
`office-os restore` cover state. See [docs/ADMIN.md](docs/ADMIN.md),
[docs/PRODUCT.md](docs/PRODUCT.md) and
[docs/SECURITY-OVERVIEW.md](docs/SECURITY-OVERVIEW.md).

## Run it as a service on the Mac

```
deploy/install.sh          # LaunchAgent com.aryan.office-os on 127.0.0.1:4748
deploy/install-notify.sh   # optional: desktop notices, checking every 300 seconds
deploy/uninstall.sh        # stop both and remove their plists
```

Writes and `/mcp` need a token: `python3 -m office_os token add NAME`. The
older single token still works: put a 32+ character token in a file only you
can read and set `OFFICE_OS_TOKEN_FILE` to it before running `install.sh`; the
token itself never goes into the plist.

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
[docs/MCP.md](docs/MCP.md) has the full list, how approving works, and how to
connect over stdio or HTTP.

## services/

Read-only manifest helpers carried over from the OpenAlice fleet office API
(git status and parity, provider health probes, the Polymarket paper-only
manifest). They are the owner's own tooling: they are not part of the
installed package or the container image. `services/init_polymarket.py` needs
the fleet's `entity` registry and only runs inside that repo.

## Tests

```
python3 -m pip install pytest
python3 -m pytest -q
```
