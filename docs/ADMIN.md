# Admin guide

How to install, configure, back up and upgrade Office OS for a team. For
sign-in, roles and the audit log see [IDENTITY.md](IDENTITY.md); for the MCP
server see [MCP.md](MCP.md).

## What runs where

Office OS is one process (`office-os serve`). It reads the office brain's
SQLite database read-only, drops new work into the brain's and the mini
worker's file inboxes, and keeps its own state (tokens, roles, audit log) in
one directory. It has no runtime dependencies beyond Python 3.9+ and makes no
outbound network calls of its own.

| Path | Variable | Default | Access |
|---|---|---|---|
| Office tree | `OFFICE_TREE` | `~/office` | read |
| Brain database | `OFFICE_BRAIN_DB` | `<tree>/brain/brain.db` | read-only (`mode=ro`) |
| Brain inbox | `OFFICE_BRAIN_INBOX` | `<tree>/brain/inbox` | write (new task files) |
| Reports | `OFFICE_REPORTS` | `<tree>/reports` | read |
| Mini worker | `MINI_OFFICE_ROOT` | `~/ai-office` | read, inbox write |
| Office OS state | `OFFICE_OS_STATE` | `~/.office-os` | read/write, 0600 files |

## Install

Running Office needs a paid licence. See [LICENSE](../LICENSE).

Install the office brain first (its own admin guide), then Office OS on the
same machine. Office OS shows what the brain does, so on its own its dashboard
is empty.

### Docker (Linux servers, recommended)

`deploy/docker/compose.yaml` runs Office OS behind
[oauth2-proxy](https://oauth2-proxy.github.io/oauth2-proxy/) so people sign in
with your identity provider. Only the proxy publishes a port; Office OS trusts
sign-in headers only from the proxy's address and only with the shared secret.

```
cd deploy/docker
mkdir -p secrets
python3 -c 'import secrets; print(secrets.token_urlsafe(48))' > secrets/sso_secret
python3 -c 'import secrets; print(secrets.token_urlsafe(24)[:32])' > secrets/cookie_secret
printf '%s' "$OIDC_CLIENT_SECRET" > secrets/oidc_client_secret
chmod 700 secrets && chmod 444 secrets/*   # the containers don't run as you, so the files must be readable; the folder keeps other users out
# edit oauth2-proxy.yaml (issuer, client id) and compose.yaml (host name, volumes)
# the brain's data: its compose file keeps it in the volume office_office-data
export OFFICE_TREE_HOST=$(docker volume inspect office_office-data -f '{{.Mountpoint}}')
docker compose up -d
docker compose exec office-os office-os role set group office-admins admin
docker compose exec office-os office-os doctor
```

`doctor` should end with "Ready." Three warnings are expected here: `host` and
`port`, because Office OS is running and the proxy has to reach it, and
`duet_cli`, because the image doesn't hold the brain's code. That last one
means the dashboard shows requests but can't decide them yet. Decide them in
the brain's container instead:

```
docker exec office-brain-1 python3 brain/duet.py approve 12 "yes, go ahead"
```

The container runs as a non-root user (uid 10001) on a read-only root file
system with all Linux capabilities dropped. State lives in the `state` volume.

### systemd (Linux, no containers)

Office OS runs as the brain's own user, `office`. The brain keeps its files
private to that user, so under any other user Office OS can't read them.

```
sudo python3 -m venv /opt/office-os/venv    # Ubuntu and Debian refuse a system-wide pip install
sudo /opt/office-os/venv/bin/pip install .
sudo install -m 0644 deploy/systemd/office-os.service /etc/systemd/system/
sudo install -d -m 0750 /etc/office-os
sudo tee /etc/office-os/env >/dev/null <<'EOF'
OFFICE_TREE=/var/lib/office
OFFICE_HOME=/var/lib/office
OFFICE_BRAIN_CONFIG=/etc/office/config.yaml
OFFICE_DUET_CLI=/opt/office/brain/duet.py
OFFICE_DUET_PYTHON=/opt/office/venv/bin/python3
EOF
sudo systemctl daemon-reload && sudo systemctl enable --now office-os
```

Those are the paths the brain's own Linux steps use. The last three lines let
people approve and decline from the dashboard, the API and MCP. Check the
result as that user, with the same settings:

```
sudo -u office env $(sudo cat /etc/office-os/env) OFFICE_OS_STATE=/var/lib/office-os \
  /opt/office-os/venv/bin/office-os doctor
```

The unit is sandboxed (`ProtectSystem=strict`, `NoNewPrivileges`, no
capabilities, `UMask=0077`). It may write only its own state and the brain's
`brain/` folder, which holds the inbox and the database that Duet's CLI updates
when someone decides a request.

### macOS (one person)

`deploy/install.sh` installs a LaunchAgent on `127.0.0.1:4748`. See the README.

## Configuration

| Variable | Default | Meaning |
|---|---|---|
| `OFFICE_OS_HOST` / `OFFICE_OS_PORT` | `127.0.0.1` / `4747` | Where to listen. Any non-loopback address needs sign-in configured or the server refuses to start. |
| `OFFICE_OS_ALLOWED_HOSTS` | (bind host only) | Comma-separated host names the dashboard is served under. Requests for other `Host` values are refused (DNS rebinding). |
| `OFFICE_OS_SSO` | `off` | `proxy` to trust an identity-aware proxy. See IDENTITY.md. |
| `OFFICE_OS_SSO_SECRET_FILE` | | File holding the 32+ character secret the proxy sends. |
| `OFFICE_OS_SSO_TRUSTED_PROXIES` | `127.0.0.1/32,::1/128` | Addresses sign-in headers are accepted from. |
| `OFFICE_OS_AUDIT_RETAIN_DAYS` | `365` | Delete rotated audit files older than this. `0` keeps everything. |
| `OFFICE_OS_TOKEN_FILE` | | Older single owner token, read from a file. Prefer named tokens. |
| `OFFICE_DUET_CLI` / `OFFICE_DUET_PYTHON` | | Where Duet's CLI lives, for approving and declining. |

## Accounts and access

```
office-os token add ci --scopes read,submit --expires-days 90 --owner platform@example.com
office-os token list
office-os token revoke ci
office-os role set group office-admins admin
office-os role list
```

## Audit log

Every tool call made through the API or MCP (reads included), every call
refused for lack of scope, every refused sign-in and every audit export is
recorded in `<state>/audit.jsonl`. Each line carries the hash
of the line before it, so an edited or deleted line is detected.

```
office-os audit verify                       # check the chain
office-os audit export --format csv --since 2026-12-01 --out audit.csv
```

Ship the CSV or JSON lines to your SIEM on a schedule, or point a log shipper
at the `audit*.jsonl` files (they rotate at 5 MB).

## Backup and restore

```
office-os backup --out /backups               # office-os-state-<UTC>.tar.gz, 0600
office-os restore /backups/office-os-state-20261216T120000Z.tar.gz
```

A backup holds tokens (hashed), roles and the audit log, with a checksum
manifest. Restore checks the manifest, refuses anything else in the archive,
and keeps the files it replaces as `*.before-restore`. Back up the office
brain's own database separately with SQLite's `.backup` command.

## Health and monitoring

* `GET /healthz` returns 200 while the process is up (used by the container
  health check).
* `GET /metrics` gives Prometheus text: checks, tasks by status, 24-hour
  throughput. Counts only, no task titles or prompts.
* `office-os doctor` checks paths, permissions and the brain database.

## Upgrades

Office OS keeps no schema of its own; state files are JSON and JSON lines.
To upgrade: take a backup, replace the package or image, restart. Roll back by
reinstalling the previous version; restore the backup only if state was
changed by hand.
