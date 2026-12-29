"""Tests for office_os/agency/restore_drill.py."""

import os
from typing import Callable, List

import pytest

from office_os.agency.restore_drill import drill


def make_list_func(items: List[str]) -> Callable[[str], List[str]]:
    """Factory for a list_backups callable that returns a static list."""
    def _list(_: str) -> List[str]:
        return list(items)
    return _list


def make_settings_func(items: List[str]) -> Callable[[str], List[str]]:
    """Factory for a list_settings callable that returns a static list."""
    def _list(_: str) -> List[str]:
        return list(items)
    return _list


def make_read_func(value: str) -> Callable[[str, str], str]:
    """Factory for a read_job / read_setting callable that returns a static value."""
    def _read(_: str, __: str) -> str:
        return value
    return _read


def make_jobs_func(jobs: List[str]) -> Callable[[str], List[str]]:
    """Factory for a list_jobs callable that returns a static list."""
    def _list(_: str) -> List[str]:
        return list(jobs)
    return _list


def test_drill_basic_restore_and_missing_items(tmp_path):
    """Test that drill restores backup and reports missing items correctly."""
    # Create backup directory structure
    backup_dir = tmp_path / "backup"
    backup_dir.mkdir()
    # Create two backup folders, latest is "backup_2"
    (backup_dir / "backup_1").mkdir()
    (backup_dir / "backup_2").mkdir()

    # Add a job folder in backup_2
    job_dir = backup_dir / "backup_2" / "job_a"
    job_dir.mkdir()
    # Create a dummy file inside job_a
    (job_dir / "data.txt").write_bytes(b"dummy data")

    # Add a settings file in backup_2 (not a job)
    setting_file = backup_dir / "backup_2" / "settings.txt"
    setting_file.write_bytes(b"setting value")

    # Create workdir (empty initially)
    workdir = tmp_path / "workdir"
    workdir.mkdir()

    # Define injected callables
    list_backups = make_list_func([str(backup_dir / "backup_1"), str(backup_dir / "backup_2")])
    list_jobs = make_jobs_func([])  # No jobs in workdir initially
    list_settings = make_settings_func([])  # No settings in workdir initially
    read_job = make_read_func("")  # Not used in this test
    read_setting = make_read_func("")  # Not used in this test

    # Run drill
    missing_jobs, missing_settings = drill(
        backup_dir=str(backup_dir),
        workdir=str(workdir),
        list_backups=list_backups,
        list_jobs=list_jobs,
        list_settings=list_settings,
        read_job=read_job,
        read_setting=read_setting,
    )

    # Verify that the latest backup was used and missing items are reported
    assert missing_jobs == ["job_a"]
    assert missing_settings == ["settings.txt"]

    # Verify that the job folder was restored into workdir
    restored_job_path = workdir / "job_a"
    assert restored_job_path.is_dir()
    data_file = restored_job_path / "data.txt"
    assert data_file.is_file()
    assert data_file.read_bytes() == b"dummy data"

    # Verify that the settings file was restored into workdir
    restored_setting_path = workdir / "settings.txt"
    assert restored_setting_path.is_file()
    assert restored_setting_path.read_bytes() == b"setting value"


def test_drill_no_backups(tmp_path):
    """Test drill when no backup folders exist."""
    workdir = tmp_path / "workdir"
    workdir.mkdir()

    list_backups = make_list_func([])
    list_jobs = make_jobs_func([])
    list_settings = make_settings_func([])
    read_job = make_read_func("")
    read_setting = make_read_func("")

    missing_jobs, missing_settings = drill(
        backup_dir=str(tmp_path),
        workdir=str(workdir),
        list_backups=list_backups,
        list_jobs=list_jobs,
        list_settings=list_settings,
        read_job=read_job,
        read_setting=read_setting,
    )

    assert missing_jobs == []
    assert missing_settings == []


def test_drill_missing_jobs_only(tmp_path):
    """Test drill when only job folders are missing."""
    backup_dir = tmp_path / "backup"
    backup_dir.mkdir()
    (backup_dir / "backup_1").mkdir()

    job_dir = backup_dir / "backup_1" / "job_b"
    job_dir.mkdir()
    (job_dir / "info.txt").write_bytes(b"job info")

    workdir = tmp_path / "workdir"
    workdir.mkdir()
    # Simulate existing job in workdir but different name
    (workdir / "job_c").mkdir()
    (workdir / "job_c" / "data.txt").write_bytes(b"c data")

    list_backups = make_list_func([str(backup_dir / "backup_1")])
    list_jobs = make_jobs_func(["job_c"])  # job_c exists in workdir
    list_settings = make_settings_func([])
    read_job = make_read_func("")
    read_setting = make_read_func("")

    missing_jobs, missing_settings = drill(
        backup_dir=str(backup_dir),
        workdir=str(workdir),
        list_backups=list_backups,
        list_jobs=list_jobs,
        list_settings=list_settings,
        read_job=read_job,
        read_setting=read_setting,
    )

    # job_b is missing, job_c is present
    assert missing_jobs == ["job_b"]
    assert missing_settings == []


def test_drill_missing_settings_only(tmp_path):
    """Test drill when only settings files are missing."""
    backup_dir = tmp_path / "backup"
    backup_dir.mkdir()
    (backup_dir / "backup_1").mkdir()

    # Add a settings file (not a job)
    setting_file = backup_dir / "backup_1" / "settings.cfg"
    setting_file.write_bytes(b"setting content")

    workdir = tmp_path / "workdir"
    workdir.mkdir()
    # No settings in workdir
    list_backups = make_list_func([str(backup_dir / "backup_1")])
    list_jobs = make_jobs_func([])
    list_settings = make_settings_func([])
    read_job = make_read_func("")
    read_setting = make_read_func("")

    missing_jobs, missing_settings = drill(
        backup_dir=str(backup_dir),
        workdir=str(workdir),
        list_backups=list_backups,
        list_jobs=list_jobs,
        list_settings=list_settings,
        read_job=read_job,
        read_setting=read_setting,
    )

    # Settings file is missing, jobs are absent (none)
    assert missing_jobs == []
    assert missing_settings == ["settings.cfg"]
