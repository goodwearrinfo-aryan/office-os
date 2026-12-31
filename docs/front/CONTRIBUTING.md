# Contributing to Basic Office

Basic Office is the small part a stranger tries first. It lives in `office_os/basic/` and uses only the standard library. It shows your agents and takes your yes or no. It never sends anything.

## What help is wanted now

- Code in `office_os/basic/`: the server, the page, the styles, the tests.
- Words on the page: plain English, sentence case, agent and group.
- Tests that run without network, real sleep, or keys.
- Checks on other computers and browsers.

## How to run it

python3 -m office_os.basic

Open the printed URL in a browser.

## How to test it

python3 -m pytest -q

All tests must pass before you send a pull request.

## Rules that matter

- Standard library only. Python 3.9+.
- Send one change in one pull request.
- Read `docs/basic-office.md` before you start.
- No pull requests written by a bot without a person who has run them.

## What happens after you send a pull request

A person reads it. You get a first answer in a few days. There is never a promise of a date.

## Where to start

See `first-issues.md` for ten small issues a newcomer can finish in an evening.

[CONTRIBUTION TERMS]
