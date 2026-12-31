# Office

All your AI agents on one live page, on your own computer.

![A page that shows agents grouped by team, each with its state and latest line, updating as they work](docs/front/office.svg)

One file. No account. No key. Nothing sent anywhere.

## Try it

Open [TRY IT LINK] in your browser.

Or run it on your computer:

    python3 office.pyz

The file comes from the latest release of this repository. You need Python 3.9 or newer.

## Watch your own agents

    watch "Scout" -- python3 my_agent.py

You will see Scout on the page, with its state and its latest lines, while it runs.

    claude-code

If you use Claude Code, you will see each Claude Code session as an agent on the same page.

## What you see

Each agent is in one of these states:

- **Working**: it is doing its task now.
- **Needs you**: it is waiting and has a question for a person.
- **Free**: it is idle and has nothing to do.
- **Failed**: it stopped and could not finish.

## Free and paid

Basic Office is the free part. It is the live page you see above.

The paid part adds the workers that build and check, Dost the chief of staff, approvals, the phone app, company sign-in, and several customers on one install. Their code can be read here. See docs/REFERENCE.md.

## What it never does

- It listens only on your own computer.
- It sends nothing anywhere.
- It changes nothing outside its own folder.

## Help build it

Read CONTRIBUTING.md to start.

## Licence

[LICENCE LINE]
