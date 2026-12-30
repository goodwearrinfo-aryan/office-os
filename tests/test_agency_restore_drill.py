"""Tests for the Office restore drill.

Everything here is made-up data in temporary folders. No network, no real
sleep, no keys, and the live state folder is only ever checked for being
left alone.
"""

from __future__ import annotations

import json
from dataclasses import dataclass
from pathlib import Path

import pytest

from office_os.agency.restore_drill import (
    JOB_BOARD_FILE,
    LATEST_FILE,
    MISSING_BACKUP_DIR,
    MISSING_JOB_BOARD,
    MISSING_LATEST,
    MISSING_SETTINGS,
    RESTORE_PREFIX,
    SETTINGS_FILE,
    RestoreDrillReport,
    check_job_board,
    check_settings,
    default_clock,
    default_copier,
    default_lister,
    default_reader,
    drill,
    is_inside,
    pick_latest,
    restore_backup,
    restore_dir_for,
    safe_folder_name,
)


@dataclass
class OfficeSettings:
    """A small Office Settings object, never a plain dict."""

    shop_name: str
    city: str
    currency: str
    open_hour: int


@pytest.fixture
def office() -> OfficeSettings:
    """Made-up Office settings used by the drill tests."""
    return OfficeSettings(
        shop_name="Kiran Kirana Office",
        city="Nagpur",
        currency="INR",
        open_hour=9,
    )


def settings_text(office: OfficeSettings) -> str:
    """Settings file text built from the Office Settings object."""
    return json.dumps(
        {
            "shop_name": office.shop_name,
            "city": office.city,
            "currency": office.currency,
            "open_hour": office.open_hour,
        }
    )


def make_backup(
    backup_dir: Path,
    name: str,
    office: OfficeSettings,
    *,
    jobs: str = "[]",
    settings: str | None = None,
) -> Path:
    """Write a made-up backup folder and return its path."""
    folder = backup_dir / name
    folder.mkdir(parents=True, exist_ok=True)
    (folder / JOB_BOARD_FILE).write_text(jobs, encoding="utf-8")
    (folder / SETTINGS_FILE).write_text(
        settings_text(office) if settings is None else settings, encoding="utf-8"
    )
    return folder


def make_live_state(tmp_path: Path) -> Path:
    """A stand-in live state folder that must never be touched."""
    live = tmp_path / "live-state"
    live.mkdir(parents=True, exist_ok=True)
    (live / JOB_BOARD_FILE).write_text('[{"id": "live-1"}]', encoding="utf-8")
    (live / SETTINGS_FILE).write_text(
        settings_text(OfficeSettings("Live", "Pune", "INR", 8)), encoding="utf-8"
    )
    return live


def test_default_lister_lists_names(tmp_path: Path) -> None:
    """The default lister returns sorted entry names."""
    (tmp_path / "b").mkdir()
    (tmp_path / "a").mkdir()
    assert default_lister(tmp_path) == ["a", "b"]


def test_default_lister_missing_folder_is_empty(tmp_path: Path) -> None:
    """A folder that is not there simply lists nothing."""
    assert default_lister(tmp_path / "nope") == []


def test_default_reader_reads_text(tmp_path: Path) -> None:
    """The default reader returns file text."""
    path = tmp_path / "note.txt"
    path.write_text("hello Office", encoding="utf-8")
    assert default_reader(path) == "hello Office"


def test_default_copier_copies_folder(tmp_path: Path) -> None:
    """The default copier copies a backup folder into the throwaway folder."""
    source = tmp_path / "backup-1"
    source.mkdir()
    (source / JOB_BOARD_FILE).write_text("[]", encoding="utf-8")
    target = tmp_path / "restore"
    default_copier(source, target)
    assert (target / JOB_BOARD_FILE).is_file()


def test_default_clock_is_iso_text() -> None:
    """The default clock gives a non-empty time string."""
    assert default_clock()


def test_pick_latest_uses_marker(tmp_path: Path) -> None:
    """latest.txt wins when it names a backup that exists."""
    backup_dir = tmp_path / "backups"
    backup_dir.mkdir()
    (backup_dir / "backup-2024-01-01").mkdir()
    (backup_dir / "backup-2024-06-01").mkdir()
    (backup_dir / LATEST_FILE).write_text("backup-2024-06-01\n", encoding="utf-8")
    assert pick_latest(backup_dir, default_lister, default_reader) == "backup-2024-06-01"


def test_pick_latest_falls_back_to_newest_name(tmp_path: Path) -> None:
    """Without a usable marker the newest name is chosen."""
    backup_dir = tmp_path / "backups"
    backup_dir.mkdir()
    (backup_dir / "backup-2024-01-01").mkdir()
    (backup_dir / "backup-2024-09-01").mkdir()
    (backup_dir / LATEST_FILE).write_text("gone", encoding="utf-8")
    assert pick_latest(backup_dir, default_lister, default_reader) == "backup-2024-09-01"


def test_pick_latest_empty_dir(tmp_path: Path) -> None:
    """No backups means no choice."""
    backup_dir = tmp_path / "backups"
    backup_dir.mkdir()
    assert pick_latest(backup_dir, default_lister, default_reader) is None


def test_safe_folder_name_strips_odd_characters() -> None:
    """Odd characters become dashes so the folder name stays safe."""
    assert safe_folder_name("a/b c:d") == "a-b-c-d"
    assert safe_folder_name("///") == "backup"


def test_restore_dir_for_stays_in_workdir(tmp_path: Path) -> None:
    """The throwaway folder name carries the prefix and sits in the workdir."""
    workdir = tmp_path / "work"
    workdir.mkdir()
    target = restore_dir_for(workdir, "backup-1", default_clock)
    assert target.name.startswith(RESTORE_PREFIX)
    assert is_inside(target, workdir)


def test_is_inside_rejects_outside(tmp_path: Path) -> None:
    """A folder outside the parent is not inside it."""
    assert is_inside(tmp_path / "a", tmp_path) is True
    assert is_inside(tmp_path.parent / "elsewhere", tmp_path) is False


def test_check_job_board_ok(tmp_path: Path) -> None:
    """A readable job board list is reported as loaded."""
    path = tmp_path / JOB_BOARD_FILE
    path.write_text('[{"id": "j1"}]', encoding="utf-8")
    report = RestoreDrillReport()
    check_job_board(path, default_reader, report)
    assert report.missing == []
    assert any("1 entries" in note for note in report.notes)


def test_check_job_board_missing(tmp_path: Path) -> None:
    """A missing job board file is marked missing."""
    report = RestoreDrillReport()
    check_job_board(tmp_path / JOB_BOARD_FILE, default_reader, report)
    assert MISSING_JOB_BOARD in report.missing


def test_check_job_board_bad_json(tmp_path: Path) -> None:
    """Unreadable job board text is marked missing."""
    path = tmp_path / JOB_BOARD_FILE
    path.write_text("not json", encoding="utf-8")
    report = RestoreDrillReport()
    check_job_board(path, default_reader, report)
    assert MISSING_JOB_BOARD in report.missing


def test_check_job_board_not_a_list(tmp_path: Path) -> None:
    """A job board that is not a list is marked missing."""
    path = tmp_path / JOB_BOARD_FILE
    path.write_text('{"id": "j1"}', encoding="utf-8")
    report = RestoreDrillReport()
    check_job_board(path, default_reader, report)
    assert MISSING_JOB_BOARD in report.missing


def test_check_settings_ok(tmp_path: Path, office: OfficeSettings) -> None:
    """A readable settings file is reported as loaded."""
    path = tmp_path / SETTINGS_FILE
    path.write_text(settings_text(office), encoding="utf-8")
    report = RestoreDrillReport()
    check_settings(path, default_reader, report)
    assert report.missing == []
    assert any("values" in note for note in report.notes)


def test_check_settings_missing(tmp_path: Path) -> None:
    """A missing settings file is marked missing."""
    report = RestoreDrillReport()
    check_settings(tmp_path / SETTINGS_FILE, default_reader, report)
    assert MISSING_SETTINGS in report.missing


def test_check_settings_bad_json(tmp_path: Path) -> None:
    """Unreadable settings text is marked missing."""
    path = tmp_path / SETTINGS_FILE
    path.write_text("nope", encoding="utf-8")
    report = RestoreDrillReport()
    check_settings(path, default_reader, report)
    assert MISSING_SETTINGS in report.missing


def test_check_settings_not_a_dict(tmp_path: Path) -> None:
    """Settings that are not a set of values are marked missing."""
    path = tmp_path / SETTINGS_FILE
    path.write_text("[1, 2]", encoding="utf-8")
    report = RestoreDrillReport()
    check_settings(path, default_reader, report)
    assert MISSING_SETTINGS in report.missing


def test_restore_backup_success(tmp_path: Path, office: OfficeSettings) -> None:
    """A good copy returns the throwaway folder and fills the report."""
    backup_dir = tmp_path / "backups"
    make_backup(backup_dir, "backup-1", office, jobs='[{"id": "j1"}]')
    workdir = tmp_path / "work"
    workdir.mkdir()
    report = RestoreDrillReport()
    done = restore_backup(
        backup_dir,
        workdir,
        "backup-1",
        default_copier,
        report,
        lambda: "20240101-000000-000000",
    )
    assert isinstance(done, Path)
    assert report.restored_from == "backup-1"
    assert report.restore_dir == str(done)
    assert (done / JOB_BOARD_FILE).is_file()


def test_restore_backup_reports_failure(tmp_path: Path) -> None:
    """A copier that fails is noted, not raised."""

    def broken_copier(source: Path, target: Path) -> None:
        raise OSError("no room")

    report = RestoreDrillReport()
    done = restore_backup(
        tmp_path,
        tmp_path / "out",
        "backup-1",
        broken_copier,
        report,
        lambda: "20240101-000000-000000",
    )
    assert done is False
    assert any("restore copy failed" in note for note in report.notes)


def test_drill_success(tmp_path: Path, office: OfficeSettings) -> None:
    """A full drill restores the latest backup and checks it loads."""
    backup_dir = tmp_path / "backups"
    make_backup(backup_dir, "backup-1", office, jobs='[{"id": "j1"}]')
    workdir = tmp_path / "work"
    report = drill(backup_dir, workdir)
    assert report.restored_from == "backup-1"
    assert report.missing == []
    assert any("job board loaded" in note for note in report.notes)
    assert any("settings loaded" in note for note in report.notes)


def test_drill_missing_backup_dir(tmp_path: Path) -> None:
    """A missing backup folder is reported, not raised."""
    report = drill(tmp_path / "nope", tmp_path / "work")
    assert MISSING_BACKUP_DIR in report.missing


def test_drill_no_backups(tmp_path: Path) -> None:
    """An empty backup folder is reported as no latest backup."""
    backup_dir = tmp_path / "backups"
    backup_dir.mkdir()
    report = drill(backup_dir, tmp_path / "work")
    assert MISSING_LATEST in report.missing


def test_drill_leaves_live_state_alone(tmp_path: Path, office: OfficeSettings) -> None:
    """The live state folder is never touched by the drill."""
    live = make_live_state(tmp_path)
    before_jobs = (live / JOB_BOARD_FILE).read_text(encoding="utf-8")
    before_settings = (live / SETTINGS_FILE).read_text(encoding="utf-8")
    backup_dir = tmp_path / "backups"
    make_backup(backup_dir, "backup-1", office, jobs='[{"id": "j1"}]')
    drill(backup_dir, tmp_path / "work")
    assert (live / JOB_BOARD_FILE).read_text(encoding="utf-8") == before_jobs
    assert (live / SETTINGS_FILE).read_text(encoding="utf-8") == before_settings


def test_drill_reports_missing_files_in_backup(tmp_path: Path, office: OfficeSettings) -> None:
    """A backup missing its files is noted as missing."""
    backup_dir = tmp_path / "backups"
    folder = backup_dir / "backup-1"
    folder.mkdir(parents=True)
    (folder / SETTINGS_FILE).write_text(settings_text(office), encoding="utf-8")
    report = drill(backup_dir, tmp_path / "work")
    assert MISSING_JOB_BOARD in report.missing
    assert report.missing.count(MISSING_SETTINGS) == 0
