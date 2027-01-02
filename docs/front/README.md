# Office

All your AI agents on one live page on your own computer.

![Office live page showing agents and groups](docs/front/office.svg)

One file, no account.
No key, nothing sent anywhere.

## Try it

[TRY IT LINK] opens the page in your browser.

Get the file from the latest release of this repository and run:

python3 office.pyz

Requires Python 3.9.

## Watch your own agents

python3 office.pyz watch "Scout" -- python3 my_agent.py shows the live page for that agent.

claude-code runs the same page inside Claude Code.

## Say yes or no

python3 office.pyz ask "Scout" sends a yes or no question to the agent.

## What you see

- working: the agent is doing its task
- needs you: the agent waits for your yes or no
- free: the agent has no task
- failed: the agent stopped with an error

## Free and paid

Basic Office, the live page, is free.

The workers that build and check, the chief of staff called Dost, approvals, the phone app, company sign-in and several customers on one install are paid. Their code can be read in docs/REFERENCE.md.

## What it never does

It listens only on your own computer. It sends nothing. It changes nothing outside its own folder.

## Help build it

See CONTRIBUTING.md.

## Licence

[LICENCE LINE]
