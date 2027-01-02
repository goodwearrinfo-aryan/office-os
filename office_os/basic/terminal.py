from __future__ import annotations

import codecs
import os
import time


def run(folder, name, command, group="Your agents", spawn=None, clock=time.monotonic) -> int:
    """Run command in a real terminal and note how it goes on the page."""
    if not command:
        raise ValueError("command is empty")
    if isinstance(command, (list, tuple)):
        task = " ".join(str(word) for word in command)[:80]
    else:
        task = str(command)[:80]

    try:
        from . import events
    except Exception:
        events = None

    def note(state, **kw):
        """Send one note to the page, ignoring any failure."""
        if events is None:
            return
        try:
            events.add(folder, name, state=state, group=group, **kw)
        except Exception:
            pass

    track = {"buf": "", "newest": "", "last": None}
    decoder = codecs.getincrementaldecoder("utf-8")(errors="replace")

    def clean(text):
        """Take escape codes and control characters out of text."""
        out = []
        i = 0
        while i < len(text):
            c = text[i]
            if c == "\x1b":
                i += 1
                if i < len(text) and text[i] == "]":
                    i += 1
                    while i < len(text) and text[i] != "\x07":
                        if text[i] == "\x1b" and i + 1 < len(text) and text[i + 1] == "\\":
                            i += 1
                            break
                        i += 1
                    i += 1
                elif i < len(text) and text[i] == "[":
                    i += 1
                    while i < len(text) and not ("@" <= text[i] <= "~"):
                        i += 1
                    i += 1
            elif (ord(c) < 32 and c != "\n") or ord(c) == 127 or 0x80 <= ord(c) <= 0x9F:
                i += 1
            else:
                out.append(c)
                i += 1
        return "".join(out)

    def page(data):
        """Follow the bytes the program wrote, noting the newest line."""
        text = clean(decoder.decode(data))
        track["buf"] += text
        while "\n" in track["buf"]:
            line, _, rest = track["buf"].partition("\n")
            track["buf"] = rest
            line = line.strip()
            if line:
                track["newest"] = line
                now = clock()
                if track["last"] is None or now - track["last"] >= 1.0:
                    track["last"] = now
                    note("working", task=task, line=track["newest"])

    def master_read(fd):
        """Read the program's bytes, pass them on untouched, copy to the page."""
        data = os.read(fd, 1024)
        page(data)
        return data

    if spawn is None:
        import pty
        spawn = pty.spawn

    note("working", task=task)
    try:
        status = spawn(command, master_read)
    except FileNotFoundError:
        print(f"{name} wasn't found")
        note("failed", task=task, line=f"{name} wasn't found")
        return 127

    code = exit_code(status)
    if code == 0:
        note("idle", task=task, line="Finished")
    else:
        note("failed", task=task, line=f"Stopped with code {code}")
    return code


def exit_code(status):
    """Turn a wait status into an exit code by hand."""
    if os.WIFEXITED(status):
        return os.WEXITSTATUS(status)
    if os.WIFSIGNALED(status):
        return 128 + os.WTERMSIG(status)
    return 0
