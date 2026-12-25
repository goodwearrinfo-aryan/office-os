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
```

HTTP (see `api.py`): `GET /api/dost/board`, `/api/dost/tasks/<id>`,
`/api/dost/drafts?status=`, `/api/dost/outbox`; `POST /api/dost/tasks`,
`/api/dost/tasks/<id>/<note|steps|step|ask|answer|wait|block|resume|propose-done|close|reopen|drafts>`,
`/api/dost/drafts/<id>/<edit|withdraw|approve|decline>`, `/api/dost/outbox/ack`,
`/api/dost/sync-brain`.

MCP: the `dost_*` tools listed in [MCP.md](MCP.md).

## What comes next

Built on this list, in order: the morning brief and check-ins (they read the
board and the outbox), reminders, scheduled tasks and watches, fuller memory,
and wiring Office's browser into tasks so a step that would pay, send or sign
stops as a question.
