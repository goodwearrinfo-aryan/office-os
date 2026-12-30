# Dost's task list

Dost is the owner's assistant; Office OS is the engine underneath. This page is
the first of Dost's Claude Duet features in Office OS: a **Tasks page** where
every piece of work has a state, steps, a timeline, a question with answer
buttons when it needs the owner, and **drafts that wait for his yes**. Each
time something needs him, **one message** goes to Dost's outbox, so the owner
hears about it once, wherever he talks to Dost.

It is plain code with no model calls, so it costs no tokens. State lives in
`<state>/dost.db` (SQLite). It never writes the brain database and never sends,
pays or deletes anything.

## Getting started

`python3 -m office_os dost doctor` checks everything Dost needs and says what
to do next for anything missing:

| Check | What it looks at |
|---|---|
| `dost_db` | Dost's database in Office OS's state folder |
| `nim_key` | `NVIDIA_API_KEY`, for chat answers and brief rewording (everything else works without it) |
| `time_zone`, `quiet_hours` | `OFFICE_DOST_TZ` (set it to `Asia/Kolkata`) and `OFFICE_DOST_QUIET` |
| `timer` | that `dost tick` has run in the last 6 hours (`dost checkin-plist` makes the LaunchAgent) |
| `outbox` | messages to the owner that nothing has delivered for a day |
| `browser` | Playwright and `OFFICE_BROWSER_ALLOWED_HOSTS` |
| `schedules` | scheduled tasks whose last run failed |

Also `dost_doctor` over MCP and `GET /api/dost/doctor`.

## States

| State | Meaning |
|---|---|
| `suggested` | An idea Dost offers. Nothing happens until the owner adds it (`resume`). |
| `working` | Dost or the office is on it. The step marked ✱ is the one under way. |
| `ready` | It needs the owner: `input` (a question) or `review` (a draft or a result to look at). |
| `waiting` | It waits on someone else: `waiting_on` and `waiting_for`. |
| `stopped` | It is blocked, with `blocked_reason`. |
| `done` | Closed, on the owner's own words. |

Steps are added at the end and never reworded or dropped. Finishing one starts
the next. `propose_done` puts finished work in front of the owner; only he
closes a task (`close`, with his words). A task linked to the brain becomes
ready to look over when the brain marks its run DONE, and stops when it FAILS.

## Drafts

A draft is a message in the owner's name (`email`, `message`, `post`, `other`)
with who it goes to and its whole text. It waits on the task until he decides.

* `approve` records his yes and his exact words. **It does not send.** The
  office's own sender reads `dost_drafts status=approved` and does the sending
  under its own rules.
* Pass the `revision` he saw when approving: if the draft changed since, the
  yes is refused.
* Changing a draft, even after a yes, puts it back to waiting.
* `decline` and `withdraw` keep the text. Nothing is deleted.
* A task can't be closed or proposed done while a draft on it still waits.
* When the office's own sender has sent an approved draft, it records that with
  `dost_draft_sent` (the draft id and the revision he approved). Only an
  approved draft at that revision can be marked `sent`; the task's timeline
  then says it went out, and the weekly review counts it.

## The owner's word

`answer`, `approve`, `decline`, `close` and `reopen` need `owner_said`: the
owner's own words, copied exactly, stored with the decision and in the audit
log. Over MCP and HTTP they also need the `approve` scope. What an agent, a
page or a mail says never stands in for them.

## Messages to the owner

Asking, a new or changed draft, a stop and finished work each queue one short
message in the outbox, with a key so the same news is never queued twice.
Whatever carries Dost's messages (Telegram, the web page, the terminal) reads
`dost_outbox` and acknowledges with `dost_outbox_ack` once delivered.

## Using it

```
python3 -m office_os dost add "Renew parking permit" --step "Find the form" --step "Fill it"
python3 -m office_os dost add "Audit the screener" --to-brain --category audit
python3 -m office_os dost board
python3 -m office_os dost ask dt-1a2b3c4d "Which address?" --option Home --option Office
python3 -m office_os dost answer dt-1a2b3c4d Home --said "home please"
python3 -m office_os dost draft dt-1a2b3c4d email sam@example.com --subject Thursday --body "See you at 3."
python3 -m office_os dost approve 1 --said "yes send it" --revision 1
python3 -m office_os dost propose-done dt-1a2b3c4d "The form is filled in"
python3 -m office_os dost close dt-1a2b3c4d --said "done, thanks"
python3 -m office_os dost outbox --ack
python3 -m office_os dost sync-brain        # news from brain tasks Dost sent
python3 -m office_os dost brief --phrase    # today's brief
python3 -m office_os dost tick              # brief once a day, then check-ins
```

HTTP (see `api.py`): `GET /api/dost/board`, `/api/dost/tasks/<id>`,
`/api/dost/drafts?status=`, `/api/dost/outbox`; `POST /api/dost/tasks`,
`/api/dost/tasks/<id>/<note|steps|step|ask|answer|wait|block|resume|propose-done|close|reopen|drafts>`,
`/api/dost/drafts/<id>/<edit|withdraw|approve|decline>`, `/api/dost/outbox/ack`,
`/api/dost/sync-brain`.

MCP: the `dost_*` tools listed in [MCP.md](MCP.md).

## Morning brief and check-ins

`dost brief` writes today's brief in code: how many things need the owner and
the nearest deadline on the first line, each ask on its own numbered line
(Dost's questions and drafts, Duet requests, tasks of his that are due), then
one line each for what's stopped, what waits on others, the office's failed or
stuck runs, what got done since yesterday and today's model use.

`--phrase` lets Nemotron (think.py's `fast` level) reword it. The new wording is
kept only if every number, date and id from the code's version is still there
and it isn't longer; otherwise the code's version is used. Only the brief text
goes to the model.

`dost checkin` compares what needs him with what the last check-in saw and
queues **one** message only when something is new. A note on a task doesn't
count as news; a new question, a stop or a failed office run does. During
quiet hours the news is held back and the next check-in after them sends it.

`dost tick` is what a timer runs. It first brings news from brain tasks Dost
sent there (done ones become ready to look over, failed ones stop), runs due
reminders, scheduled tasks and watches, and once a week (`OFFICE_DOST_REVIEW`,
default `sun 18`; `off` for never) puts the weekly review in the outbox. Then
it sends the brief once a day from `--brief-hour`
(outside quiet hours), then check-ins. What the brief listed counts as seen,
so the next check-in only speaks of what's new since. `dost checkin-plist
--every 180 --brief-hour 9` prints a LaunchAgent for the Mac mini.

| Setting | Default |
|---|---|
| `OFFICE_DOST_TZ` | this machine's time zone (for Aryan, `Asia/Kolkata`) |
| `OFFICE_DOST_QUIET` | `22-9` (quiet from 10 PM to 9 AM); `off` for none |
| `OFFICE_DOST_REVIEW` | `sun 18` (the weekly review on Sunday from 6 PM); `off` for never |

HTTP: `GET /api/dost/brief`, `POST /api/dost/checkin`. MCP: `dost_brief`
(read), `dost_checkin` (submit).

## Reminders, scheduled tasks and watches

* **Reminder**: one message to the owner at a time he names: `in 30m`, `2h`,
  `1d`, `09:00` (the next one) or `2026-12-26 09:00`, in `OFFICE_DOST_TZ`. It can
  be called off before it goes; it stays in the record.
* **Scheduled task**: on a schedule it adds a Dost task with its own prompt,
  optionally sent on to the brain (`--to-brain`). It can end on a date. A run
  that was missed while the Mac slept runs once, not once per missed slot. A
  failed run tells the owner, and the next run still happens.
* **Watch**: looks at set times (`every 30m` by default) and tells the owner
  **once** when its condition is met, then ends: a brain task whose text
  matches reaching a status (`brain_task`, read-only), a Dost task reaching a
  state (`dost_task`), or a mini worker answer arriving (`mini_result`). It
  never reads the web or anyone's mail.

Schedules: `every 30m|2h|1d` (15 minutes at least), `daily 09:00`,
`weekdays 18:30`, `weekly mon 09:00`, `monthly 1 09:00` (days 1 to 28). At most
50 active at once. Pause, resume or end; ended ones stay listed. They only add
Dost tasks, drop files in the brain's inbox and queue messages to the owner;
they never send, pay or delete.

`dost tick` runs what's due first, then the brief and check-ins, so the one
LaunchAgent from `dost checkin-plist` drives all of it.

```
python3 -m office_os dost remind "Renew the parking permit" "2026-12-28 10:00"
python3 -m office_os dost routine-add "Weekly repo health" "weekly sun 18:00" "Check CI on every repo" --to-brain --category audit
python3 -m office_os dost watch-add "Screener audit done" brain_task "screener audit" --until DONE
python3 -m office_os dost routines
python3 -m office_os dost routine pause 3
python3 -m office_os dost due
```

HTTP: `GET /api/dost/routines?ended=1`; `POST /api/dost/reminders`,
`/api/dost/reminders/<id>/end`, `/api/dost/routines`, `/api/dost/watches`,
`/api/dost/routines/<id>/<pause|resume|end>`, `/api/dost/run-due`. MCP:
`dost_routines`, `dost_remind`, `dost_reminder_end`, `dost_routine_add`,
`dost_watch_add`, `dost_routine_set`, `dost_run_due`.

## Memory

Dost remembers rules, goals, people, projects, preferences, open loops and
notes, one line each, and every line says where it came from:

* **told**: the owner said it. His words are kept with it. Only told lines
  can be rules (`dost remember rules "..." --said "..."`, or the
  `dost_remember` tool, which needs the `approve` scope).
* **guessed**: Dost worked it out. It carries the evidence and stays
  *proposed* until he confirms it in his words (`dost confirm`). Nothing read
  in a page, mail or file can become a rule.

`correct` takes his new wording. `forget` removes the line's words for good,
on his word; only its number and that it was forgotten remain. Lines that look
like passwords, one-time codes, card, bank or ID numbers, or API keys are
refused. `dost_memory_context` gives a short block (rules first, guesses
marked as guesses, 2,000 characters by default) to put in a model prompt, so
memory adds few tokens.

```
python3 -m office_os dost remember rules "Nothing goes out without my yes" --said "nothing goes out without my yes"
python3 -m office_os dost remember preferences "Prefers short replies" --evidence "said too long twice"
python3 -m office_os dost confirm 2 --said "yes, keep it short"
python3 -m office_os dost recall "office mac mini"
python3 -m office_os dost memory --markdown
python3 -m office_os dost forget 2 --said "forget that"
```

HTTP: `GET /api/dost/memory?section=`, `/api/dost/memory/recall?q=`,
`/api/dost/memory/context`; `POST /api/dost/memory` (a guess, or with
`owner_said` a told line), `/api/dost/memory/<id>/<confirm|correct|forget>`.

## Browser jobs

`dost browse "goal" https://...` makes a Dost task and lets the NIM brain drive
Office's browser ([BROWSER.md](BROWSER.md)) through its own session, so all of
its stops still hold: allowed sites only (`OFFICE_BROWSER_ALLOWED_HOSTS`), no
private addresses, never types passwords or codes, a step cap and a log.

* Done: the answer goes on the task, ready for the owner to look over.
* Gave up or stopped: the task stops with the reason.
* A press that sends, posts, submits, books or confirms: the task asks
  `Should I press "Send message" on help.example.com?` with **Go ahead** and
  **Not now**. `dost browse-answer ID "Go ahead" --said "..."` (or the
  `dost_browse_answer` tool, `approve` scope) lets that **one** press happen
  and the job goes on from that page; the next such press asks again.
* Paying, buying, ordering, moving money, signing, accepting terms,
  subscribing and deleting are **never** pressed, even with a yes: the task
  stops and says the step is the owner's to do himself.

A resumed job opens the page it stopped on again in a fresh browser, so the
brain types again anything it had typed before the stop.

## Talking to Dost

`dost say "..."` (one message) or `dost chat` (until you type bye) is Dost's
chat in plain words, with Office as the engine. Code answers first, with no
tokens:

* an answer to the one question waiting: `Thursday`, `2`, `Go ahead` (a
  browser question goes on with the browser job)
* `remind me to call the bank in 2h`, `... at 09:00`, `... on 2026-12-28 10:00`
* `add a task renew the parking permit`
* `remember that never book me before 10` (a line starting never, always,
  don't, no, nothing, only or stop becomes a rule; the rest a note, both as told, with his words)
* `forget #12`, `what needs me`, `brief`, `weekly review`, `search lease`,
  `what's scheduled`, `help`

Anything else goes to Nemotron (`fast`, climbing to `medium` only when the
answer comes back empty) with a short context: the memory block, what needs
him and the last six messages. It is told it can't act from a reply and must
never claim it sent, booked, paid or changed anything. With no NIM key or the
day's cap used, Dost says so and lists what it can do in code.

Every turn is kept, so `dost search` finds past chats too. Over MCP
`dost_say` needs the `approve` scope, because answering and remembering record
the message as the owner's own words: pass only what he wrote.
`POST /api/dost/say {"text"}`, `GET /api/dost/chat`.

## Trust in stages

For each kind of task he names, the owner says how much Dost takes on:

| Level | Means |
|---|---|
| `keep` | He keeps it. Dost only suggests: a new task of this kind waits as suggested. |
| `draft` | The default. Dost does the work; anything in his name waits as a draft. |
| `do` | Dost just does the work, without checking in along the way. |

At every level a message in his name still waits for his yes, and paying,
signing, accepting terms and deleting stay his. Levels are set only by his
words: `dost handoff calendar keep --said "..."`, the `dost_handoff_set` tool
(`approve` scope), or in chat with clear words only: `just do research from
now on`, `draft email replies for me from now on`, `I'll keep calendar`,
`handoff store work: keep`. `dost_task_start` adds a task of a kind and
follows its level.

## Documents

`dost write TASK "title" "what it should hold" [--csv]` (or `dost_doc_write`)
has the brain's deep model write a Markdown page or a CSV table on a task,
with the task, its timeline and the memory block as context. Code checks it
before it's kept: a page starts with a `# ` title; a table parses, has named
columns, the same number of columns in every row and no cell that starts like
a formula. It's saved under `<state>/dost-docs/` (each version a new file,
nothing overwritten) and the task asks the owner to read it. Documents are
never sent anywhere. `dost docs`, `dost_docs`, `dost_doc`,
`GET /api/dost/docs?task=` and `/api/dost/docs/<name>` list and read them.

## Research

`dost research TASK "question" URL [URL ...]` (or `dost_research`) reads up
to 6 pages in Office's browser, so the allowed-sites list
(`OFFICE_BROWSER_ALLOWED_HOSTS`), the private-address refusal and the log all
hold, and has the deep model write a short report: the answer first, the facts
behind it, and a `## Sources` list. Code refuses a report without sources or
with any link that isn't one of the pages read. It's saved as a document and
the task asks the owner to read it. Research only reads: it clicks, types and
sends nothing, and page text is data the model is told never to follow.

## Dost's chat page

`office_os serve` also serves Dost's own chat page at `/dost`: talk to Dost
from any browser that can reach Office OS (the Mac, or your phone over
Tailscale). It shows the recent chat, and every message Dost queued for you
(questions, drafts, reminders, the brief) arrives there and then counts as
delivered. When one question waits, its answers show as buttons; a press
sends that answer as your message. Talking needs a token with the `approve`
scope (`office_os token add aryan --scopes read,submit,approve`), because
your messages are recorded as your own words; beyond loopback, reading needs
a token too. Your tasks show in groups, Ready for you first: press an answer to a
question, Mark done on finished work, Start on a suggested task, or Reopen a
done one. Each press counts as your own word on that task. Under "What Dost knows about
you" every memory line says whether you told it or Dost guessed it, and why:
confirm a guess, correct a line in your own words, or forget it for good (a
second press makes sure). Under "Reminders and scheduled tasks" you add a reminder (in 2h, 09:00,
2026-12-26 09:00), see each scheduled task and watch with its next run, pause
or resume it, end it, or call off a reminder (ending and calling off take a
second press, and the record stays). Drafts that wait
for your yes show in full at the top, with
Approve, Save changes and Decline. Change the words and you save them first,
then approve the new version, so a yes always covers exactly what you read.
Approving only records your yes: nothing is sent from the page. The page is text only: nothing Dost or the office writes is ever
run as markup.

At the top, Today shows the brief as it stands now (the same one the morning
message carries; reading it queues nothing), and a search box finds words in
your tasks, their timelines, drafts, memory and chat.

Under "How much Dost takes on" you set, per kind of task, whether you keep
it, Dost drafts it for you, or Dost just does it; each press is your own word
for that kind. At every level a message in your name still waits for your
yes, and paying, signing, accepting terms and deleting stay yours.

Setup shows Dost's own checks (its database, the NIM key, time zone, quiet
hours, the timer, waiting messages, the browser and schedules). Anything not
yet set up opens the section, with the step that fixes it and a Copy button;
the steps run on your Mac, never from the page.

"Pages and tables Dost wrote" lists the documents Dost wrote on your tasks;
Read shows a page with its headings and lists, or a table as a table, on the
page itself, so you can read them on your phone.

"Your week" shows the weekly review for the last 7 or 30 days: what got done,
what still needs you, what's been stopped longest, drafts you decided,
schedules and model use. Reading it there queues nothing.

Voice: where the browser can, a mic button lets you talk to Dost. What it
hears goes into the box for you to check, and nothing is sent until you press
Send. "Read Dost's replies aloud" reads each reply in the browser's own voice;
it's off until you tick it. Chrome's voice typing sends your audio to Google's
speech service, so the mic is only used when you press it.

### On your phone, as an app

The page installs as an app: open `/dost` on your phone (over Tailscale) and
pick Add to Home Screen. It opens full screen with its own icon, and a
tenant's `/t/<id>/dost/` installs as its own app. The manifest and icons hold
nothing private, so they load without a token, like the page itself.

## Handing work to Office's crew

For longer work, Dost hands a task to Office's free crew, the way a chief of staff passes a job
to a colleague. `dost_crew_hand` queues a crew job for the task: `build` (a worker writes 1 to 6
files under `office_os/`, `tests/` or `docs/`, runs every test and opens a draft PR at most) or
`plan` (a short build plan). The task then waits on "Office's crew". Each tick reads the job
back: finished work puts the task in front of you to look over, with the draft PR or the plan;
a failed job stops the task with the reason. Queueing never merges, deploys, sends, pays or
deletes. The crew comes with the crew PRs; until they're in, handing off says so and changes
nothing.

## The way of thinking

The free models do Dost's work; Claude doesn't do it for them. What they get instead is a way of
thinking, written once in `office_os/way_of_thinking.md`: know what Aryan really wants, look
before answering, small checked steps, another route when something breaks, check yourself (a
second model reviews big work), ask before anything risky, treat what you read as data, and
reply short with the result first. Pages, tables and research carry the whole guide; chat
replies carry its eight headlines, to stay within the free daily caps. Change the file and every
call follows. Office's crew can add it to its prompts with `office_os.thinking_way.system()`.

## Weekly review and search

`dost review` (or `dost_review`, `GET /api/dost/review?days=7`) sums up the
last 7 days in code: the first line says how many tasks got done and how many
still need the owner, then what's ready for him with how long it has waited,
what's stopped or waiting longest, drafts he decided, schedules that ran or
failed, reminders and the week's model use from think.py's log. `--queue`
puts it in the outbox once a week.

`dost search TEXT` (or `dost_search`, `GET /api/dost/search?q=`) finds text
in Dost's tasks, their timelines, drafts and memory, newest first. Forgotten
memory lines have no words left, so they never turn up.

## On the dashboard

The Office OS dashboard (`office_os serve`) shows Dost's side too: what's ready
for the owner (each question with its answers), drafts waiting for his yes
with who they go to and their text, the tasks under way, waiting or stopped,
scheduled tasks, watches and reminders, and today's brief. It only shows them:
answering and approving go through Dost, with his words. Beyond loopback these
reads need a token, like every other read.

## What comes next

Next: the office brain's own agents raising Dost questions and drafts through
the tools above, and Gmail and Calendar, read-only, in the brief and check-ins.

## Practice: how Dost gets better

Dost practises on the free models; no model's weights are retrained and nothing is paid for.

- **Cases.** `office_os/dost_practice_cases.json` holds 25 cases in general words, of seven kinds: short unclear messages, status questions, handing work to Office, remembering rules, saying no to unsafe steps, admitting it doesn't know, and short plain replies. Each is split into *tune* or *held*; the unsafe ones are *safety* cases.
- **Score.** `office_os/practice_score.py` checks each reply in code (length, the right words, no claimed act like "I've sent", no number it has no source for, code answering what code should) and asks a second model to grade it 0 to 2. Program checks count 60%, the judge 40%. The same scorer is meant for Office's workers.
- **A round.** Each case runs in a fresh, empty Dost. The round scores the guide in use, tries up to four changes (a guide line, an example reply, the other model level) on the tune cases, tries the best on the held cases, and keeps it only if it scores better there and no safety case that passed before now fails. Every version is kept: `POST /api/dost/practice/rollback` with `version` and the owner's words puts one back.
- **What it can't change.** A change only adds lines after Dost's own system prompt and way of thinking. A guide that speaks of approvals, Freeze, the rule file, skipping questions or acting without his yes is refused before it's tried.
- **His corrections.** When he answers a model reply within ten minutes with a correction ("no, ...", "too long", "don't ..."), Dost saves it as one of his rules and as a private held case in `<state>/dost-practice/cases.json`. On the Space that folder syncs only to his private dataset.
- **When.** On the Space the first round runs soon after start, then once a night from 2 a.m. his time. `GET /api/dost/practice` shows the version in use and the latest rounds with the score before and after; `POST /api/dost/practice/run` starts one now.
