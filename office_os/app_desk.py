"""What stands behind the app's Code page: one working copy, one worker to ask, and GitHub.

It joins app_code.Desk (the copy and its rules) to three things Office already has: the public
source on GitHub, the free model, and the build token that opens draft pull requests.

- The copy holds only the public files of the base branch. Office's keys, its state, its approval
  list and this Space's own code are never in it, and nothing in it is ever run here.
- The worker sees one open file and the owner's words, and its answer changes that one file.
- "Run tests" puts the changes on an app/ branch with a draft pull request. GitHub runs the tests
  on its own machine, with none of Office's keys, so a test can't reach the live Office.
- There is no merge here. The owner does that himself, on GitHub.
- Office's safety files (its rule file, Freeze, the approval list, who may sign in, and this page's
  own guards) can be read here but not changed, by the owner's hand or by the worker.

What was changed is kept in app-code.json, so a restart of the Space loses nothing.
"""
from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import tempfile
import threading
import time
import urllib.error
from pathlib import Path
from typing import Any, Callable, Dict, List, Optional, Tuple

from . import app_code, app_workspace
from .agency import automerge, builder
from .agency.brain import Brain, BrainError

FILE = "app-code.json"
MOST_CHAT = 40
MOST_TEXT = 60_000     # a longer file is for the owner's own hands: the model would lose its place in it
WORKER = "Office's worker"
SAFETY = set(automerge.PROTECTED) | {f"office_os/{n}.py" for n in (
    "app_approvals", "app_code", "app_desk", "app_guard", "app_workspace", "auth", "space_dost")}
LOCKED = "That's one of Office's safety files, so it can be read here but not changed."
NO_TESTS = {"state": "none", "passed": 0, "failed": 0, "why": ""}
RULES = """You change one file of Office, a Python and JavaScript project, for its owner.
First write one short, plain sentence that says what you changed. Then write one or more blocks, each exactly like this:
<<<<<<< FIND
lines copied exactly from the file
=======
the lines that take their place
>>>>>>> REPLACE
Each FIND part must be in the file once, so copy enough lines around it. Change only what was asked.
Standard library only, Python 3.9. Never write a key, a password or a person's details."""
BLOCK = re.compile(r"^<{5,} FIND\n(.*?)\n?^={5,}\n(.*?)\n?^>{5,} REPLACE", re.M | re.S)


class CodeError(ValueError):
    """A plain sentence for the owner."""


def locked(path: str) -> bool:
    """Whether this page may only show the file."""
    return path in SAFETY or path.startswith(automerge.PROTECTED_DIRS)


class GitHub:
    """What the desk asks of GitHub: put a branch up, open its draft, and say how its checks went."""

    def __init__(self, repo: str, base: str, token: str = "", call: Optional[Callable[..., Any]] = None):
        self.repo, self.base, self.token, self.at = repo, base, token, ""
        self._call = call or (lambda m, path, b=None: builder.http(m, f"{builder.API}/repos/{repo}{path}", token, b))
        self._seen: Tuple[float, str, Dict[str, Any]] = (0.0, "", dict(NO_TESTS))

    def ask(self, method: str, path: str, body: Optional[Dict[str, Any]] = None) -> Any:
        """One call, with a plain sentence when GitHub can't be reached or says no."""
        try:
            return self._call(method, path, body)
        except urllib.error.HTTPError as exc:
            raise CodeError("GitHub wouldn't take that just now. Your changes are still here.") from exc
        except OSError as exc:
            raise CodeError("GitHub can't be reached just now. Your changes are still here.") from exc

    def download(self, url: str) -> bytes:
        """The public source. Signed in when it can be: unsigned calls from a Space share 60 an hour."""
        if self.token:
            try:
                return builder.http("GET", url, self.token, raw=True)
            except urllib.error.HTTPError as exc:
                if exc.code not in (401, 403, 404):
                    raise
        return builder.http("GET", url, raw=True)

    def newest(self) -> str:
        return str(self.ask("GET", f"/git/ref/heads/{self.base}")["object"]["sha"])

    def _head(self, branch: str) -> str:
        try:
            return str(self._call("GET", f"/git/ref/heads/{branch}")["object"]["sha"])
        except Exception:  # no such branch yet
            return ""

    def push(self, branch: str, files: Dict[str, str], message: str) -> None:
        """One commit: the source this desk started from, with exactly `files` changed."""
        if not app_workspace.BRANCH_RE.match(branch):
            raise CodeError("The Code page only writes to its own app/ branches.")
        if not self.token:
            raise CodeError("Office has no GitHub key here, so it can't send this yet. Your changes are still here.")
        head = self._head(branch)
        tree = self.ask("GET", f"/git/commits/{self.at}")["tree"]["sha"]
        items = [{"path": p, "mode": "100644", "type": "blob",
                  "sha": self.ask("POST", "/git/blobs", {"content": text, "encoding": "utf-8"})["sha"]}
                 for p, text in sorted(files.items())]
        new = self.ask("POST", "/git/trees", {"base_tree": tree, "tree": items})["sha"]
        sha = self.ask("POST", "/git/commits", {"message": message, "tree": new, "parents": [head or self.at]})["sha"]
        if head:
            self.ask("PATCH", f"/git/refs/heads/{branch}", {"sha": sha, "force": False})
        else:
            self.ask("POST", "/git/refs", {"ref": f"refs/heads/{branch}", "sha": sha})
        self._seen = (time.time(), branch, dict(NO_TESTS, state="running"))

    def draft(self, branch: str, title: str) -> Dict[str, Any]:
        pr = self.ask("POST", "/pulls", {
            "title": title, "head": branch, "base": self.base, "draft": True,
            "body": "Written by Office's owner on the Code page of the Office app. GitHub runs the tests here. "
                    "Nothing merges by itself: that is the owner's own press.\n"})
        return {"number": pr["number"], "url": pr["html_url"]}

    def checks(self, branch: str, now: Optional[float] = None) -> Dict[str, Any]:
        """How GitHub's checks of the branch went, asked at most every 20 seconds."""
        now = time.time() if now is None else now
        at, of, got = self._seen
        if of == branch and now - at < 20:
            return dict(got)
        try:
            runs = (self._call("GET", f"/commits/{branch}/check-runs?per_page=100") or {}).get("check_runs") or []
        except Exception:  # GitHub didn't answer: what was last known still stands
            return dict(got) if of == branch else dict(NO_TESTS, why="GitHub can't be reached just now")
        bad = [r for r in runs if r.get("status") == "completed" and r.get("conclusion") not in ("success", "skipped", "neutral")]
        good = [r for r in runs if r.get("conclusion") == "success"]
        # GitHub starts the checks a few seconds after the push; none yet means they're on their way
        open_ = not runs or any(r.get("status") != "completed" for r in runs)
        out = {"state": "running" if open_ and not bad else "failed" if bad else "passed",
               "passed": len(good), "failed": len(bad), "why": ", ".join(sorted({str(r.get("name")) for r in bad}))}
        self._seen = (now, branch, out)
        return dict(out)


def change(text: str, answer: str) -> Tuple[str, str]:
    """The file with the worker's blocks put in, and its one sentence. CodeError when a block doesn't fit."""
    blocks = BLOCK.findall(answer.replace("\r\n", "\n"))
    if not blocks:
        raise CodeError("The worker's answer held no change.")
    for old, new in blocks:
        if text.count(old) != 1 or not old.strip():
            raise CodeError("The worker's change didn't fit the file.")
        text = text.replace(old, new, 1)
    said = " ".join(answer.split("<<<<<", 1)[0].split())
    return text, (said[:400] or "Changed.")


class Room:
    """The Code page of one office. Every public method is for the owner only; space_app checks that."""

    def __init__(self, settings: Any, env: Optional[Dict[str, str]] = None, call: Any = None, get: Any = None,
                 brain: Any = None, where: Optional[Path] = None):
        e = dict(os.environ if env is None else env)
        self.settings, self.brain, self._get = settings, brain, get
        self.git = GitHub(e.get("OFFICE_BUILD_REPO") or builder.REPO, e.get("OFFICE_BUILD_BASE") or builder.BASE,
                          "".join(str(e.get("OFFICE_BUILD_TOKEN") or "").split()), call)
        self.where = Path(where or tempfile.mkdtemp(prefix="office-code-"))
        self.lock = threading.RLock()
        self.desk: Optional[app_code.Desk] = None
        self.chat: List[Dict[str, str]] = []
        self.asked = 0          # goes up with every ask and every Stop, so a stopped answer is dropped
        self.running = False
        self.sent = ""          # a mark of the changes that are on GitHub, so the same ones aren't sent twice

    # --- opening it, and keeping it over a restart ---
    def _kept(self) -> Dict[str, Any]:
        try:
            got = json.loads((Path(self.settings.state) / FILE).read_text(encoding="utf-8"))
            return got if isinstance(got, dict) and re.fullmatch(r"[0-9a-f]{40}", str(got.get("sha"))) else {}
        except (OSError, ValueError):
            return {}

    def _keep(self) -> None:
        assert self.desk is not None
        out = {"kind": "app-code", "branch": self.desk.branch, "sha": self.git.at, "files": self._files(),
               "pr": self.desk._draft_info, "sent": self.sent, "chat": self.chat[-MOST_CHAT:]}
        target = Path(self.settings.state) / FILE
        target.write_text(json.dumps(out), encoding="utf-8")
        os.chmod(target, 0o600)

    def _files(self) -> Dict[str, str]:
        """Every file that differs from the source, as it is now."""
        assert self.desk is not None
        return self.desk._compute_changes()[1]

    @staticmethod
    def _mark(files: Dict[str, str]) -> str:
        return hashlib.sha256(json.dumps(files, sort_keys=True).encode()).hexdigest()[:16] if files else ""

    def _start(self, kept: Dict[str, Any]) -> app_code.Desk:
        """A copy of the public files at one commit, with what was kept put back in."""
        self.git.at = str(kept.get("sha") or "") or self.git.newest()
        branch = str(kept.get("branch") or "") or "app/edit-" + time.strftime("%Y%m%d-%H%M-", time.gmtime()) + secrets.token_hex(3)
        source = self.where / ("source-" + self.git.at[:12])
        if not (source / "office_os").is_dir():
            try:
                builder.fetch_source(self.git.repo, self.git.at, source, get=self._get or self.git.download)
            except OSError as exc:
                raise CodeError("GitHub can't be reached just now. Try again in a minute.") from exc
        desk = app_code.Desk(self.where / branch.replace("/", "-"), source, self.git, branch)
        if kept.get("pr") and desk._draft_info is None:
            desk._save_draft(kept["pr"])
            desk._draft_info = kept["pr"]
        for path, text in (kept.get("files") or {}).items():
            desk.save(path, text, by="owner")
        self.chat, self.sent = list(kept.get("chat") or []), str(kept.get("sent") or "")
        return desk

    def _open(self) -> app_code.Desk:
        if self.desk is None:
            self.desk = self._start(self._kept())
        return self.desk

    # --- what the page shows ---
    def view(self, path: str = "") -> Dict[str, Any]:
        with self.lock:
            desk = self._open()
            got = desk.view(open_path=path if path in desk.files() else None)
            if self._mark(self._files()) != self.sent:   # the checks on GitHub are of an older version
                got["tests"] = dict(NO_TESTS)
            got["changes"] = [dict(c, lines=c["lines"][:1500]) for c in got["changes"]]
            return dict(got, locked=bool(got["open"]) and locked(path), worker=WORKER, running=self.running, chat=list(self.chat))

    # --- what a press does ---
    def save(self, path: str, text: str) -> None:
        with self.lock:
            if self.running:
                raise CodeError("A worker is on this file. Wait for it, or press Stop first.")
            self._write(path, text)

    def _write(self, path: str, text: str) -> None:
        if locked(path):
            raise CodeError(LOCKED)
        try:
            self._open().save(path, text, by="owner")
        except PermissionError as exc:
            raise CodeError("The Code page can't open that file.") from exc
        except ValueError as exc:
            raise CodeError("That looks like it holds a key or a password, so it wasn't saved.") from exc
        self._keep()

    def back(self, path: str) -> None:
        """Put one file back as it was. A file that's new here is taken out again."""
        with self.lock:
            desk = self._open()
            if self.running:
                raise CodeError("A worker is on a file. Wait for it, or press Stop first.")
            if path not in self._files():
                raise CodeError("That file hasn't changed.")
            if (desk.source / path).is_file():
                desk.save(path, app_workspace.read(desk.source, path), by="owner")
            else:
                (desk.root / path).unlink()
            self._keep()

    def send(self) -> None:
        """Put the changes on GitHub as a draft, where the tests run."""
        with self.lock:
            desk, files = self._open(), self._files()
            paths = sorted(files)
            if self.running:
                raise CodeError("A worker is still writing. Wait for it, or press Stop first.")
            if not paths:
                raise CodeError("Nothing has changed yet.")
            if self._mark(files) == self.sent:
                raise CodeError("These changes are on GitHub already.")
            more = f" and {len(paths) - 1} more" if len(paths) > 1 else ""
            desk.send(f"Change {Path(paths[0]).name}{more} on the Code page", by="owner")
            self.sent = self._mark(files)
            self._keep()

    def fresh(self) -> None:
        """A new copy of the newest code. Only when nothing here would be lost."""
        with self.lock:
            self._open()
            files = self._files()
            if self.running or (files and self._mark(files) != self.sent):
                raise CodeError("You have changes that aren't on GitHub yet. Run the tests or put them back first.")
            self.chat, self.desk = [], None
            self.desk = self._start({})
            self._keep()

    def stop(self) -> None:
        with self.lock:
            if self.running:
                self.asked += 1
                self.running = False
                self._say("worker", "Stopped. The file is as it was.")

    def _say(self, who: str, text: str) -> None:
        self.chat = (self.chat + [{"who": who, "text": text}])[-MOST_CHAT:]
        self._keep()

    def ask(self, path: str, words: str, wait: bool = False) -> None:
        """Ask the worker to change the open file. It answers on the page, a minute or so later."""
        words = " ".join(words.split())[:2000]
        with self.lock:
            desk = self._open()
            if self.running:
                raise CodeError("The worker is still on your last one.")
            if not words:
                raise CodeError("Say what should change.")
            if not path:
                raise CodeError("Open a file first, so the worker knows what to change.")
            if locked(path):
                raise CodeError(LOCKED)
            try:
                text = app_workspace.read(desk.root, path)
            except (PermissionError, OSError) as exc:
                raise CodeError("The Code page can't open that file.") from exc
            if len(text) > MOST_TEXT:
                raise CodeError("That file is too long for the worker. Change it yourself under Files.")
            before = self.chat[-6:]
            self.asked += 1
            self.running, number = True, self.asked
            self._say("you", words)
        job = threading.Thread(target=self._work, args=(number, path, text, words, before), daemon=True)
        job.start()
        if wait:
            job.join()

    def _work(self, number: int, path: str, text: str, words: str, before: List[Dict[str, str]]) -> None:
        said, new = "", None
        try:
            earlier = "\n".join(f"{'Owner' if c['who'] == 'you' else 'You'}: {c['text'][:300]}" for c in before)
            messages = [{"role": "system", "content": RULES},
                        {"role": "user", "content": (f"Earlier:\n{earlier}\n\n" if earlier else "")
                         + f"The file {path}:\n{text}\n\nThe owner asks: {words}"}]
            brain = self.brain or Brain(self.settings)
            answer = ""
            for again in (False, True):
                answer = builder._ask(brain, messages, lambda *a: None, WORKER, limit=120)
                try:
                    new, said = change(text, answer)
                    break
                except CodeError as exc:
                    if again:
                        raise
                    messages = messages + [{"role": "assistant", "content": answer[:20_000]},
                                           {"role": "user", "content": f"{exc} Copy the FIND lines exactly as they are in the file, and answer again."}]
        except CodeError as exc:
            said = f"{exc} Nothing was changed. Say it another way, or change the file yourself."
        except BrainError:
            said = "The free model is busy or out of calls for today. Nothing was changed. Try again later."
        except Exception:  # whatever went wrong, the page must not stay on "working"
            said = "That didn't work. Nothing was changed. Try again."
        with self.lock:
            if number != self.asked:   # he pressed Stop, or asked again
                return
            self.running = False
            if new is not None:
                try:
                    self._write(path, new)
                except CodeError as exc:
                    said = f"{exc} Nothing was changed."
            self._say("worker", said)


_ROOMS: Dict[str, Room] = {}
_LOCK = threading.Lock()


def room(settings: Any) -> Room:
    """This office's one Code page."""
    key = str(Path(settings.state).resolve())
    with _LOCK:
        if key not in _ROOMS:
            _ROOMS[key] = Room(settings)
        return _ROOMS[key]


def press(at: Room, body: Dict[str, Any]) -> None:
    """One button of the Code page. An unknown one is refused."""
    act, ref, value = str(body.get("act") or ""), str(body.get("ref") or ""), body.get("value")
    if act == "save":
        at.save(ref, str(value if value is not None else ""))
    elif act == "send":
        at.ask(ref, str(value or ""))
    elif act == "stop":
        at.stop()
    elif act in ("test", "review"):
        at.send()
    elif act == "back":
        at.back(ref)
    elif act == "fresh":
        at.fresh()
    else:
        raise CodeError("The Code page doesn't know that button.")
