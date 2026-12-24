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
| `ledger.py` | Office's own double-entry ledger in paise: vouchers must balance, every posting waits for a yes and runs once, a locked month refuses new entries, posted receipts and bill payments settle their invoice or bill. |
| `connectors/` | Tally (XML server, or an XML file to import by hand), Zoho Books, QuickBooks Online, Xero, Odoo, ERPNext and Business Central: read invoices and bills, push approved journals (as drafts where the app has them). SAP, NetSuite, Sage and anything else through an n8n, Zapier or Make webhook. Secrets from environment variables only, https only, no redirects. |
| `invoices.py` | Invoice and bill capture from PDF, text or a photo (NIM vision). Code re-checks every figure the model reads: GSTIN check digit, GST maths, totals, and that the number is really on the page. Works with no model too, by rules. Duplicates flagged. Only clean documents go to Approvals. |
| `apar.py` | Receivables and payables aging, bank lines matched to open invoices and bills, reminders drafted for a yes (never sent from here), a pay plan for the cash that's free. |
| `close.py` | Month-end checklist: bank reconciled, nothing waiting, trial balance, late customers chased, bills booked, missing recurring costs accrued, depreciation, GST summary. The month locks only after a yes. |
| `expenses.py` | Expense claims against a policy (limits, receipts, age, duplicates, weekend meals), each claim and each reimbursement waits for a yes. |
| `reports.py` | Trial balance, P&L, balance sheet (Indian financial year), cash flow and a monthly GST summary for checking before filing. |
| `accounting_runner.py` | Once a person says yes, bookings, month locks and pushes into an app are done once, on their own (the Space runs it every minute; `python3 -m office_os.agency accounting-run` by hand). Approved reminders are listed for the owner to send; Office never sends them. A month closed in `close.py` or `books.py` is one lock. |
| `pipelines.py` | JSON pipelines of brain, tool, approval and branch steps. Saved after every step, resumable after a restart, a brain-call budget per run, and a tool that writes can't run unless an approval step came before it. Ships a lead follow-up example. |
| `approvers.py` | Approve or decline from Telegram (bot webhook, secret header, allow-listed chats), Slack (slash command, signed and under 5 minutes old, allow-listed users) or email (reply to the notice; counts only with DKIM or SPF passing for the owner's own domain). Same words everywhere: `yes 12 send it`. |
| `brain.py` | NVIDIA NIM: Nemotron 3.5 Lightning (`nvidia/nemotron-3.5-lightning-30b-a3b`) for quick calls, Kimi K3.1 Pro (`moonshotai/kimi-k3.1-pro`) for hard ones, falling back to the next model if NVIDIA retires one. A daily call cap and a token log. Key from `NVIDIA_API_KEY` only, trimmed, and hidden from every error. |

## How they compare today

`python3 -m office_os.agency verify PIECE` runs the piece's tests, scores it
against `comparison.py` and records a release. A piece is ahead only when it
covers every feature the agencies list, adds something, and every test named
as proof passed.

| Piece | Tests | Verdict | Still missing |
|---|---|---|---|
| dashboard | 18 passed | **ahead**: covers all 3 of theirs, adds 3 | nothing |
| whatsapp | 15 passed | not ahead yet | voice agents |
| accounting | 61 passed | **ahead**: covers all 8 of theirs, adds 8 | nothing |
| pipelines | 14 passed | **ahead**: covers all 6 of theirs, adds 2 | nothing |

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
invoices to check GST), Agent pipelines and Browser (the browser tool's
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
