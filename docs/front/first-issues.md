# First issues

Ten small jobs, each one an evening's work for someone new to Basic Office.

## Add another sample story chosen with --story

**What:** A second sample board, for example a small shop, chosen with a `--story` flag.
**Where:** `office_os/basic/__main__.py`
**Done when:** `python3 -m office_os.basic --story shop` shows the new sample board.

## Show a sound-free notice in the tab title when an agent needs you

**What:** When any agent is `waiting`, put a short mark at the start of the page title.
**Where:** `office_os/basic/page.py`
**Done when:** With a waiting agent, the browser tab title starts with the mark; with none, it does not.

## Filter the board by group

**What:** A small control that shows only the agents of one group, or all groups.
**Where:** `office_os/basic/page.py`
**Done when:** Choosing one group hides agents in other groups, and choosing all shows everyone again.

## Move between cards with the keyboard

**What:** Arrow keys move the highlight from one agent card to the next.
**Where:** `office_os/basic/page.py`
**Done when:** Pressing the arrow keys moves the highlight, and no mouse is needed.

## Check that Basic Office starts on Windows

**What:** A note, and a fix if needed, so the start command works on Windows too.
**Where:** `office_os/basic/__main__.py`
**Done when:** A note in the README gives the Windows command and it has been run once on Windows.

## Say something friendlier when Python is too old

**What:** If Python is older than 3.9, print one plain sentence instead of a traceback.
**Where:** `office_os/basic/__main__.py`
**Done when:** Running with an old Python prints the plain sentence and stops cleanly.

## Translate the page's few words

**What:** Put the page's short words in one place so they can be translated later.
**Where:** `office_os/basic/page.py`
**Done when:** Every word shown on the page comes from that one place, and the page looks the same as before.

## Add a note for one more agent tool

**What:** A short note in the guide for one more common agent tool, next to the ones already there.
**Where:** `office_os/basic/README.md`
**Done when:** The guide shows the command for the new tool and it matches the pattern of the others.

## Add a high-contrast look

**What:** A second set of colours with strong contrast, chosen by a flag.
**Where:** `office_os/basic/styles.py`
**Done when:** `python3 -m office_os.basic --contrast` shows the high-contrast colours.

## Remember the chosen look

**What:** Save the chosen look in a small file inside the program's own folder and use it next time.
**Where:** `office_os/basic/settings.py`
**Done when:** Choosing a look, closing the program and starting again shows the same look.
