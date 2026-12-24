# Agency suite

Office's own versions of what four Indian automation agencies sell, built
from scratch in `office_os/agency/`. No code, content or client work of
theirs was used; their offerings were read from their public pages only.

| Agency | What they sell (their own pages) |
|---|---|
| Satva Solutions | n8n and AI automation for accounting and ERP: AP/AR, invoices, bank reconciliation, close, expenses, reports; QuickBooks, Xero, Zoho Books, SAP, NetSuite, Odoo and more; hosted and supported |
| InfyOm Technologies | self-hosted n8n setup, monitoring, backups and upkeep; 300+ app integrations; voice and WhatsApp agents |
| AI Garage | n8n builds the client owns; a WhatsApp agent that asks a person before each action |
| RisonAI Tech | LLM agents and multi-agent systems, WhatsApp Business chatbots, RAG, custom CRMs, agent workflows with approval checkpoints |

## The rule: nothing runs without a yes

* **Human checks** (`checks.py`). Every action that reaches a person, books
  money or changes a record waits as a check. Deciding needs the person's own
  words, which are kept and audited. An approved check runs once; an old one
  expires after a day.
* **Deploy gate** (`releases.py`). A release moves built, verified (its tests
  passed and its comparison was scored), approved (the owner's words),
  deployed. The owner's rule, Dec 24 2026: deploy a piece only once it is
  better than the agencies'. So approving a release that isn't ahead is
  refused unless the owner overrides.
* **Dashboard** at `/agency` on the Office OS server: what waits on you, each
  release with its tests and its comparison, and today's model spend.

## The pieces

| Piece | What it does |
|---|---|
| `whatsapp.py` | WhatsApp Cloud API agent. Signed webhooks only, Meta's retries skipped, STOP opts out, answers only from the business's own notes, every reply waits for a yes (dashboard, or the owner texting `YES 12`). The owner can let named low-risk intents go out alone. Refuses free text outside the 24-hour window. Numbers masked everywhere. |
| `accounting.py` | Bank-to-books reconciliation from any CSV export: by reference, by amount and date, split payouts (one bank line = several book lines), then suggested journal entries for bank-only lines. Entries are never posted: each is a check, and approved ones export as CSV. GST: GSTIN check digit, CGST+SGST vs IGST, rates, totals, duplicate invoice numbers. |
| `pipelines.py` | JSON pipelines of brain, tool, approval and branch steps. Saved after every step, resumable after a restart, a brain-call budget per run, and a tool that writes can't run unless an approval step came before it. Ships a lead follow-up example. |
| `approvers.py` | Approve or decline from Telegram (bot webhook, secret header, allow-listed chats), Slack (slash command, signed and under 5 minutes old, allow-listed users) or email (reply to the notice; counts only with DKIM or SPF passing for the owner's own domain). Same words everywhere: `yes 12 send it`. |
| `n8n.py` | Runs a self-hosted n8n for you (automations 81). Checks health, groups failed runs per workflow and has the NIM brain explain each one in plain words, finds active workflows that stopped succeeding, backs every workflow up as JSON and says what changed between two backups, reviews the compose file and `.env` (and folds in n8n's own audit), writes a safe compose file and `.env` for a new instance, and spots newer n8n releases. Switching a workflow off, retrying a run, restoring, importing and upgrading each wait for a yes, and an upgrade takes a backup first. |
| `migrate.py` | Moves automations from Zapier or Make into n8n (automation 82). Reads a Make blueprint or a Zapier export and writes an n8n workflow, switched off: filters become IF nodes, routers and paths become branches, `{{1.email}}` and `{{123__email}}` become n8n expressions on the right node, and OpenAI-style steps move onto the NIM brain. The report says how many steps moved fully, which need a person, which logins to recreate and which expressions to check. Importing into n8n waits for a yes. |
| `sales.py` | Sales and leads (automations 1 to 10). Website, WhatsApp and Instagram leads in one list, merged by phone or email. A 0-10 score from plain rules, sharpened by the fast NIM model. A first reply drafted the moment a lead arrives. Follow-ups after 1, 3 and 7 days that stop when the lead answers. Free meeting slots, GST-correct quotes (CGST+SGST in state, IGST across), duplicate contacts found and merged, call notes with next steps, one nudge for a quiet quote, and referral codes with win rates. Every message and CRM change waits for a yes. |
| `d2c.py` | E-commerce and D2C (automations 22 to 30). COD confirmation by WhatsApp (a "no" asks to cancel), abandoned-cart reminders only to people who agreed to marketing, Shopify/Myntra/Meesho listings checked against one master, days of stock cover and reorder amounts, competitor undercuts, product copy checked against each marketplace's limits and banned claims, the cheapest courier for a pincode with volumetric weight and COD fees, return-to-origin risk, and reorder reminders with bought-together pairs. Messages, cancellations, listing changes and bookings wait for a yes. |
| `brain.py` | NVIDIA NIM: Nemotron for quick calls, Kimi for hard ones, a daily call cap and a token log. Key from `NVIDIA_API_KEY` only. |

## How they compare today

`python3 -m office_os.agency verify PIECE` runs the piece's tests, scores it
against `comparison.py` and records a release. A piece is ahead only when it
covers every feature the agencies list, adds something, and every test named
as proof passed.

| Piece | Tests | Verdict | Still missing |
|---|---|---|---|
| dashboard | 18 passed | **ahead**: covers all 3 of theirs, adds 3 | nothing |
| whatsapp | 15 passed | not ahead yet | voice agents |
| accounting | 10 passed | not ahead yet | ERP connectors (SAP, NetSuite, Sage, Odoo, Dynamics 365) |
| pipelines | 14 passed | **ahead**: covers all 6 of theirs, adds 2 | nothing |
| n8n | 25 passed | not ahead yet: covers 11 of their 12 and adds 7 | hosting it for the client (Satva hosts; ours runs on the client's own server) |
| sales | 11 passed | **ahead**: covers all 5 of theirs, adds 7 | voice booking (ours books by text); their pages list little detail |
| d2c | 10 passed | **ahead**: covers both of theirs, adds 7 | their pages name e-commerce and Shopify automation with no detail, so this is a thin comparison |

Where ours is already ahead: approvals in the owner's own words, single-use
approvals that expire, a deploy gate tied to tests, WhatsApp approvals by
text, opt-out and 24-hour-window rules built in, GST checks for India,
split-payout matching, and a hard rule that write steps need a yes.

## Run it

```
python3 -m office_os serve                     # then open /agency
python3 -m office_os.agency checks --status pending
python3 -m office_os.agency reconcile bank.csv books.csv --ask
python3 -m office_os.agency gst invoices.csv
python3 -m office_os.agency verify whatsapp
N8N_URL=https://n8n.example.in N8N_API_KEY=… NVIDIA_API_KEY=… \
python3 -m office_os.agency n8n-check          # on a timer: health, failures, backup
python3 -m office_os.agency n8n-run            # carry out the n8n checks you approved
python3 -m office_os.agency n8n-setup ./n8n --version 1.x.y --domain flows.example.in
python3 -m office_os.agency migrate blueprint.json --out ./moved --ask
WHATSAPP_APP_SECRET=… WHATSAPP_VERIFY_TOKEN=… WHATSAPP_TOKEN=… \
WHATSAPP_PHONE_NUMBER_ID=… WHATSAPP_OWNER_NUMBERS=91… NVIDIA_API_KEY=… \
python3 -m office_os.agency whatsapp-webhook   # behind HTTPS
TELEGRAM_BOT_TOKEN=… TELEGRAM_WEBHOOK_SECRET=… TELEGRAM_CHAT_IDS=… \
SLACK_SIGNING_SECRET=… SLACK_USER_IDS=… SLACK_WEBHOOK_URL=… \
python3 -m office_os.agency approvers          # /telegram and /slack, behind HTTPS
python3 -m office_os.agency notify             # on a timer: notices out, email answers in
```

The dashboard is compared with n8n's own human-in-the-loop approvals, which
is what the agencies build their approval steps on.

Keys live only in environment variables, never in this repo.

## One dashboard on a Hugging Face Space

`deploy/hf-space/` is a Gradio app with every piece on one page, in tabs:
Approvals (checks, releases, the comparison, model spend), WhatsApp agent,
Accounting (upload a bank statement and a books export to reconcile, or
invoices to check GST), Agent pipelines, n8n upkeep (check and back up now,
or upload a Make blueprint or Zapier export to convert) and Browser (the browser tool's
action log, read from `<state>/browser/actions.jsonl`). Make the Space
private, copy the three files in, and put keys in the Space's secrets.

### Keeping it awake while you're away

Free Spaces sleep when nobody opens them. `.github/workflows/keep-office-awake.yml`
runs free on this public repo every 30 minutes: it wakes the Space and calls
its `run_jobs` endpoint, which sends notices of new checks (Telegram, Slack,
email) and reads email answers. The Space stays the only writer of state.
It needs, in this repo's Actions settings, a secret `HF_TOKEN` (a Hugging Face
token that can read the Space) and a variable `SPACE_ID`
(e.g. `aryan11142/office-os-dashboard`). Scheduled workflows run from the
default branch, so it starts once this is merged.

### On a phone

The Space works in a phone browser, and it can be added to the home screen
as an app (the app serves a web-app manifest).
