# Sign-in, roles and the audit log

Office OS knows who is calling in one of two ways.

| Who | How | Where it's set up |
|---|---|---|
| Scripts, CI, MCP clients | Named bearer token with scopes, optional expiry and owner | `office_os token add` |
| People in a browser | Single sign-on through an identity-aware proxy (OIDC or SAML at the proxy) | `OFFICE_OS_SSO=proxy` + `office_os role` |

## Scopes and roles

| Role | Scopes | Can |
|---|---|---|
| viewer | read | see health, tasks, events, briefs, approvals |
| operator | read, submit | also queue brain and mini worker tasks |
| approver | read, submit, approve | also approve or decline Duet requests |
| admin | read, submit, approve, admin | also export and verify the audit log |

A token is given scopes directly (`--scopes read,admin`). A person gets a role
by email or by group; the highest one wins. People with no role are refused,
so adding someone to a group in the identity provider never lets them in by
itself.

```
python3 -m office_os role set group office-admins admin
python3 -m office_os role set group office-ops operator
python3 -m office_os role set user cfo@example.com approver
python3 -m office_os role list
python3 -m office_os token add ci-bot --scopes read,submit --expires-days 90 --owner platform@example.com
```

## Single sign-on

Run an identity-aware proxy in front of Office OS (oauth2-proxy, Pomerium,
Cloudflare Access, an nginx/Envoy ingress with OIDC, or any SAML-capable
gateway) connected to your identity provider (Okta, Microsoft Entra ID, Google
Workspace, Keycloak, ...). Configure it to forward the signed-in user's email
and groups, and to add a shared secret header.

| Variable | Default | Meaning |
|---|---|---|
| `OFFICE_OS_SSO` | off | `proxy` turns single sign-on on |
| `OFFICE_OS_SSO_SECRET` / `_FILE` | required | 32+ characters, added by the proxy only |
| `OFFICE_OS_SSO_SECRET_HEADER` | `X-Office-OS-Proxy-Secret` | header carrying the secret |
| `OFFICE_OS_SSO_USER_HEADER` | `X-Forwarded-Email` | header carrying the email |
| `OFFICE_OS_SSO_GROUPS_HEADER` | `X-Forwarded-Groups` | comma-separated groups |
| `OFFICE_OS_SSO_TRUSTED_PROXIES` | `127.0.0.1/32,::1/128` | addresses the proxy connects from |
| `OFFICE_OS_ALLOWED_HOSTS` | none | public host names (Host and Origin checks) |

Office OS believes the headers only when the request comes from a trusted
proxy address and carries the secret. A forged header gets no identity, and
the refused attempt is written to the audit log as `sign_in`. With SSO on,
every `/api` read needs a signed-in person or a token, even on loopback, and a
browser write must carry an `Origin` that matches `OFFICE_OS_ALLOWED_HOSTS`.

`GET /api/me` shows who the server thinks you are.

## Audit log

Every write, every refused call and every remote read is one JSON line in
`<state>/audit.jsonl`, with who (token name or `sso:email`), transport, tool,
arguments (secrets hidden), result and time.

* **Tamper evidence.** Each line carries `prev` and `hash` (SHA-256), forming a
  chain. `office_os audit verify` (or `GET /api/audit/verify`, admin) reports
  the first edited or removed line. Removing lines from the very end can't be
  seen from the file alone, so ship the export to a SIEM for that.
* **Export.** `office_os audit export --format csv --since 2026-12-01` or
  `GET /api/audit/export?format=jsonl&since=...&until=...&who=...&tool=...`
  (admin). Exports are themselves audited.
* **Rotation and retention.** At 5 MB the live file moves to
  `audit-<UTC time>.jsonl`. Rotated files older than
  `OFFICE_OS_AUDIT_RETAIN_DAYS` (default 365, 0 = keep forever) are deleted.
  Verification continues across files and notes where retention cut the start.
