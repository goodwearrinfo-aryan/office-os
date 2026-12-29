"""Restore latest backup into a throwaway folder and report missing items.

The function never touches the live state folder. All external interactions are
injected via callables supplied by the caller.
"""

import os
from datetime import datetime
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
    """Restore latest backup and report missing job board and settings items.

    Args:
        backup_dir: Directory containing backup subfolders.
        workdir: Temporary directory for the restore operation (not the live state).
        list_backups: Function to list backup folder names in *backup_dir*.
        list_jobs: Function to list job identifiers in *workdir*.
        list_settings: Function to list setting keys in *workdir*.
        read_job: Function to read a job identifier from *workdir*.
        read_setting: Function to read a setting value from *workdir*.

    Returns:
        A tuple of two lists:
        - missing_jobs: Job identifiers present in the backup but absent in workdir.
        - missing_settings: Setting keys present in the backup but absent in workdir.
    """
    # Find the latest backup folder (lexicographically greatest name assumed)
    backup_folders = list_backups(backup_dir)
    if not backup_folders:
        return [], []
    latest_backup = max(backup_folders)

    # Extract job identifiers from the latest backup (subdirectories)
    backup_jobs = []
    for entry in os.listdir(latest_backup):
        job_path = os.path.join(latest_backup, entry)
        if os.path.isdir(job_path):
            backup_jobs.append(entry)

    # Extract setting identifiers (files, not subdirectories named jobs)
    backup_settings = []
    for entry in os.listdir(latest_backup):
        entry_path = os.path.join(latest_backup, entry)
        if os.path.isfile(entry_path):
            backup_settings.append(entry)

    # Determine what is missing in the live workdir
    missing_jobs = [job for job in backup_jobs if job not in list_jobs(workdir)]
    missing_settings = [setting for setting in backup_settings if setting not in list_settings(workdir)]

    # Perform the restore (copy backup into workdir)
    for job in backup_jobs:
        src = os.path.join(latest_backup, job)
        dst = os.path.join(workdir, job)
        if os.path.isdir(src):
            os.makedirs(dst, exist_ok=True)
            for item in os.listdir(src):
                src_item = os.path.join(src, item)
                dst_item = os.path.join(dst, item)
                if os.path.isdir(src_item):
                    os.makedirs(dst_item, exist_ok=True)
                else:
                    with open(src_item, "rb") as f_in, open(dst_item, "wb") as f_out:
                        f_out.write(f_in.read())

    for setting in backup_settings:
        src = os.path.join(latest_backup, setting)
        dst = os.path.join(workdir, setting)
        if os.path.isfile(src):
            with open(src, "rb") as f_in, open(dst, "wb") as f_out:
                f_out.write(f_in.read())

    return missing_jobs, missing_settings
