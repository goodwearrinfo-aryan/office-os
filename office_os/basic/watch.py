# nosec B404
import subprocess
import sys
import time
from typing import IO, List, Optional


def run(folder: str, name: str, command: List[str], out: Optional[IO[str]] = None, group: str = "Your agents") -> int:
    """Run command, stream output, emit live events, return exit code."""
    if not command:
        raise ValueError("command must not be empty")

    from . import events

    output = out or sys.stdout
    task_text = " ".join(command)[:80]

    def _safe_add(**kwargs) -> None:
        try:
            events.add(folder, name, **kwargs)
        except Exception:
            pass

    _safe_add(state="working", task=task_text)

    try:
        # nosec B603
        proc = subprocess.Popen(
            command,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            encoding="utf-8",
            errors="replace",
            bufsize=1,
        )
    except FileNotFoundError:
        msg = f"{command[0]} wasn't found"
        print(msg, file=output)
        _safe_add(state="failed", line=msg)
        return 127

    lines_sent_this_second = 0
    last_second = int(time.monotonic())
    last_dropped_line: Optional[str] = None
    line_count = 0

    assert proc.stdout is not None
    for raw_line in proc.stdout:
        line = raw_line.rstrip("\n")
        print(line, file=output)

        if line:
            line_count += 1
            now_sec = int(time.monotonic())
            if now_sec != last_second:
                last_second = now_sec
                lines_sent_this_second = 0

            if line_count <= 2 or lines_sent_this_second < 5:
                _safe_add(state="working", line=line)
                lines_sent_this_second += 1
                last_dropped_line = None
            else:
                last_dropped_line = line

    try:
        exit_code = proc.wait()
    except KeyboardInterrupt:
        proc.terminate()
        proc.wait()
        _safe_add(state="idle", line="Stopped by you")
        return 130

    if last_dropped_line is not None:
        _safe_add(state="working", line=last_dropped_line)

    if exit_code == 0:
        _safe_add(state="idle", line="Finished")
    else:
        _safe_add(state="failed", line=f"Stopped with code {exit_code}")

    return exit_code
