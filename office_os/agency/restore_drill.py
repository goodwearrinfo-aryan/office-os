"""Office restore drill.

Restores the latest backup into a throwaway folder and checks that the job
board and settings load. The live state folder is never touched, nothing is
deleted, merged, sent or paid. Every outside call (listing, reading, copying,
the clock) is injected so tests stay offline and fast.
"""

from __future__ import annotations

import json
import re
import shutil
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Callable, List, Optional, Union

JOB_BOARD_FILE = "job_board.json"
SETTINGS_FILE = "settings.json"
LATEST_FILE = "latest.txt"
RESTORE_PREFIX = "restore-"

MISSING_BACKUP_DIR = "backup-dir-missing"
MISSING_LATEST = "latest-marker-missing"
MISSING_JOB_BOARD = "job-board-missing"
MISSING_SETTINGS = "settings-missing"

Lister = Callable[[Path], List[str]]
Reader = Callable[[Path], str]
Copier = Callable[[Path, Path], None]
Clock = Callable[[], str]


@dataclass
class RestoreDrillReport:
    """What the drill found: notes for the person reading it."""

    restored_from: Optional[str] = None
    restore_dir: Optional[str] = None
    notes: List[str] = field(default_factory=list)
    missing: List[str] = field(default_factory=list)

    def note(self, text: str) -> None:
        """Add a plain note."""
        self.notes.append(text)

    def mark_missing(self, code: str) -> None:
        """Record something that was not there."""
        if code not in self.missing:
            self.missing.append(code)


def default_lister(folder: Path) -> List[str]:
    """Sorted entry names in a folder; nothing when the folder is absent."""
    try:
        return sorted(entry.name for entry in Path(folder).iterdir())
    except OSError:
        return []


def default_reader(path: Path) -> str:
    """Text of a file."""
    return Path(path).read_text(encoding="utf-8")


def default_copier(source: Path, target: Path) -> None:
    """Copy a backup folder into the throwaway folder."""
    shutil.copytree(Path(source), Path(target))


def default_clock() -> str:
    """Current time as text, used only to name the throwaway folder."""
    return datetime.now().strftime("%Y%m%d-%H%M%S-%f")


def safe_folder_name(name: str) -> str:
    """Turn a backup name into a safe folder name."""
    cleaned = re.sub(r"[^A-Za-z0-9._-]+", "-", str(name)).strip("-")
    return cleaned or "backup"


def is_inside(path: Path, parent: Path) -> bool:
    """True when path sits inside parent."""
    try:
        Path(path).resolve().relative_to(Path(parent).resolve())
    except ValueError:
        return False
    return True


def restore_dir_for(workdir: Path, backup_name: str, clock: Clock) -> Path:
    """A throwaway folder inside the workdir for this drill."""
    stamp = safe_folder_name(clock())
    name = f"{RESTORE_PREFIX}{safe_folder_name(backup_name)}-{stamp}"
    return Path(workdir) / name


def pick_latest(
    backup_dir: Path, lister: Lister, reader: Reader
) -> Optional[str]:
    """Name of the latest backup, from the marker or the newest name."""
    backup_dir = Path(backup_dir)
    names = [name for name in lister(backup_dir) if (backup_dir / name).is_dir()]
    if not names:
        return None
    marker = backup_dir / LATEST_FILE
    if marker.is_file():
        try:
            named = reader(marker).strip()
        except OSError:
            named = ""
        if named and named in names:
            return named
    return sorted(names)[-1]


def check_job_board(path: Path, reader: Reader, report: RestoreDrillReport) -> None:
    """Read the job board file and note how many entries it holds."""
    if not Path(path).is_file():
        report.mark_missing(MISSING_JOB_BOARD)
        report.note("job board file not found")
        return
    try:
        data = json.loads(reader(path))
    except (OSError, ValueError):
        report.mark_missing(MISSING_JOB_BOARD)
        report.note("job board file could not be read")
        return
    if not isinstance(data, list):
        report.mark_missing(MISSING_JOB_BOARD)
        report.note("job board file is not a list")
        return
    report.note(f"job board loaded with {len(data)} entries")


def check_settings(path: Path, reader: Reader, report: RestoreDrillReport) -> None:
    """Read the settings file and note that it looks usable."""
    if not Path(path).is_file():
        report.mark_missing(MISSING_SETTINGS)
        report.note("settings file not found")
        return
    try:
        data = json.loads(reader(path))
    except (OSError, ValueError):
        report.mark_missing(MISSING_SETTINGS)
        report.note("settings file could not be read")
        return
    if not isinstance(data, dict):
        report.mark_missing(MISSING_SETTINGS)
        report.note("settings file is not a set of values")
        return
    report.note(f"settings loaded with {len(data)} values")


def restore_backup(
    backup_dir: Path,
    workdir: Path,
    backup_name: str,
    copier: Copier,
    report: RestoreDrillReport,
    clock: Clock = default_clock,
) -> Union[Path, bool]:
    """Copy one backup into a throwaway folder; a failure is noted, not raised."""
    source = Path(backup_dir) / backup_name
    target = restore_dir_for(workdir, backup_name, clock)
    if not is_inside(target, workdir):
        report.note("restore target would leave the workdir")
        return False
    try:
        copier(source, target)
    except OSError as error:
        report.note(f"restore copy failed: {error}")
        return False
    report.restored_from = backup_name
    report.restore_dir = str(target)
    report.note(f"restored {backup_name} into {target.name}")
    return target


def drill(
    backup_dir: Path,
    workdir: Path,
    *,
    lister: Lister = default_lister,
    reader: Reader = default_reader,
    copier: Copier = default_copier,
    clock: Clock = default_clock,
) -> RestoreDrillReport:
    """Restore the latest backup into a throwaway folder and check it loads."""
    report = RestoreDrillReport()
    backup_dir = Path(backup_dir)
    workdir = Path(workdir)
    workdir.mkdir(parents=True, exist_ok=True)

    if not backup_dir.is_dir():
        report.mark_missing(MISSING_BACKUP_DIR)
        report.note("backup folder not found")
        return report

    latest = pick_latest(backup_dir, lister, reader)
    if not latest:
        report.mark_missing(MISSING_LATEST)
        report.note("no backup found to restore")
        return report

    target = restore_backup(backup_dir, workdir, latest, copier, report, clock)
    if not isinstance(target, Path):
        return report

    check_job_board(target / JOB_BOARD_FILE, reader, report)
    check_settings(target / SETTINGS_FILE, reader, report)
    return report
