"""Back up and restore Office OS's own state: tokens, roles and the audit log.

The brain's database and reports belong to the office brain and are backed up
there (Office OS only reads them). This covers <state>/:

  tokens.json   hashes of sign-in tokens, never the tokens themselves
  roles.json    who has which role
  audit*.jsonl  the audit log and its rotated files

`office_os backup --out DIR` writes office-os-state-<UTC time>.tar.gz (mode
0600) with a manifest of SHA-256 sums. `office_os restore FILE` checks the
sums, refuses anything that would land outside the state folder, and keeps the
current files as *.before-restore.
"""
from __future__ import annotations

import hashlib
import io
import json
import os
import tarfile
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Dict, List

from .config import Settings

MANIFEST = "MANIFEST.json"


class BackupError(ValueError):
    pass


def _state_files(settings: Settings) -> List[Path]:
    folder = settings.state
    if not folder.exists():
        return []
    names = ["tokens.json", "roles.json"]
    out = [folder / n for n in names if (folder / n).is_file()]
    out += sorted(p for p in folder.glob("audit*.jsonl*") if p.is_file())
    return out


def _sha(path: Path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as fh:
        for chunk in iter(lambda: fh.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def backup(settings: Settings, out_dir: Path, now: float = None) -> Dict[str, Any]:
    now = time.time() if now is None else now
    out_dir = Path(out_dir).expanduser()
    out_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.fromtimestamp(now, timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    dest = out_dir / f"office-os-state-{stamp}.tar.gz"
    files = _state_files(settings)
    manifest = {"made_at": now, "version": 1,
                "files": {p.name: _sha(p) for p in files}}
    fd = os.open(dest, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(fd, "wb") as raw, tarfile.open(fileobj=raw, mode="w:gz") as tar:
        for p in files:
            tar.add(str(p), arcname=p.name, recursive=False)
        data = json.dumps(manifest, indent=2, sort_keys=True).encode()
        info = tarfile.TarInfo(MANIFEST)
        info.size = len(data)
        info.mtime = int(now)
        info.mode = 0o600
        tar.addfile(info, io.BytesIO(data))
    return {"path": str(dest), "files": sorted(manifest["files"])}


def restore(settings: Settings, archive: Path) -> Dict[str, Any]:
    archive = Path(archive).expanduser()
    folder = settings.state
    with tarfile.open(archive, mode="r:gz") as tar:
        members = tar.getmembers()
        names = [m.name for m in members]
        if MANIFEST not in names:
            raise BackupError("not an Office OS backup: no manifest")
        for m in members:
            if not m.isfile() or "/" in m.name or "\\" in m.name or m.name.startswith("."):
                raise BackupError(f"refusing an unexpected entry: {m.name!r}")
        manifest = json.loads(tar.extractfile(MANIFEST).read())
        wanted = manifest.get("files", {})
        contents: Dict[str, bytes] = {}
        for name, digest in wanted.items():
            if name not in names:
                raise BackupError(f"{name} is in the manifest but not the archive")
            data = tar.extractfile(name).read()
            if hashlib.sha256(data).hexdigest() != digest:
                raise BackupError(f"{name} doesn't match its checksum; the backup is damaged")
            contents[name] = data
    folder.mkdir(parents=True, exist_ok=True)
    try:
        os.chmod(folder, 0o700)
    except OSError:
        pass
    for name, data in contents.items():
        target = folder / name
        if target.exists():
            os.replace(target, target.with_name(name + ".before-restore"))
        fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
    return {"restored": sorted(contents), "into": str(folder)}
