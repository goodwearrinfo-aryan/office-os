"""Office OS: the owner-facing layer over the office brain and the mini worker.

The brain (the `office` repo) owns its SQLite database and runs the agents.
Office OS never writes that database. It reads it, shows it, and hands new work
to the brain and to the mini worker through their file inboxes, which is how
both of them already accept work.
"""

__version__ = "0.1.0"
