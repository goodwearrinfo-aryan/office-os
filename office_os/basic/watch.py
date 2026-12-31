"""Basic Office: run a command the person typed and show it live, watching only."""

import subprocess  # nosec B404  # it runs only what the person typed on their own computer
import sys
import time

_MAX_TASK = 80
_MAX_PER_SECOND = 5


def _note(folder, name, state, group, **kw):
    """Tell the live page about one moment, never letting it break the run."""
    try:
        from . import events

        events.add(folder, name, state, group=group, **kw)
    except Exception:
        pass


def _task_of(command):
    """The command's words as one short line for the page."""
    return " ".join(command)[:_MAX_TASK]


def _ending(state, code):
    """The last line for the page."""
    if state == "idle":
        return "Finished"
    if state == "failed":
        return "Stopped with code {}".format(code)
    return "Stopped by you"


def run(folder, name, command, out=None, group="Your agents"):
    """Run the person's command, print its output as it comes, and return its exit code."""
    if not command:
        raise ValueError("The command is empty")
    out = out if out is not None else sys.stdout
    _note(folder, name, "working", group, task=_task_of(command))
    try:
        proc = subprocess.Popen(  # nosec B603  # it runs only what the person typed on their own computer
            command, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, errors="replace", bufsize=1,
        )
    except OSError:
        out.write("{} wasn't found\n".format(command[0]))
        _note(folder, name, "failed", group, line="{} wasn't found".format(command[0]))
        return 127
    shown = 0
    last_line = None
    window_start = time.monotonic()
    in_window = 0
    try:
        for line in proc.stdout:
            text = line.rstrip("\n")
            if not text:
                continue
            out.write(line)
            shown += 1
            last_line = text
            now = time.monotonic()
            if now - window_start >= 1.0:
                window_start = now
                in_window = 0
            if shown <= 2 or in_window < _MAX_PER_SECOND:
                _note(folder, name, "working", group, line=text)
                in_window += 1
        proc.wait()
    except KeyboardInterrupt:
        proc.kill()
        proc.wait()
        _note(folder, name, "idle", group, line="Stopped by you")
        return 130
    if proc.returncode == 0:
        _note(folder, name, "idle", group, line="Finished")
        return 0
    _note(folder, name, "failed", group, line="Stopped with code {}".format(proc.returncode))
    return proc.returncode
