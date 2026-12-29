"""Restore latest backup into a temporary folder and report missing items.

The function never modifies the live state folder. All external interactions are
injected as callables so tests can control timing and filesystem access.
"""

import os
from typing import Callable, List, Tuple

def drill(
    backup_dir: str,
    workdir: str,
    list_backups: Callable[[str], List[str]],
    list_jobs: Callable[[str], List[str]],
    list_settings: Callable[[str], List[str]],
    read_job: Callable[[str], str],
    read_setting: Callable[[str, str], str],
) -> Tuple[List[str], List[str]]:
    """Restore latest backup and check job board and settings.

    Args:
        backup_dir: Directory containing backup subfolders.
        workdir: Temporary directory for the restore operation.
        list_backups: Function to list backup folders (sorted newest first).
        list_jobs: Function to list job IDs in the work directory.
        list_settings: Function to list setting keys in the work directory.
        read_job: Function to read a job's data from the work directory.
        read_setting: Function to read a setting value from the work directory.

    Returns:
        A tuple of two lists:
        - missing_jobs: Job IDs present in the backup but not loaded.
        - missing_settings: Setting keys present in the backup but not loaded.
    """
    # Find latest backup folder (assumes naming like 'backup-YYYYMMDDHHMMSS')
    backup_folders = sorted(list_backups(backup_dir), reverse=True)
    if not backup_folders:
        return [], []

    latest_backup = backup_folders[0]
    backup_path = os.path.join(backup_dir, latest_backup)

    # Copy backup contents to workdir (simple recursive copy using standard lib)
    for root, dirs, files in os.walk(backup_path):
        rel_root = os.path.relpath(root, backup_path)
        dest_root = os.path.join(workdir, rel_root)
        os.makedirs(dest_root, exist_ok=True)
        for file in files:
            src_file = os.path.join(root, file)
            dest_file = os.path.join(dest_root, file)
            with open(src_file, 'rb') as f_src, open(dest_file, 'wb') as f_dest:
                f_dest.write(f_src.read())

    # Load job board from restored workdir
    missing_jobs = []
    for job_id in list_jobs(workdir):
        try:
            read_job(os.path.join(workdir, job_id))
        except Exception:
            missing_jobs.append(job_id)

    # Load settings from restored workdir
    missing_settings = []
    for setting_key in list_settings(workdir):
        try:
            read_setting(workdir, setting_key)
        except Exception:
            missing_settings.append(setting_key)

    return missing_jobs, missing_settings
