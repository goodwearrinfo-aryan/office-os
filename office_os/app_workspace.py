"""Workspace access for Office Code screen."""
from pathlib import Path
import re


ALLOWED_DIRS = ("office_os", "tests", "docs")
ALLOWED_EXTS = (".py", ".js", ".css", ".md", ".json", ".html", ".toml", ".txt")
# a key's own shape, not just its first letters: "task-list" and "hf_space" are ordinary words
KEYS = re.compile(r"(?<![A-Za-z0-9])(?:nvapi-|ghp_|github_pat_|hf_|sk-)[A-Za-z0-9_-]{16,}"
                  r"|AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]{0,20}PRIVATE KEY")
MAX_FILES = 5000
MAX_READ_CHARS = 400_000
BRANCH_PREFIX = "app/"
BRANCH_RE = re.compile(r"^app/[a-z0-9-]{1,57}$")  # prefix + up to 57 = 60 total


def why_not(root: Path, path: str) -> str:
    """Return '' if path may be opened, else a plain sentence why not."""
    if not isinstance(path, str):
        return "path must be a string"
    if path.startswith("/") or path.startswith("\\"):
        return "absolute paths are not allowed"
    if "\\" in path:
        return "backslashes are not allowed"
    if ".." in path.split("/"):
        return "parent directory references are not allowed"
    parts = path.split("/")
    if any(p.startswith(".") for p in parts):
        return "hidden files and folders are not allowed"
    if not parts[0] in ALLOWED_DIRS:
        return "only files under office_os/, tests/ and docs/ are allowed"
    if not path.endswith(ALLOWED_EXTS):
        return "only files ending in .py .js .css .md .json .html .toml or .txt are allowed"
    root = Path(root).resolve()
    target = (root / path).resolve()
    try:
        target.relative_to(root)
    except ValueError:
        return "resolved path is outside the workspace root"
    return ""


def files(root: Path) -> list[str]:
    """List allowed files under root, sorted, as posix paths, at most 5000."""
    root = Path(root).resolve()
    result = []
    for allowed in ALLOWED_DIRS:
        base = root / allowed
        if not base.exists():
            continue
        for p in base.rglob("*"):
            if not p.is_file():
                continue
            rel = p.relative_to(root)
            rel_str = rel.as_posix()
            if why_not(root, rel_str) == "":
                result.append(rel_str)
    result.sort()
    return result[:MAX_FILES]


def read(root: Path, path: str) -> str:
    """Return file text, at most 400000 chars. Raise PermissionError with why_not's sentence."""
    reason = why_not(root, path)
    if reason:
        raise PermissionError(reason)
    target = (Path(root).resolve() / path).resolve()
    text = target.read_text(encoding="utf-8")
    return text[:MAX_READ_CHARS]


def save(root: Path, path: str, text: str) -> None:
    """Write text, making folders when needed. Raise PermissionError with why_not's sentence.
    Raise ValueError if text contains a key pattern without repeating it."""
    reason = why_not(root, path)
    if reason:
        raise PermissionError(reason)
    if not isinstance(text, str):
        text = str(text)
    if KEYS.search(text):
        raise ValueError("text contains a secret")
    target = (Path(root).resolve() / path).resolve()
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(text, encoding="utf-8")


def test_request(branch: str) -> dict:
    """Return request dict for valid app/ branch, else raise ValueError."""
    if not isinstance(branch, str):
        raise ValueError("branch must be a string")
    if not BRANCH_RE.match(branch):
        raise ValueError("invalid branch name")
    return {"branch": branch, "where": "github", "secrets": False, "can_write": False}
