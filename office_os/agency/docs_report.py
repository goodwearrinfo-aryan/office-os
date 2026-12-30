"""Office docs report: scan a folder and suggest cleanup.

Never moves, renames or deletes anything. The owner decides.
"""
import argparse
import hashlib
import os
import sys
import time

LEFTOVER_DIRS = {"node_modules", ".venv", "__pycache__", "dist", "build", ".next"}
LEFTOVER_FILE_SUFFIX = ".dmg"
TOP_FOLDERS = 20
DEFAULT_DAYS = 30


def _gb(n):
    return n / 1_000_000_000


def _sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return h.hexdigest()


def _hidden_system(name):
    return name.startswith(".") and name not in LEFTOVER_DIRS


def _folder_sizes(files, root):
    sizes = {}
    for f in files:
        d = os.path.dirname(f["path"])
        while d and d != root and d != os.path.dirname(d):
            sizes[d] = sizes.get(d, 0) + f["size"]
            d = os.path.dirname(d)
    return sizes


def scan(root, walk, now=None, days=DEFAULT_DAYS, top=TOP_FOLDERS):
    """Walk root and collect biggest folders, duplicate files, old leftovers."""
    now = time.time() if now is None else now
    cutoff = now - days * 86400
    files = []
    dirs = []
    for dirpath, dirnames, filenames in walk(root):
        if os.path.islink(dirpath):
            continue
        name = os.path.basename(dirpath.rstrip(os.sep))
        if dirpath != root and _hidden_system(name):
            continue
        dirs.append(dirpath)
        for fn in filenames:
            p = os.path.join(dirpath, fn)
            if os.path.islink(p):
                continue
            try:
                st = os.stat(p)
            except OSError:
                continue
            if not os.path.isfile(p):
                continue
            files.append({"path": p, "size": st.st_size, "mtime": st.st_mtime})
    sizes = _folder_sizes(files, root)
    biggest = sorted(
        ((d, s) for d, s in sizes.items() if d != root),
        key=lambda item: item[1],
        reverse=True,
    )[:top]
    groups = {}
    for f in files:
        try:
            sha = _sha256(f["path"])
        except OSError:
            continue
        groups.setdefault((f["size"], sha), []).append(f["path"])
    duplicates = [
        {"size": size, "sha": sha, "paths": paths}
        for (size, sha), paths in groups.items()
        if len(paths) > 1
    ]
    leftovers = []
    for d in dirs:
        if d == root:
            continue
        name = os.path.basename(d.rstrip(os.sep))
        if name in LEFTOVER_DIRS:
            try:
                mtime = os.path.getmtime(d)
            except OSError:
                continue
            if mtime < cutoff:
                leftovers.append({"path": d, "size": sizes.get(d, 0), "kind": "dir"})
    for f in files:
        name = os.path.basename(f["path"])
        if name.endswith(LEFTOVER_FILE_SUFFIX) and f["mtime"] < cutoff:
            leftovers.append({"path": f["path"], "size": f["size"], "kind": "file"})
    return {"root": root, "biggest": biggest, "duplicates": duplicates, "leftovers": leftovers}


def report(scan_result):
    """Build a short Markdown report. Office never moves or deletes anything."""
    lines = [
        "# Office docs report",
        "",
        "Office never moves, renames or deletes anything — the owner decides.",
        "",
        "## Biggest folders",
    ]
    biggest = scan_result.get("biggest", [])
    if not biggest:
        lines.append("- none")
    for path, size in biggest:
        lines.append(f"- `{path}` — {_gb(size):.2f} GB — consider moving to external storage (frees {_gb(size):.2f} GB)")
    lines.append("")
    lines.append("## Duplicate files")
    dups = scan_result.get("duplicates", [])
    if not dups:
        lines.append("- none")
    for g in dups:
        free = g["size"] * (len(g["paths"]) - 1)
        lines.append(f"- {len(g['paths'])} copies, {_gb(g['size']):.2f} GB each — keep one, remove the rest (frees {_gb(free):.2f} GB)")
        for p in g["paths"]:
            lines.append(f"  - `{p}`")
    lines.append("")
    lines.append("## Old build leftovers")
    leftovers = scan_result.get("leftovers", [])
    if not leftovers:
        lines.append("- none")
    for item in leftovers:
        lines.append(f"- `{item['path']}` ({item['kind']}) — {_gb(item['size']):.2f} GB — safe to remove (frees {_gb(item['size']):.2f} GB)")
    return "\n".join(lines) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description="Office docs report")
    parser.add_argument("root")
    args = parser.parse_args(argv)
    result = scan(args.root, os.walk)
    sys.stdout.write(report(result))


if __name__ == "__main__":
    main()
