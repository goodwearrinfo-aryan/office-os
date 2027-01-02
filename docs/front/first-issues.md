Ten small tasks to try first.

## Add a sample story chosen with --story
**What:** Add a second sample board and a `--story` flag to pick it.
**Where:** `office_os/basic/__main__.py`
**Done when:** `python3 -m office_os.basic --story two` shows a different board.

## Show a sound-free notice in the tab title when an agent needs you
**What:** Change the document title to include "(needs you)" when any agent has state waiting.
**Where:** `office_os/basic/static/app.js`
**Done when:** Open the page with a waiting agent and see the title change.

## Add a filter by group
**What:** Add a dropdown to show only cards from one group.
**Where:** `office_os/basic/static/app.js`
**Done when:** Select a group and only its agents appear.

## Enable keyboard moves between cards
**What:** Arrow keys move focus between agent cards; Enter opens the card.
**Where:** `office_os/basic/static/app.js`
**Done when:** Tab to a card, press arrows, press Enter, card opens.

## Add a check that it starts on Windows
**What:** Add a CI step or script that runs the module on Windows.
**Where:** `office_os/basic/__main__.py`
**Done when:** `python3 -m office_os.basic --help` exits zero on Windows.

## Show a friendlier message when Python is too old
**What:** Print a clear error and exit if Python version is below 3.9.
**Where:** `office_os/basic/__main__.py`
**Done when:** Run with Python 3.8 and see the message.

## Translate the page's few words
**What:** Add a `--lang` flag with a tiny dictionary for one more language.
**Where:** `office_os/basic/__main__.py`
**Done when:** `python3 -m office_os.basic --lang hi` shows Hindi words.

## Add a note for one more agent tool
**What:** Document the `ask` tool in the page's help section.
**Where:** `office_os/basic/templates/index.html`
**Done when:** Open the page and see the ask tool described.

## Add a high-contrast look
**What:** Add a high-contrast CSS theme and a toggle to switch it.
**Where:** `office_os/basic/static/style.css`
**Done when:** Click the toggle and colours meet WCAG AA.

## Remember the chosen look
**What:** Store the theme choice in localStorage and restore it on load.
**Where:** `office_os/basic/static/app.js`
**Done when:** Reload the page and the theme stays the same.
