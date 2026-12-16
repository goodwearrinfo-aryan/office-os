"""Where things live. Every path can be overridden by an environment variable.

Defaults follow the office layout on the Mac:
  ~/office/brain/brain.db        brain database (read only from here)
  ~/office/brain/inbox/          brain inbox, one markdown file per task
  ~/office/reports/              daily briefs (brief-YYYY-MM-DD.md)
  ~/ai-office/data/office-inbox  mini worker inbox, one JSON file per task
  ~/ai-office/data/office-outbox mini worker answers
  ~/.office-os/                  Office OS's own sign-in tokens and audit log
  ~/office/brain/duet.py         Duet CLI, which Office OS calls to approve or decline
If the brain's config.yaml is readable and names its paths, those win over
the defaults (environment variables still win over both).
"""
from __future__ import annotations

import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Mapping, Optional


def _home() -> Path:
    return Path(os.environ.get("HOME") or Path.home())


def _brain_yaml_paths(office_tree: Path) -> Dict[str, str]:
    """Read paths.* from brain/config.yaml without needing PyYAML.

    Only the flat `paths:` block is read, as `key: "value"` lines indented
    under it. Anything else in the file is ignored.
    """
    cfg = office_tree / "brain" / "config.yaml"
    try:
        text = cfg.read_text()
    except OSError:
        return {}
    out: Dict[str, str] = {}
    in_paths = False
    for line in text.splitlines():
        if re.match(r"^paths:\s*$", line):
            in_paths = True
            continue
        if in_paths:
            if line and not line[0].isspace():
                break
            m = re.match(r"^\s+(\w+):\s*['\"]?([^'\"#]+?)['\"]?\s*(#.*)?$", line)
            if m:
                out[m.group(1)] = m.group(2).strip()
    return out


def brain_agent_cycles(office_tree: Path) -> Dict[str, int]:
    """agents.<name>.cycle_seconds from brain/config.yaml, without PyYAML."""
    try:
        text = (office_tree / "brain" / "config.yaml").read_text()
    except OSError:
        return {}
    out: Dict[str, int] = {}
    in_agents = False
    current: Optional[str] = None
    for line in text.splitlines():
        if re.match(r"^agents:\s*(#.*)?$", line):
            in_agents = True
            continue
        if not in_agents:
            continue
        if line and not line[0].isspace() and not line.lstrip().startswith("#"):
            break
        m = re.match(r"^  (\w+):\s*(#.*)?$", line)
        if m:
            current = m.group(1)
            continue
        m = re.match(r"^\s{4,}cycle_seconds:\s*(\d+)", line)
        if m and current:
            out[current] = int(m.group(1))
    return out


@dataclass(frozen=True)
class Settings:
    office_tree: Path
    brain_db: Path
    brain_inbox: Path
    reports: Path
    mini_root: Path
    host: str = "127.0.0.1"
    port: int = 4747
    token: Optional[str] = None
    extra: Dict[str, str] = field(default_factory=dict)
    state_dir: Optional[Path] = None
    duet_cli: Optional[Path] = None
    duet_python: Optional[str] = None

    @property
    def state(self) -> Path:
        """Office OS's own folder: sign-in tokens and the audit log live here."""
        return self.state_dir or (self.office_tree.parent / ".office-os")

    @property
    def tokens_file(self) -> Path:
        return self.state / "tokens.json"

    @property
    def audit_log(self) -> Path:
        return self.state / "audit.jsonl"

    @property
    def duet_command(self) -> list:
        """How to run the office's Duet CLI, which owns approving and declining."""
        cli = self.duet_cli or (self.office_tree / "brain" / "duet.py")
        if self.duet_python:
            py = self.duet_python
        else:
            venv = self.office_tree / "brain" / ".venv" / "bin" / "python3"
            py = str(venv) if venv.exists() else sys.executable
        return [py, str(cli)]

    @property
    def mini_inbox(self) -> Path:
        return self.mini_root / "data" / "office-inbox"

    @property
    def mini_outbox(self) -> Path:
        return self.mini_root / "data" / "office-outbox"

    @property
    def mini_results(self) -> Path:
        return self.mini_root / "data" / "office-results"

    @property
    def mini_stop_file(self) -> Path:
        return self.mini_root / "STOP"


def _read_token_file(path: Optional[str]) -> Optional[str]:
    """Read the API token from a file, so it never has to sit in a plist or a shell rc."""
    if not path:
        return None
    try:
        token = Path(path).expanduser().read_text().strip()
    except OSError as exc:
        raise ValueError(f"can't read OFFICE_OS_TOKEN_FILE: {exc}")
    return token or None


def load(env: Optional[Mapping[str, str]] = None) -> Settings:
    env = os.environ if env is None else env
    home = Path(env.get("HOME") or _home())
    office_tree = Path(env.get("OFFICE_TREE", str(home / "office"))).expanduser()
    from_yaml = _brain_yaml_paths(office_tree)

    def pick(env_name: str, yaml_key: str, default: Path) -> Path:
        if env.get(env_name):
            return Path(env[env_name]).expanduser()
        if from_yaml.get(yaml_key):
            return Path(from_yaml[yaml_key]).expanduser()
        return default

    port_raw = env.get("OFFICE_OS_PORT", "4747")
    try:
        port = int(port_raw)
    except ValueError:
        raise ValueError(f"OFFICE_OS_PORT must be a number, got {port_raw!r}")

    return Settings(
        office_tree=office_tree,
        brain_db=pick("OFFICE_BRAIN_DB", "db", office_tree / "brain" / "brain.db"),
        brain_inbox=pick("OFFICE_BRAIN_INBOX", "inbox", office_tree / "brain" / "inbox"),
        reports=pick("OFFICE_REPORTS", "reports", office_tree / "reports"),
        mini_root=Path(env.get("MINI_OFFICE_ROOT", str(home / "ai-office"))).expanduser(),
        host=env.get("OFFICE_OS_HOST", "127.0.0.1"),
        port=port,
        token=env.get("OFFICE_OS_TOKEN") or _read_token_file(env.get("OFFICE_OS_TOKEN_FILE")),
        state_dir=Path(env["OFFICE_OS_STATE"]).expanduser() if env.get("OFFICE_OS_STATE") else
        home / ".office-os",
        duet_cli=Path(env["OFFICE_DUET_CLI"]).expanduser() if env.get("OFFICE_DUET_CLI") else None,
        duet_python=env.get("OFFICE_DUET_PYTHON") or None,
    )
