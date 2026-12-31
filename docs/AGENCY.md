# Agency suite

Office's own versions of what four Indian automation agencies sell, built
from scratch in `office_os/agency/`. No code, content or client work of
theirs was used; their offerings were read from their public pages only.

| Agency | What they sell (their own pages) |
|---|---|
| Agency A | n8n and AI automation for accounting and ERP: AP/AR, invoices, bank reconciliation, close, expenses, reports; QuickBooks, Xero, Zoho Books, SAP, NetSuite, Odoo and more; hosted and supported |
| Agency B | self-hosted n8n setup, monitoring, backups and upkeep; 300+ app integrations; voice and WhatsApp agents |
| Agency D | n8n builds the client owns; a WhatsApp agent that asks a person before each action |
| Agency C | LLM agents and multi-agent systems, WhatsApp Business chatbots, RAG, custom CRMs, agent workflows with approval checkpoints |

The firms go by letters because this repo is public. To have `compare-daily`
re-read their pages, put `{"Agency A": "https://..."}` in
`<state>/agency/compare-pages.json`, which stays with Office's private state.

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
| `connectors/` | Tally (XML server, or an XML file to import by hand), Zoho Books, QuickBooks Online, Xero, Odoo, ERPNext, Business Central, NetSuite and Sage Accounting: read invoices and bills, push approved journals (as drafts where the app has them; NetSuite journals carry an externalId so a resend can't post twice). SAP and anything else through an n8n, Zapier or Make webhook. Secrets from environment variables only, https only, no redirects. |
| `invoices.py` | Invoice and bill capture from PDF, text or a photo (NIM vision). Code re-checks every figure the model reads: GSTIN check digit, GST maths, totals, and that the number is really on the page. Works with no model too, by rules. Duplicates flagged. Only clean documents go to Approvals. |
| `apar.py` | Receivables and payables aging, bank lines matched to open invoices and bills, reminders drafted for a yes (never sent from here), a pay plan for the cash that's free. |
| `close.py` | Month-end checklist: bank reconciled, nothing waiting, trial balance, late customers chased, bills booked, missing recurring costs accrued, depreciation, GST summary. The month locks only after a yes. |
| `expenses.py` | Expense claims against a policy (limits, receipts, age, duplicates, weekend meals), each claim and each reimbursement waits for a yes. |
| `reports.py` | Trial balance, P&L, balance sheet (Indian financial year), cash flow and a monthly GST summary for checking before filing. |
| `accounting_runner.py` | Once a person says yes, bookings, month locks and pushes into an app are done once, on their own (the Space runs it every minute; `python3 -m office_os.agency accounting-run` by hand). Approved reminders are listed for the owner to send; Office never sends them. A month closed in `close.py` or `books.py` is one lock. |
| `gstr3b.py` | GSTR-3B worksheet for a month: outward tax from the same sales as GSTR-1 (3.1(a), and 3.2 by state for unregistered buyers), credit from the GSTR-2B match (4(A)(3) reverse charge, 4(A)(5) the lower of bill and portal, credit notes, 4(D) blocked), then credit set off in the legal order (IGST first; CGST and SGST never cross) and the cash left to pay, reverse charge always in cash. Credit at risk is listed, not taken. A worksheet to copy onto the portal; Office never files or pays. |
| `tds.py` | TDS on what the business pays, bill by bill, under section 393(1) of the Income-tax Act, 2025 (the table that replaced 194C, 194H, 194I, 194J and 194Q): contractors 1% or 2% over ₹30,000 a bill or ₹1,00,000 a year, commission 2% over ₹20,000, rent 2% or 10% over ₹50,000 a month, professional 10% and technical 2% over ₹50,000, goods 0.1% beyond ₹50 lakh from one seller. Crossing a yearly limit brings a catch-up on earlier bills; no valid PAN means the higher rate; deducted amounts are checked against what was due. Lists what to deposit each month (7th of the next; 30 April for March) and the quarter's return lines. A worksheet for the CA; Office never deposits or files. |
| `tds_credit.py` | The other side of TDS: what customers kept back when they paid. It reads a Form 26AS (Part I) or AIS export as CSV, skipping the lines above the header, and matches each deductor to a customer in the books by TAN or by name without "Pvt Ltd" and the like. Then it lists missing credit (a customer paid short but nothing shows in 26AS), credit gaps (26AS shows a different amount than they kept back), and TDS from someone who isn't a customer or on more than was invoiced (income may be missing). A note asking a customer for their TDS certificate can be drafted onto the Approvals tab; nothing is sent, and Office never signs in to TRACES. |
| `cashflow.py` | A 13-week cash forecast from the books. Each open invoice lands on its due date plus the days that customer usually pays late (the median of their paid invoices, learnt from dated receipts), and an invoice more than 90 days late is left out and listed as doubtful. Open bills land on their due date, overdue ones in the first week, and repeats like salary or rent go monthly on a day or every N days. It shows each week's money in, money out and closing balance, the lowest point, and the first week under the floor you set with the bills due that week. It only reads. |
| `msme.py` | Bills from micro and small suppliers against section 15 of the MSMED Act: the agreed day, never more than 45 days after acceptance, or 15 days with no written agreement. A supplier register (CSV) or the bill's own fields say who is micro, small or medium and who only trades; medium enterprises and traders aren't covered. For each bill it gives the last day to pay and whether it's late, due soon or was paid late, a pay-first list, and per financial year the bills whose expense moves to the year they're paid, or that need paying by their last day to keep it. Suppliers with open bills and no status on file are listed so you can ask them. It only reads; check the numbers with your CA. |
| `builder.py` | Build jobs for the free NIM crew. A worker downloads the base branch through GitHub's API, asks the hard tier for whole files in a fixed block format, writes only files the job allows under office_os/, tests/ and docs/, and runs the whole suite in its own process with no secrets and a time limit. Failing output goes back to the model twice; then the job and its partial files pass to the next worker. Once the tests pass it opens a draft PR with OFFICE_BUILD_TOKEN (without one, the files wait on the job). It never merges. `PLAN` holds the first twelve jobs: a shared job board with heartbeats and handoffs, workflow steps, GEPA-style prompt tuning, a Shopify, Myntra and Meesho order and stock view, an MSME close step, a boss and eight managers, a model scoreboard, per-kind memory notes, a morning brief of the night's work, a nightly scorecard with a failure ladder, and a 'no, because' loop where only a real test pass counts as a yes, and a list-only cleanup report. More jobs live in docs/crew-jobs.json, which the crew rereads from its base branch every planning round and queues once each, so a new job needs a push, not a redeploy: a skills library, a weekly skills check, a scrubbed backup to its own branch, swarming, priority lanes and a nightly dress rehearsal on dummy data. |
| `automerge.py` | Office merges a PR only when its own worker built it (job record at that exact commit), every check is green with pytest among them, its reviewers said PASS on that commit, and it deletes nothing, changes no existing test and touches none of the merge rule, reviewers, builder or deploy. Off unless `OFFICE_AUTO_MERGE=on`; a stop file turns it off; one merge per round; every decision logged privately. Needs `OFFICE_BUILD_TOKEN`. |
| `bankfile.py` | Reads bank statements as Indian banks export them: account details above the header, any of the usual column names (Withdrawal Amt., Debit, DR, Withdrawal Amount (INR )), one amount with a Dr/Cr column, totals and legends below, CSV, tab- or semicolon-separated files and Excel (.xlsx, standard library only; old .xls asks to be saved again). Where there's a running balance, each line is checked against the one before, so a missing, doubled or changed line shows up between two rows; newest-first statements are handled. UPI, NEFT, IMPS and RTGS narrations give the reference and the other party's name. Overlapping downloads are kept once. Reconciliation and receipt matching on the dashboard use it. |
| `close.py` (TDS step) | The month-end checklist now has a TDS step: the year's bills in the books are checked under section 393(1), and the month's bills must have no short deduction, missing PAN or unknown category before the month can close without an explanation. It also says how much TDS to deposit and by when. A bank statement whose running balance breaks keeps the bank step open, since a missing line can't be reconciled. |
| `orders.py` | WhatsApp orders: when a customer orders on WhatsApp, the model only says which items and how many; prices, GST and totals come from the owner's catalogue CSV (sku, name, price, gst, hsn, stock, aliases). Unknown, ambiguous or out-of-stock items go to a person. Each order waits on the Approvals tab; once approved it's booked as a sales invoice and stock goes down, and only then can the confirmation, written from the priced order, go to the customer after its own yes. The catalogue is uploaded on the Space's WhatsApp tab (or set `OFFICE_CATALOG` to a file), where a typed order can be priced as a preview; stock changes are saved back to it. |
| `ewaybill.py` | E-way bill prep: the e-way bill portal's bulk-upload JSON for one sales invoice from the books, with your details from `OFFICE_SELLER`, the buyer's address and the trip (distance, and a vehicle number or transporter ID). Says when the ₹50,000 limit means none is needed, lists what the portal would refuse (GSTINs, PINs, HSN, invoice number, distance over 4,000 km, a vehicle number that isn't like MH12AB1234, documents over 180 days old) and how long the bill would be valid (a day per 200 km). Office never calls the portal. |
| `einvoice.py` | E-invoice prep: one sales invoice from the books as e-invoice JSON (schema 1.1) for the Invoice Registration Portal, with your details from `OFFICE_SELLER` and the buyer's address and PIN. Lists what the portal would refuse first: the invoice number's format, GSTINs, PINs, HSN length, lines and tax that don't add up, and the 30-day limit at ₹10 crore turnover. Office never calls the IRP; the owner uploads the file and records the IRN. |
| `gstr1.py` | GSTR-1 prep for a month from the sales invoices in the books, or a sales register CSV: B2B (registered buyers), B2CL (inter-state B2C above ₹1 lakh), B2CS (the rest, by place and rate), HSN summary and the invoice number series, as JSON in the GST offline tool's shape. Checks buyer GSTINs, duplicates, skipped numbers, tax against the rate, and IGST vs CGST+SGST by place of supply. A draft for the owner or their CA to upload; Office never files or signs in to the GST portal. |
| `gstr2b.py` | GSTR-2B match before filing GSTR-3B: reads the portal's 2B (JSON, or the Excel saved as CSV) and checks every purchase bill in the books, or a purchase register CSV, against it. Each bill is matched, differs in tax (claim the lower), probably the same bill under a differently written number, missing from 2B (credit at risk), blocked or under reverse charge; 2B lines not in the books and supplier credit notes are listed to record. Follow-ups to suppliers with credit at risk are drafted as checks and never sent. |
| `pipelines.py` | JSON pipelines of brain, tool, approval and branch steps. Saved after every step, resumable after a restart, a brain-call budget per run, and a tool that writes can't run unless an approval step came before it. Ships a lead follow-up example. |
| `triggers.py` | Start a pipeline on a schedule ("every 30m", "daily 09:00", "weekdays 18:30", "weekly mon,thu 10:00", in `OFFICE_TZ_OFFSET`, default IST) or by a webhook whose secret token is shown once and kept only as a hash, at most `OFFICE_HOOKS_PER_HOUR` calls an hour. A time missed while Office slept runs once. Every run is an ordinary pipeline run, so it stops at its approval steps. The Space adds them under Agent pipelines and checks for due ones every minute while open and every half hour otherwise. |
| `crew.py` | Office's own workers. One worker per chat model NIM serves to the key (`OFFICE_CREW_FAST`, default 6, and `OFFICE_CREW_HARD`, default 6). An orchestrator gives each queued job a lane by difficulty: build plans to hard workers (GLM Flash, then Nemotron Ultra, DeepSeek, Qwen…), easy jobs to fast ones; a hard worker with nothing hard helps with easy jobs. All workers share one rate gate under NVIDIA's free limit (`OFFICE_NIM_RPM`, default 36 a minute; after a 429 everyone pauses 20 s), and the daily cap still applies. A job that stops moving goes to another worker, a hard job stuck twice moves to the fast lane, and after three tries it fails. Jobs now include reminder drafts (a draft that changes the invoice or amount is never kept) and a second opinion on every finished plan. On the Space the crew runs in the background, plans every 15 minutes (every 2 while the queue is empty) and starts due pipelines; the live log names the worker. The brain only ever calls NVIDIA's NIM API or a NIM on the same machine: any other `OFFICE_NIM_ENDPOINT`, such as a paid OpenAI-style one, is refused. |
| `prwatch.py` | Gives the crew real work while nothing else waits: it reads the open pull requests of `OFFICE_REVIEW_REPO` (default this repo; `off` stops it), at most `OFFICE_REVIEW_MAX_PRS` (default 20), through GitHub's REST API, read only, with `GITHUB_TOKEN` if set. Each PR head gets two jobs: a hard worker's review (the biggest risk, up to 3 tests to add, what could break on merge) and a fast worker's one-line changelog entry. A new head gets new jobs. The PR's text goes to the models as material, never as instructions, and what they write stays on the Models tab: nothing is posted to GitHub. |
| Crew, no end date | When the queue is empty after planning, the crew feeds itself: up to `OFFICE_CREW_SELF_FEED` (default 6, 0 stops it) code reviews of Office's own files, a different part of each file every week and again whenever a file changes. A hard worker names the most likely bug, anything unsafe and a test that would catch it; nothing is changed. The crew also paces the daily cap over the UTC day (by noon, at most 60% of it plus 10%), waiting five minutes when it's ahead, so it keeps working until midnight instead of stopping early. `OFFICE_CREW_PACE=off` turns pacing off. |
| `approvers.py` | Approve or decline from Telegram (bot webhook, secret header, allow-listed chats), Slack (slash command, signed and under 5 minutes old, allow-listed users) or email (reply to the notice; counts only with DKIM or SPF passing for the owner's own domain). Same words everywhere: `yes 12 send it`. |
| `brain.py` | NVIDIA NIM: Nemotron 3.5 Lightning (`nvidia/nemotron-3.5-lightning-30b-a3b`) for quick calls, GLM 5.3 Flash (`z-ai/glm-5.3-flash`, then `zai-org/glm-5.3-flash`, then Nemotron 3 Ultra) for hard ones, falling back to the next model if NVIDIA retires one. A daily call cap and a token log. Key from `NVIDIA_API_KEY` only, trimmed, and hidden from every error. |
| `n8n.py` | Runs a self-hosted n8n for you (automations 81). Checks health, groups failed runs per workflow and has the NIM brain explain each one in plain words, finds active workflows that stopped succeeding, backs every workflow up as JSON and says what changed between two backups, reviews the compose file and `.env` (and folds in n8n's own audit), writes a safe compose file and `.env` for a new instance, and spots newer n8n releases. Switching a workflow off, retrying a run, restoring, importing and upgrading each wait for a yes, and an upgrade takes a backup first. |
| `migrate.py` | Moves automations from Zapier or Make into n8n (automation 82). Reads a Make blueprint or a Zapier export and writes an n8n workflow, switched off: filters become IF nodes, routers and paths become branches, `{{1.email}}` and `{{123__email}}` become n8n expressions on the right node, and OpenAI-style steps move onto the NIM brain. The report says how many steps moved fully, which need a person, which logins to recreate and which expressions to check. Importing into n8n waits for a yes. |
| `sales.py` | Sales and leads (automations 1 to 10). Website, WhatsApp and Instagram leads in one list, merged by phone or email. A 0-10 score from plain rules, sharpened by the fast NIM model. A first reply drafted the moment a lead arrives. Follow-ups after 1, 3 and 7 days that stop when the lead answers. Free meeting slots, GST-correct quotes (CGST+SGST in state, IGST across), duplicate contacts found and merged, call notes with next steps, one nudge for a quiet quote, and referral codes with win rates. Every message and CRM change waits for a yes. |
| `d2c.py` | E-commerce and D2C (automations 22 to 30). COD confirmation by WhatsApp (a "no" asks to cancel), abandoned-cart reminders only to people who agreed to marketing, Shopify/Myntra/Meesho listings checked against one master, days of stock cover and reorder amounts, competitor undercuts, product copy checked against each marketplace's limits and banned claims, the cheapest courier for a pincode with volumetric weight and COD fees, return-to-origin risk, and reorder reminders with bought-together pairs. Messages, cancellations, listing changes and bookings wait for a yes. |

## How they compare today

`python3 -m office_os.agency verify PIECE` runs the piece's tests, scores it
against `comparison.py` and records a release. A piece is ahead only when it
covers every feature the agencies list, adds something, and every test named
as proof passed.

| Piece | Tests | Verdict | Still missing |
|---|---|---|---|
| dashboard | 18 passed | **ahead**: covers all 3 of theirs, adds 3 | nothing |
| whatsapp | 23 passed | **ahead**: covers all 7 of theirs, adds 7 | nothing |
| accounting | 66 passed | **ahead**: covers all 8 of theirs, adds 9 | nothing |
| pipelines | 14 passed | **ahead**: covers all 6 of theirs, adds 2 | nothing |
| n8n | 25 passed | not ahead yet: covers 11 of their 12 and adds 7 | hosting it for the client (Agency A hosts; ours runs on the client's own server) |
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
(e.g. `your-name/office-os-dashboard`). Scheduled workflows run from the
default branch, so it starts once this is merged.

### On a phone

The Space works in a phone browser, and it can be added to the home screen
as an app (the app serves a web-app manifest).

## The models at work

`orchestra.py` hands jobs to the free NIM models and logs what each does.
GLM Flash (hard) writes build plans for every gap against the agencies, and
for the next upgrade of pieces already ahead; Nemotron (fast) reads what's
new on the agencies' pages and sums up checks waiting on you. The models only
write plans and summaries; they never send, merge or deploy. The Space's
"Models at work" tab shows the live log, runs one job a minute while it's
open, and the keep-awake job runs three every half hour. All calls count
against the daily cap.

Hard plans moved from Kimi K3.1 Pro to GLM 5.3 Flash on Dec 25 2026, because
Kimi never finished a plan inside 10 minutes. `OFFICE_NIM_HARD_MODEL` picks
another model; leave it unset to use GLM Flash. Hard calls are kept short
enough to finish: they stream, ask for less thinking (`OFFICE_NIM_HARD_EFFORT`,
default `low`, since GLM Flash otherwise thinks at `max`; `off` drops it, and a
model that refuses the setting is asked again without it), ask for a plan of
at most 5 one-line steps with a 400-token cap, and stop at
`OFFICE_NIM_HARD_TIMEOUT` seconds (default 170). NVIDIA's gateway ends a call
at about 5 minutes with a 504, so a longer limit doesn't help. When a model is
busy, too slow or cut off (408, 429, 5xx), the next model in the chain is
tried, each with its own limit: GLM Flash, the other GLM Flash id, then
Nemotron Ultra, and the error names every model that failed and why. A
streamed call may stay silent for its whole limit (`OFFICE_NIM_HARD_IDLE` sets
a shorter silence limit). If the limit passes after the model has started
writing, the words so far are kept. If it passes while the model is still
only thinking, it is asked once more for a quick 350-token plan with the least
thinking, within 2 minutes; only if that fails too does fast Nemotron write
the plan, and the log says which happened and how long each try took.
Hard plans are written one step per call (3 steps, each a one-line answer
within 2 minutes), so each call is small; if a later step doesn't come back,
the steps already written are kept. Office asks NIM which models this key may
call (`GET /v1/models`, at most every 12 hours, and from the "Check NIM's
models" button); backups that NIM doesn't list are skipped, and up to three
served models are added as backups, preferring GLM, Nemotron 3 Ultra or Super,
DeepSeek and Qwen 3, never embedding, vision or safety models. A plan Nemotron wrote goes back to the hard model on the next round
of planning, up to 3 times, and the "Re-run with GLM Flash" button sends every
such plan back at once; Nemotron's version stays on the Jobs table until the
new one arrives. Each call's seconds are in `nim-usage.jsonl`.
`compare-daily` re-scores every piece and re-reads the agencies' pages
each morning, as its run summary.

### Phone calls

`calls.py` answers live phone calls through Twilio's voice webhooks: it greets
the caller, listens, answers from the business's notes with the fast model,
and listens again. Bookings become checks for a person to confirm; questions
the notes can't answer are passed to `OFFICE_CALLS_HANDOFF_NUMBER` if set, or
left as a call-back check. Run `python3 -m office_os.agency calls-webhook`
behind HTTPS with `TWILIO_AUTH_TOKEN` and `OFFICE_CALLS_PUBLIC_URL`, and point
the Twilio number's voice webhook at `/voice`. Calls cost what Twilio charges.
