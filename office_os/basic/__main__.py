"""Basic Office: the one command a stranger tries first."""
from __future__ import annotations

import json
import os
import shlex
import sys
import time
import webbrowser
from pathlib import Path

PORT_FIRST, PORT_LAST = 4747, 4766


def _home() -> Path:
    """Return the Basic Office folder."""
    env = os.environ.get("OFFICE_BASIC_HOME")
    return Path(env) if env else Path.home() / ".office-basic"


def _version() -> str:
    """Return the package version."""
    from . import __version__
    return __version__


def _help_lines() -> list:
    """Return the help text as a list of lines."""
    return [
        "Basic Office: one command, a live page, no key, no account.",
        "  python3 office.pyz                 start the sample office and open the page",
        "  python3 office.pyz mine            show your own agents",
        '  python3 office.pyz watch "Scout" -- python3 my_agent.py   put a command of yours on the page',
        "  python3 office.pyz claude-code     print the settings that put Claude Code on the page",
        "Options: --port N, --no-browser, --help, --version",
    ]


def _parse(argv: list, out) -> object:
    """Return (options, words, tail) or None after printing a helpful line."""
    options = {"port": None, "no_browser": False}
    words, tail = [], []
    i = 0
    while i < len(argv):
        arg = argv[i]
        if arg == "--":
            tail = argv[i:]
            break
        if arg == "--port":
            if i + 1 >= len(argv):
                out("--port needs a number, for example --port 4747.")
                return None
            try:
                options["port"] = int(argv[i + 1])
            except ValueError:
                out("--port needs a number, for example --port 4747.")
                return None
            i += 2
        elif arg == "--no-browser":
            options["no_browser"] = True
            i += 1
        elif arg in ("--help", "-h"):
            options["help"] = True
            i += 1
        elif arg == "--version":
            options["version"] = True
            i += 1
        elif arg.startswith("-"):
            out("Unknown option %s; try --help." % arg)
            return None
        else:
            words.append(arg)
            i += 1
    return options, words, tail


def _board_fn(kind: str):
    """Return a callable that builds the board to serve."""
    if kind == "sample":
        from . import sample
        start = time.monotonic()
        return lambda: sample.board(time.monotonic() - start)
    from . import events
    folder = str(_home())
    return lambda: events.board(folder)


def run_server(kind: str, port, no_browser: bool, out=print, open_page=None) -> int:
    """Serve one board and open the page; Ctrl+C stops it."""
    from . import server
    if open_page is None:
        open_page = webbrowser.open
    board = _board_fn(kind)
    ports = [port] if port is not None else list(range(PORT_FIRST, PORT_LAST + 1))
    made = None
    for try_port in ports:
        try:
            made = server.make(board, port=try_port)
            break
        except OSError:
            made = None
            if port is not None:
                out("Port %d is busy; try another port." % try_port)
                return 1
    if made is None:
        out("No free port from %d to %d; try --port with another number." % (PORT_FIRST, PORT_LAST))
        return 1
    address = "http://127.0.0.1:%d/" % made.server_address[1]
    out("Serving at " + address)
    out("This is sample data; nothing here is a real agent." if kind == "sample"
        else "This page shows your own agents.")
    out("Press Ctrl+C to stop.")
    if kind == "sample":
        out("Next: python3 office.pyz mine shows your own agents; --help shows how to add one.")
    if not no_browser:
        try:
            open_page(address)
        except Exception:
            pass
    try:
        made.serve_forever()
    except KeyboardInterrupt:
        pass
    made.server_close()
    return 0


def run_watch(name: str, command: list) -> int:
    """Run NAME's command on a terminal if possible, else the plain watcher."""
    folder = str(_home())
    if sys.stdin.isatty():
        try:
            import pty  # noqa: F401
            from . import terminal
            return terminal.run(folder, name, command)
        except ImportError:
            pass
    from . import watch
    return watch.run(folder, name, command)


def run_claude_code(out=print) -> int:
    """Print the Claude Code settings for Basic Office."""
    from . import claude_code
    parts = [sys.executable, os.path.abspath(sys.argv[0]), "claude-code-hook"]
    if os.name == "nt":  # forward slashes run in every Windows shell
        parts = [p.replace("\\", "/") for p in parts]
    command = shlex.join(parts)
    out("Write these settings to .claude/settings.json so Claude Code can call Basic Office:")
    out(json.dumps(claude_code.settings(command), indent=2))
    return 0


def run_claude_code_hook() -> int:
    """Run the Claude Code hook quietly."""
    from . import claude_code
    return claude_code.main(str(_home()), sys.stdin)


def main(argv=None, out=print, open_page=None) -> int:
    """Run the one command of Basic Office."""
    if argv is None:
        argv = sys.argv[1:]
    parsed = _parse(list(argv), out)
    if parsed is None:
        return 2
    options, words, tail = parsed
    if options.get("help"):
        for line in _help_lines():
            out(line)
        return 0
    if options.get("version"):
        out("Basic Office " + _version())
        return 0
    if not words:
        return run_server("sample", options["port"], options["no_browser"], out, open_page)
    head = words[0]
    if head == "mine":
        return run_server("mine", options["port"], options["no_browser"], out, open_page)
    if head == "watch":
        if len(words) < 2 or not tail or len(tail) < 2:
            out('Name a command to watch, for example: watch "Scout" -- python3 my_agent.py')
            return 2
        return run_watch(words[1], tail[1:])
    if head == "claude-code":
        return run_claude_code(out)
    if head == "claude-code-hook":
        return run_claude_code_hook()
    out("Unknown command %s; try --help." % head)
    return 2


if __name__ == "__main__":
    sys.exit(main())
