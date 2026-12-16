# Office OS: security overview

This page is for security reviewers. It describes how Office OS handles
identity, access, data and its own supply chain, and what it relies on you to
provide. Deployment steps are in [ADMIN.md](ADMIN.md); sign-in details are in
[IDENTITY.md](IDENTITY.md).

## Architecture in one paragraph

Office OS is a single Python process that serves a dashboard, an HTTP API and
an MCP endpoint. It reads the agent brain's SQLite database read-only, writes
new work only as files into the agents' inboxes, and keeps its own small state
(hashed tokens, role assignments, the audit log) in one directory with 0600
permissions. It makes no outbound connections of its own. Approving agent
actions goes through the agents' own approval tool (Duet), never by writing
their database.

## Identity and access

* **People** sign in through an identity-aware proxy connected to your IdP
  (OIDC or SAML at the proxy). Office OS accepts the proxy's identity headers
  only from addresses you list *and* only with a shared secret of at least 32
  characters, compared in constant time. Anything else is treated as
  anonymous.
* **Machines** (CI, scripts, MCP clients) use named bearer tokens. Tokens are
  stored as SHA-256 hashes, carry explicit scopes, and can expire and name an
  owner.
* **Least privilege by default.** Four roles map to scopes: viewer (read),
  operator (+ submit work), approver (+ decide approvals), admin (+ audit
  export). A person with no role assigned is refused, so membership in an IdP
  group grants nothing until an admin maps that group to a role.
* **Safe defaults.** The server listens on loopback only unless sign-in is
  configured; it refuses to start on a network address without it. Writes are
  off entirely when no sign-in method exists.

## Customers kept apart

One install can serve several customers (tenants). Each has its own office
data, tokens, roles and audit log in separate files, its own address prefix,
and MCP sessions that can't cross tenants. Unknown and hidden tenants give the
same answer. See [TENANTS.md](TENANTS.md).

## Upgrades

Upgrades follow a policy each customer sets (see [UPGRADES.md](UPGRADES.md)):
pinned versions, canary then general rings, approval by the approver role
(optionally by a second person), a maintenance window, a health check before
going live and one-step rollback. Release archives are downloaded over https
only, must match the SHA-256 in the feed or recorded when staged, and are
refused if they would write outside their own folder. Going live is an atomic
switch, so a failed upgrade leaves the running release untouched. Every step
is in the audit log.

## Web protections

* `Host` header allowlist against DNS rebinding.
* `Origin` checks on state-changing requests; browser sign-ins without an
  `Origin` are refused (CSRF).
* Rate limit on acting calls per caller.
* Request size limits on JSON bodies.

## Audit

* Every API and MCP tool call (reads included), every refused call, every
  refused sign-in and every audit export is written to an append-only JSON
  lines log with who, how they signed in, what, arguments (secrets redacted),
  result and duration.
* Each entry includes the SHA-256 hash of the previous entry. `office-os audit
  verify` reports the first edited, inserted or deleted line.
* Rotation by size and retention by age (default 365 days, configurable). When
  retention removes the oldest file, verification says so instead of failing.
* Export as CSV or JSON lines (admin only, and the export is itself audited).

## Data

* Office OS stores no task content of its own; it displays what the agent
  brain already holds. Its own state is credentials (hashed), roles and the
  audit log.
* Metrics expose counts only, never titles, prompts or results.
* Backups are checksummed archives with 0600 permissions; restore validates
  the archive and keeps the files it replaces.
* Deleting a deployment's data means deleting the state directory (or volume)
  and the agent brain's database.

## Hardening of the runtime

* Container: non-root user, read-only root file system, all capabilities
  dropped, `no-new-privileges`, health check, only the proxy publishes a port.
* systemd: `ProtectSystem=strict`, `ProtectHome`, `NoNewPrivileges`, empty
  capability set, private `/tmp`, `UMask=0077`.

## Supply chain and testing

* No third-party runtime dependencies (Python standard library only); CI fails
  if one is added.
* CI runs the test suite on every change, plus static analysis (Bandit),
  secret scanning (gitleaks) and a container smoke test that checks the image
  refuses unauthenticated network access and runs as non-root.

## Threat model summary

| Threat | Mitigation |
|---|---|
| Someone on the network calls the API | Loopback by default; network binding requires sign-in; per-scope checks on every call. |
| Forged identity headers | Accepted only from listed proxy addresses and only with the shared secret. |
| Over-broad IdP groups | Unmapped people and groups get no access. |
| Stolen machine token | Scoped, expiring, revocable; every use is audited with the token's name and owner. |
| Malicious web page in an admin's browser | Host allowlist, Origin checks, no CORS for credentials. |
| Insider edits the audit log to hide activity | Hash chain detects edits, inserts and deletions; export to an external SIEM for independent retention. |
| Agent acts without permission | Office OS cannot act on the outside world; approvals go through the agents' approval flow and need the approver role. |
| Tampered or broken release | SHA-256 must match before unpacking; unsafe archive paths refused; health check before going live; canary ring and soak time; one-step rollback that also holds the release for every office. |
| Upgrade nobody approved | Approve mode needs the approver scope; two-person rule available; every offer, approval and apply is audited. |
| Compromised dependency | No runtime dependencies; CI blocks new ones. |

## What you provide

* TLS termination (your proxy or load balancer).
* The identity provider and the proxy in front of Office OS.
* Host and network security, and backups of the volumes.
* Security of the agent brain and the model endpoint it uses.

## Reporting a vulnerability

See [SECURITY.md](../SECURITY.md).
