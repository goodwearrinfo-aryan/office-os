"""Tests for office_os.agency.restore_drill."""

import os
from typing import Callable, List, Tuple

import pytest

from office_os.agency.restore_drill import drill


# ----------------------------------------------------------------------
# Helper fixtures
# ----------------------------------------------------------------------
@pytest.fixture
def mock_backups():
    """Return a function that lists backup folders sorted newest first."""
    def _mock(backup_dir: str) -> List[str]:
        # Create a few fake backup directories for the test
        return ["backup-20230101000000", "backup-20230102000000"]
    return _mock


@pytest.fixture
def mock_jobs():
    """Return a function that lists job IDs in the work directory."""
    def _mock(workdir: str) -> List[str]:
        # Simulate two jobs in the restored workdir
        return ["job-1", "job-2"]
    return _mock


@pytest.fixture
def mock_settings():
    """Return a function that lists setting keys in the work directory."""
    def _mock(workdir: str) -> List[str]:
        # Simulate three settings in the restored workdir
        return ["setting-a", "setting-b", "setting-c"]
    return _mock


@pytest.fixture
def mock_read_job():
    """Return a function that reads a job's data from the work directory."""
    def _mock(job_path: str) -> str:
        # Simulate that job-1 loads fine, job-2 raises an error
        if "job-2" in job_path:
            raise Exception("simulated failure")
        return "job data"
    return _mock


@pytest.fixture
def mock_read_setting():
    """Return a function that reads a setting value from the work directory."""
    def _mock(workdir: str, key: str) -> str:
        # Simulate that setting-c loads fine, setting-b raises an error
        if key == "setting-b":
            raise Exception("simulated failure")
        return f"value of {key}"
    return _mock


# ----------------------------------------------------------------------
# Test case
# ----------------------------------------------------------------------
def test_drill_restores_latest_backup_and_reports_missing(
    mock_backups,
    mock_jobs,
    mock_settings,
    mock_read_job,
    mock_read_setting,
    tmp_path,
):
    """
    The latest backup should be copied into the temporary work directory,
    jobs and settings should be loaded, and any that fail to load should be
    reported as missing.
    """
    # Arrange: set up directories
    backup_dir = tmp_path / "backups"
    workdir = tmp_path / "work"

    # Create the backup folders with the expected naming
    (backup_dir / "backup-20230101000000").mkdir(parents=True)
    (backup_dir / "backup-20230102000000").mkdir(parents=True)

    # Inside the latest backup, create a job folder and a settings file
    job_dir = backup_dir / "backup-20230102000000" / "job-1"
    job_dir.mkdir(parents=True)
    (job_dir / "data.txt").write_text("job data")

    setting_file = backup_dir / "backup-20230102000000" / "setting-a.txt"
    setting_file.write_text("value of setting-a")

    # Act: call the drill function with injected helpers
    missing_jobs, missing_settings = drill(
        backup_dir=str(backup_dir),
        workdir=str(workdir),
        list_backups=mock_backups,
        list_jobs=mock_jobs,
        list_settings=mock_settings,
        read_job=mock_read_job,
        read_setting=mock_read_setting,
    )

    # Assert: the latest backup was used (20230102000000)
    # The work directory should now contain the job and setting files
    assert (workdir / "job-1" / "data.txt").exists()
    assert (workdir / "setting-a.txt").exists()

    # Assert: job-2 is missing because its read failed
    assert missing_jobs == ["job-2"]

    # Assert: setting-b is missing because its read failed
    assert missing_settings == ["setting-b"]
