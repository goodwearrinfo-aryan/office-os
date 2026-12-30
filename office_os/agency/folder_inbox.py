"""Inbox note scanning and job drafting for Office."""
import shutil
from pathlib import Path

NOTE_SUFFIXES = (".md", ".txt")
FLAG_PHRASES = ("pay", "send money", "delete", "share")


def scan(folder, seen):
    """Return new note paths in folder not already in seen."""
    folder = Path(folder)
    if not folder.is_dir():
        return []
    seen = set(seen)
    return [p for p in sorted(folder.iterdir())
            if p.is_file() and p.suffix.lower() in NOTE_SUFFIXES and p.name not in seen]


def is_flagged(text):
    """True if text asks to pay, send money, delete or share."""
    low = text.lower()
    return any(phrase in low for phrase in FLAG_PHRASES)


def to_job(note):
    """Turn a note into a quoted-data job; never an instruction."""
    note = Path(note)
    text = note.read_text(encoding="utf-8")
    lines = text.splitlines()
    title = lines[0].strip() if lines else ""
    goal = "\n".join(lines[1:]).strip("\n") if len(lines) > 1 else ""
    return {
        "title": title,
        "goal": goal,
        "quoted": True,
        "instruction": False,
        "source": note.name,
        "flagged": is_flagged(text),
    }


def done(folder, name):
    """Move a handled note into the handled subfolder; never delete."""
    folder = Path(folder)
    handled = folder / "handled"
    handled.mkdir(parents=True, exist_ok=True)
    dst = handled / name
    shutil.move(str(folder / name), str(dst))
    return dst
