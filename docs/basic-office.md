# Basic Office: what every file must agree on

Basic Office is the small part a stranger tries first: one command, a live page, no key, no account, nothing to
install but Python 3.9+. It shows agents and takes a yes or no. It never sends anything, runs a model or changes a file outside its own folder.
Everything lives in `office_os/basic/` and imports nothing else from Office, only the standard library and
`from . import name` inside the function that needs it.

A **board** is one plain dict, the only thing the page reads:

    {"title": "Sample office", "sample": True, "at": 12.0,
     "groups": [{"name": "Research", "agents": [
        {"id": "ada", "name": "Ada", "state": "working", "task": "Compare three hosting prices",
         "since": 8.0, "lines": ["Reading price page 2 of 3"], "question": ""}]}],
     "handovers": [{"from": "ada", "to": "ben", "task": "Hosting prices"}],
     "log": [{"at": 11.0, "text": "Ada handed Hosting prices to Ben"}]}

- A board may also hold `"asks": [{"id": "9f2c", "agent": "Scout", "question": "Send the mail?", "at": 9.0}]`: questions
  that wait for the person's Yes or No. No answer is never a yes.
- `state` is one of `working`, `waiting` (needs a person), `idle`, `failed`. `question` is filled only when waiting.
- `since` is when that state began, on the same clock as `at`. `lines` holds the newest 4 at most, 80 characters each.
- `handovers` holds what is moving right now. `log` is newest first, 8 at most.
- Words on the page are plain English in sentence case. Say agent and group. Never say crew.
