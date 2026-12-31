"""Desk shows a working copy of the public Office files."""

from __future__ import annotations

from pathlib import Path
import json

import office_os.app_workspace as app_workspace
import office_os.app_changes as app_changes


class Desk:
    """One owner's working copy of the public office-os files."""

    def __init__(self, root, source, git, branch):
        """Create a desk for a branch. If root is empty copy allowed files from source."""
        self.root = Path(root).resolve()
        self.source = Path(source).resolve()
        self.git = git
        self.branch = branch
        if not self.git:
            raise ValueError("git must be provided")
        # Validate branch name
        app_workspace.test_request(branch)
        self._copy_source_if_needed()
        self._draft_file = self.root / ".draft.json"
        self._draft_info = self._load_draft()

    def _copy_source_if_needed(self):
        """Copy allowed files from source to root if root is empty."""
        if not self.root.exists():
            self.root.mkdir(parents=True)
        # Check if root has any allowed files
        if not app_workspace.files(self.root):
            for allowed in ("office_os", "tests", "docs"):
                base = self.source / allowed
                if base.exists():
                    for p in base.rglob("*"):
                        if p.is_file():
                            rel = p.relative_to(self.source)
                            rel_str = rel.as_posix()
                            if app_workspace.why_not(self.source, rel_str) == "":
                                target = self.root / rel_str
                                target.parent.mkdir(parents=True, exist_ok=True)
                                target.write_text(p.read_text(encoding="utf-8"))

    def _read_allowed_files(self, root: Path) -> dict[str, str]:
        """Return dict of allowed file paths to their content under root."""
        result = {}
        for rel in app_workspace.files(root):
            try:
                content = app_workspace.read(root, rel)
                result[rel] = content
            except PermissionError:
                pass
        return result

    def _compute_changes(self) -> tuple[list[dict], dict[str, str]]:
        """Return (changes_list, changed_files_dict) comparing source and root."""
        before = self._read_allowed_files(self.source)
        after = self._read_allowed_files(self.root)
        changes_list = app_changes.changes(before, after)
        # Build dict of files that are added or changed (from after)
        changed_files = {}
        for change in changes_list:
            if change["what"] in ("added", "changed"):
                path = change["path"]
                if path in after:
                    changed_files[path] = after[path]
        return changes_list, changed_files

    def files(self) -> list[str]:
        """List the copy of allowed files."""
        return app_workspace.files(self.root)

    def save(self, path: str, text: str, by: str) -> None:
        """Save text if by is exactly 'owner'. Use app_workspace.save."""
        if by != "owner":
            raise PermissionError("only owner may save")
        app_workspace.save(self.root, path, text)

    def view(self, open_path: str | None = None) -> dict:
        """Return a view dict with branch, files, open, changes, tests, pr."""
        changes_list, _ = self._compute_changes()
        open_file = None
        if open_path is not None:
            try:
                text = app_workspace.read(self.root, open_path)
                open_file = {"path": open_path, "text": text}
            except PermissionError:
                open_file = None
        tests = {"state": "none", "passed": 0, "failed": 0, "why": ""}
        if self._draft_info is not None:
            tests = self.git.checks(self.branch)
        return {
            "branch": self.branch,
            "files": self.files(),
            "open": open_file,
            "changes": changes_list,
            "tests": tests,
            "pr": self._draft_info,
        }

    def send(self, message: str, by: str) -> dict:
        """Send changes if any. Call git.push and git.draft once."""
        if by != "owner":
            raise PermissionError("only owner may send")
        changes_list, changed_files = self._compute_changes()
        if not changes_list:
            raise ValueError("nothing changed")
        self.git.push(self.branch, changed_files, message)
        if self._draft_info is None:
            draft = self.git.draft(self.branch, message)
            self._draft_info = draft
            self._save_draft(draft)
        return self._draft_info

    def _load_draft(self) -> dict | None:
        """Load draft info from JSON file if exists."""
        if self._draft_file.exists():
            try:
                return json.loads(self._draft_file.read_text(encoding="utf-8"))
            except Exception:
                return None
        return None

    def _save_draft(self, draft: dict) -> None:
        """Save draft info to JSON file."""
        self._draft_file.write_text(json.dumps(draft), encoding="utf-8")

# Note: merging into main is only ever the owner's own press on GitHub.
