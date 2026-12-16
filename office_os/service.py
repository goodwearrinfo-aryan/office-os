"""launchd service for the Office OS API on macOS.

`python3 -m office_os service-plist` prints a LaunchAgent plist that runs
`office_os serve` from this checkout, on loopback, restarted if it exits.
deploy/install.sh writes it to ~/Library/LaunchAgents and loads it.
The token is never put in the plist: set OFFICE_OS_TOKEN_FILE to a file
only you can read if you want writes on.
"""
from __future__ import annotations

import plistlib
import sys
from pathlib import Path
from typing import Optional

LABEL = "com.aryan.office-os"
REPO = Path(__file__).resolve().parents[1]


def render(port: int = 4748, python: Optional[str] = None, repo: Path = REPO,
           home: Optional[Path] = None, token_file: Optional[str] = None) -> str:
    home = home or Path.home()
    env = {"PYTHONPATH": str(repo), "OFFICE_OS_HOST": "127.0.0.1", "OFFICE_OS_PORT": str(port),
           "HOME": str(home)}
    if token_file:
        env["OFFICE_OS_TOKEN_FILE"] = token_file
    plist = {
        "Label": LABEL,
        "ProgramArguments": [python or sys.executable, "-m", "office_os", "serve"],
        "WorkingDirectory": str(repo),
        "EnvironmentVariables": env,
        "RunAtLoad": True,
        "KeepAlive": {"SuccessfulExit": False},
        "ThrottleInterval": 30,
        "StandardOutPath": str(home / "Library" / "Logs" / "office-os.log"),
        "StandardErrorPath": str(home / "Library" / "Logs" / "office-os.log"),
    }
    return plistlib.dumps(plist).decode()


NOTIFY_LABEL = "com.aryan.office-os.notify"


def render_notify(every: int = 300, python: Optional[str] = None, repo: Path = REPO,
                  home: Optional[Path] = None) -> str:
    """A LaunchAgent that runs `office_os notify` once every `every` seconds."""
    home = home or Path.home()
    plist = {
        "Label": NOTIFY_LABEL,
        "ProgramArguments": [python or sys.executable, "-m", "office_os", "notify"],
        "WorkingDirectory": str(repo),
        "EnvironmentVariables": {"PYTHONPATH": str(repo), "HOME": str(home)},
        "RunAtLoad": True,
        "StartInterval": max(60, int(every)),
        "StandardOutPath": str(home / "Library" / "Logs" / "office-os-notify.log"),
        "StandardErrorPath": str(home / "Library" / "Logs" / "office-os-notify.log"),
    }
    return plistlib.dumps(plist).decode()
