"""Acceptance test for the Code screen's engine, written before it. Skipped until office_os/app_code.py exists."""
import pytest

pytest.importorskip("office_os.app_workspace")
pytest.importorskip("office_os.app_changes")
m = pytest.importorskip("office_os.app_code")


class Git:
    """Stands in for GitHub: remembers what it was asked to do."""

    def __init__(self):
        self.did, self.state = [], {"state": "none", "passed": 0, "failed": 0, "why": ""}

    def push(self, branch, files, message):
        self.did.append(("push", branch, dict(files)))

    def draft(self, branch, title):
        self.did.append(("draft", branch, title))
        return {"number": 9, "url": "https://github.com/a/b/pull/9"}

    def checks(self, branch):
        return dict(self.state)


@pytest.fixture
def desk(tmp_path):
    src = tmp_path / "src"
    (src / "office_os").mkdir(parents=True)
    (src / "office_os" / "a.py").write_text("x = 1\n")
    (src / ".env").write_text("K=1")
    git = Git()
    return m.Desk(tmp_path / "desk", src, git, branch="app/edit-1"), git


def test_edits_stay_in_a_copy_until_they_are_sent(desk, tmp_path):
    d, git = desk
    assert d.files() == ["office_os/a.py"] and d.view()["changes"] == [] and d.view()["pr"] is None
    d.save("office_os/a.py", "x = 2\n", by="owner")
    d.save("tests/test_a.py", "ok = 1\n", by="owner")
    assert (tmp_path / "src" / "office_os" / "a.py").read_text() == "x = 1\n" and git.did == []
    v = d.view(open_path="office_os/a.py")
    assert v["branch"] == "app/edit-1" and v["open"] == {"path": "office_os/a.py", "text": "x = 2\n"}
    assert [(c["path"], c["what"]) for c in v["changes"]] == [("office_os/a.py", "changed"), ("tests/test_a.py", "added")]
    assert set(v) == {"branch", "files", "open", "changes", "tests", "pr"}


def test_sending_opens_one_draft_and_github_runs_the_tests(desk):
    d, git = desk
    with pytest.raises(ValueError):
        d.send("Nothing yet", by="owner")                       # nothing changed, nothing sent
    d.save("office_os/a.py", "x = 2\n", by="owner")
    d.send("Make x two", by="owner")
    d.save("office_os/a.py", "x = 3\n", by="owner")
    d.send("Make x three", by="owner")
    assert [x[0] for x in git.did] == ["push", "draft", "push"]   # the second send goes into the same draft
    assert git.did[2][2] == {"office_os/a.py": "x = 3\n"} and d.view()["pr"]["number"] == 9
    git.state = {"state": "failed", "passed": 4, "failed": 1, "why": "test_a"}
    assert d.view()["tests"] == git.state


def test_only_the_owner_and_never_main(desk, tmp_path):
    d, git = desk
    for act in (lambda: d.save("office_os/a.py", "x", by="Nemotron #1"), lambda: d.send("x", by=""), lambda: d.save(".env", "x", by="owner")):
        with pytest.raises(PermissionError):
            act()
    for bad in ("main", "claude/crew-builds", "app/../main"):
        with pytest.raises(ValueError):
            m.Desk(tmp_path / "other", tmp_path / "src", git, branch=bad)
    assert git.did == [] and not hasattr(d, "merge")
