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

Open your own page, then start an agent in another window:

    python3 office.pyz mine
    python3 office.pyz watch "Scout" -- python3 my_agent.py

You see Scout on the page, with its state and its latest lines, while it runs.

If you use Claude Code, this prints the settings that put each session on the same page:

    python3 office.pyz claude-code

## Say yes or no

An agent can stop and ask you first. You press Yes or No on the page, and the command ends with 0 for yes and 1 for no:

    python3 office.pyz ask "Scout" "Send the mail?" && python3 send_mail.py

## What you see

Each agent is in one of these states:

- **Working**: it is doing its task now.
- **Needs you**: it is waiting and has a question for a person.
- **Free**: it is idle and has nothing to do.
- **Failed**: it stopped and could not finish.

## Free and paid

Basic Office is the free part: the live page and the yes or no you see above.

The paid part adds the workers that build and check, Dost the chief of staff, Mission Control, the phone app, company sign-in, and several customers on one install. Their code can be read here. See [docs/REFERENCE.md](docs/REFERENCE.md).

## What it never does

- It listens only on your own computer.
- It sends nothing anywhere.
- It changes nothing outside its own folder.

## Help build it

Read [CONTRIBUTING.md](CONTRIBUTING.md) to start.

## Licence

[LICENCE LINE]
