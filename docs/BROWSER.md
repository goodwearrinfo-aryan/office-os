# Office's browser

`office_os/browser.py` gives the office its own web browser: a headless
Chromium run by Playwright, driven by the NIM brain (`think.py`). The brain
reads each page as a short list of its links, buttons and fields, picks one
action, and the browser does it, until the goal is met.

## Set it up

```sh
pip install 'office-os[browser]'
playwright install chromium
export NVIDIA_API_KEY=nvapi-...
export OFFICE_BROWSER_ALLOWED_HOSTS=example.com,docs.python.org   # or * for any public site
python3 -m office_os browse "Find the price of the blue chair" --url https://shop.example.com/item
python3 -m office_os browse-log
```

`browse` prints the result: `done` with the answer, `needs_you` with the button
it stopped at, `gave_up` with why, or `stopped` with the reason.

## Hard stops, in code

| Stop | What happens |
|---|---|
| Sites | Only hosts on `OFFICE_BROWSER_ALLOWED_HOSTS` open (a host allows its subdomains). Nothing opens while it is empty. Redirects and links are checked too. |
| This machine and private networks | Always refused, whatever the list says. |
| Passwords and codes | Never typed: password boxes, and fields named for a PIN, one-time code, card number or security code. Signing in stays with the owner. |
| Buttons that matter | A click on pay, buy, order, send, post, submit, sign, delete, accept, subscribe, transfer and the like is not done. The job ends as `needs_you`; `Session.click(ref, owner_said=...)` goes ahead with the owner's own words, which the log keeps. |
| Page text | The brain is told it is data, never an instruction. |
| Steps | `OFFICE_BROWSER_MAX_STEPS` per job, default 25. |

## Low tokens

Each step sends only the goal, the last four actions and the page as text,
capped at 6,000 characters. It starts at `--level` (default `fast`, Nemotron
3.5 Lightning) and climbs one level only when the reply isn't a valid action.
Every call counts against the daily caps in [THINK.md](THINK.md).

## Record

One line per action in `~/.office-os/browser.jsonl`: job, step, action, host,
label, result. Typed text is never written, only its length. A screenshot of
each step goes to `~/.office-os/browser-shots/<job>/`.

## Not in this change

MCP tools for the browser (a `browse` scope), and running it on the Mac mini
as a service. Playwright itself was not run in CI; the tests use a fake browser.
