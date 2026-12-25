"""Keep the Space's decisions across restarts, free: a private Hugging Face dataset.

A free Space's disk is wiped when it restarts. With two Space secrets set,
the state folder (checks, releases, runs, the audit log) is copied from a
private dataset repo at start, and copied back after every decision and on
a timer when something changed:

  OFFICE_STATE_REPO   the dataset, e.g. aryan11142/office-os-state (made private if missing)
  HF_TOKEN            a Hugging Face token that can write to it

Only data files go up (.json, .jsonl); lock and temp files stay behind. The
token is never logged or shown.
"""
from __future__ import annotations

import hashlib
import os
import threading
import time
from pathlib import Path
from typing import Any, Dict, Optional

PATTERNS = ["*.json", "*.jsonl", "**/*.json", "**/*.jsonl"]


class StateSync:
    def __init__(self, state_dir: Path, env: Optional[Dict[str, str]] = None, api: Any = None):
        env = dict(os.environ if env is None else env)
        self.dir = Path(state_dir)
        self.repo = env.get("OFFICE_STATE_REPO", "").strip()
        self.token = env.get("HF_TOKEN", "").strip()
        self.enabled = bool(self.repo and self.token)
        self._api = api
        self._last = ""
        self._lock = threading.Lock()
        self.last_error = ""
        self.last_push = 0.0

    def api(self):
        if self._api is None:
            from huggingface_hub import HfApi
            self._api = HfApi(token=self.token)
        return self._api

    def status(self) -> str:
        if not self.enabled:
            return ("Decisions are kept only until the Space restarts. To keep them, add the Space "
                    "secrets OFFICE_STATE_REPO and HF_TOKEN.")
        if self.last_error:
            return f"Saving to {self.repo} failed last time: {self.last_error}"
        when = time.strftime("%H:%M UTC", time.gmtime(self.last_push)) if self.last_push else "not yet"
        return f"Decisions are saved to the private dataset {self.repo} (last saved {when})."

    def _fingerprint(self) -> str:
        h = hashlib.sha256()
        if self.dir.is_dir():
            for p in sorted(self.dir.rglob("*")):
                if p.is_file() and p.suffix in (".json", ".jsonl"):
                    h.update(str(p.relative_to(self.dir)).encode())
                    h.update(p.read_bytes())
        return h.hexdigest()

    def pull(self) -> bool:
        """Copy the saved state down at start. Returns True if something was restored."""
        if not self.enabled:
            return False
        api = self.api()
        try:
            api.create_repo(self.repo, repo_type="dataset", private=True, exist_ok=True)
            self.dir.mkdir(parents=True, exist_ok=True)
            api.snapshot_download(repo_id=self.repo, repo_type="dataset", local_dir=str(self.dir),
                                  allow_patterns=PATTERNS)
        except Exception as exc:  # no saved state yet, or the Hub is down: start fresh, say why
            self.last_error = type(exc).__name__
            return False
        self.last_error = ""
        self._last = self._fingerprint()
        return True

    def push(self, reason: str = "update") -> bool:
        """Copy the state up if it changed since the last push."""
        if not self.enabled:
            return False
        with self._lock:
            now = self._fingerprint()
            if now == self._last:
                return False
            try:
                self.api().upload_folder(repo_id=self.repo, repo_type="dataset", folder_path=str(self.dir),
                                         allow_patterns=PATTERNS, commit_message=f"office-os: {reason}")
            except Exception as exc:
                self.last_error = type(exc).__name__
                return False
            self._last, self.last_error, self.last_push = now, "", time.time()
            return True
