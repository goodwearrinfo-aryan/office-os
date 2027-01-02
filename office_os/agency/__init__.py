"""Office's own automation suite: what the automation agencies sell, rebuilt here.

Every piece goes through one gate before it may run for real:

  built  -> verified (its tests ran and passed, and its comparison was scored)
         -> approved (the owner said yes, in their own words, on the dashboard)
         -> deployed (only an approved release can be marked deployed)

Pieces:
  store       a small JSON store with a cross-process lock (no database needed)
  checks      human checks: every action that reaches a person, books money or
              changes a record waits here for a yes
  releases    the deploy gate above
  brain       NVIDIA NIM chat client: Nemotron for quick calls, GLM Flash for hard
              ones, with a daily call cap and a token log
  whatsapp    WhatsApp Business agent that drafts, then asks a person
  accounting  bank-to-ledger reconciliation and Indian GST invoice checks
  pipelines   LLM agent pipelines with approval checkpoints, resumable
  n8n         self-hosted n8n: setup, monitoring, backups, security, upgrades
  migrate     Zapier and Make automations moved into n8n workflows
  sales       leads from every channel, scoring, replies, follow-ups, quotes,
              meetings, CRM cleanup, call notes, nudges and referrals
  d2c         COD checks, cart reminders, listing sync, stock, prices, copy,
              couriers, RTO risk and reorder reminders
  comparison  each piece scored against the agencies' public offerings

Standard library only, Python 3.9+. Nothing here sends, pays or posts by itself.
"""
