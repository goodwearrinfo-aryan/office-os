# Several customers on one Office OS

One Office OS can serve several offices: one per customer, or one per team in a
large company. Each **tenant** has:

* its own office: brain database, inboxes and reports (normally its own brain
  process, started with its own `OFFICE_HOME`)
* its own tokens, roles and audit log, in `<state>/tenants/<id>/`
* its own address: `/t/<id>/` for the dashboard, `/t/<id>/api/...`,
  `/t/<id>/mcp` and `/t/<id>/metrics`

Isolation comes from where data is kept, not from filters: a token or role made
for one tenant is not in any other tenant's files, an MCP session opened in one
tenant can't be used in another, and every call is written to that tenant's own
audit log. Unknown tenant ids and tenants you can't see get the same 404.

## Set up

```
office-os tenant add acme --tree /srv/acme/office --name "Acme Ltd"
office-os tenant add globex --tree /srv/globex/office
office-os tenant list

office-os --tenant acme role set group acme-office-admins admin
office-os --tenant acme token add acme-ci --scopes read,submit --expires-days 90
office-os --tenant acme audit export --format csv --out acme-audit.csv
office-os --tenant acme backup --out /backups/acme
```

Any command takes `--tenant ID` (or `OFFICE_OS_TENANT`). `office-os serve`
answers every tenant at once, so it takes none.

Run one brain per tenant, each with its own data folder, for example with the
office repo's compose file and `OFFICE_HOME=/srv/acme/office`.

## Hosted deployments

Set `OFFICE_OS_TENANTS_ONLY=1` so the unprefixed paths (`/`, `/api/...`,
`/mcp`) are switched off and nobody lands in a "default" office by mistake.
`/healthz` stays on for the load balancer.

Reads under `/t/<id>/` always need sign-in, even from the same machine.

With single sign-on, roles are per tenant: map each customer's own groups in
that tenant (`office-os --tenant acme role set group ...`). A person with a
role in one tenant has none in another unless it is given there too.

## Removing a tenant

`office-os tenant remove ID` takes it off the registry at once; its addresses
then answer 404. Its state folder (tokens, roles, audit log) is kept for the
record; delete `<state>/tenants/<id>/` and the tenant's office folder when the
retention period agreed with the customer has passed.
