from office_os.agency import builder


class GitHub:
    """A fake GitHub API: branches, commits and pull requests in memory."""

    def __init__(self, prs=None, branches=None):
        self.refs = {"claude/crew-builds": "base0"}
        self.refs.update(branches or {})
        self.prs = list(prs or [])
        self.n = 0
        self.calls = []

    def __call__(self, method, path, body=None):
        self.calls.append((method, path))
        if method == "GET" and path.startswith("/git/ref/heads/"):
            name = path[len("/git/ref/heads/"):]
            if name not in self.refs:
                raise OSError("404")
            return {"object": {"sha": self.refs[name]}}
        if method == "GET" and path.startswith("/git/commits/"):
            return {"tree": {"sha": "t-" + path.split("/")[-1]}}
        if method == "POST" and path in ("/git/blobs", "/git/trees"):
            self.n += 1
            return {"sha": f"x{self.n}"}
        if method == "POST" and path == "/git/commits":
            self.n += 1
            return {"sha": f"c{self.n}"}
        if method == "POST" and path == "/git/refs":
            self.refs[body["ref"][len("refs/heads/"):]] = body["sha"]
            return {}
        if method == "PATCH":
            self.refs[path[len("/git/refs/heads/"):]] = body["sha"]
            return {}
        if method == "POST" and path == "/pulls":
            pr = {"number": 500 + len(self.prs), "head": {"ref": body["head"]}, "html_url": "u", "title": body["title"]}
            self.prs.append(pr)
            return pr
        if method == "GET" and path.startswith("/pulls"):
            if "head=" in path:
                want = path.split("head=")[1].split("&")[0].split(":")[1]
                return [p for p in self.prs if p["head"]["ref"] == want]
            return self.prs
        raise AssertionError(path)


def test_the_first_build_opens_the_team_s_pr_and_the_next_one_joins_it():
    gh = GitHub()
    one = builder.add_to_group("o/r", "claude/crew-builds", "Product", "2026-12-30", {"a.py": "x"}, "A", "t", 0, call=gh)
    two = builder.add_to_group("o/r", "claude/crew-builds", "Product", "2026-12-30", {"b.py": "y"}, "B", "t", 1, call=gh)
    assert one["opened"] and one["branch"] == "crew/group-product-2026-12-30" and two["number"] == one["number"]
    assert "opened" not in two and len(gh.prs) == 1 and gh.refs[one["branch"]] == two["commit"]


def test_a_merged_group_starts_a_numbered_next_one():
    gh = GitHub(branches={"crew/group-growth-2026-12-30": "old"})
    got = builder.add_to_group("o/r", "claude/crew-builds", "Growth", "2026-12-30", {"a.py": "x"}, "A", "t", 1, call=gh)
    assert got["branch"] == "crew/group-growth-2026-12-30-2" and got["opened"]


def test_once_the_day_s_prs_are_used_builds_join_an_open_group_or_wait():
    gh = GitHub(prs=[{"number": 7, "head": {"ref": "crew/group-engineering-2026-12-30"}, "html_url": "u"}],
                branches={"crew/group-engineering-2026-12-30": "e1"})
    got = builder.add_to_group("o/r", "claude/crew-builds", "Training", "2026-12-30", {"a.py": "x"}, "A", "t",
                               builder.GROUPS_PER_DAY, call=gh)
    assert got["number"] == 7 and not any(m == "POST" and p == "/pulls" for m, p in gh.calls)
    assert builder.add_to_group("o/r", "claude/crew-builds", "Training", "2026-12-30", {"a.py": "x"}, "A", "t",
                                builder.GROUPS_PER_DAY, call=GitHub()) == {"held": True}


def test_held_builds_go_back_on_a_new_day(office):
    from office_os.agency import company, orchestra
    store = orchestra._jobs(office)
    j = store.add({"kind": "build", "status": "done", "held": True, "finished_at": 1000.0, "title": "x",
                   "inputs": {"write": []}})
    assert builder.requeue_held(office, now=1000.0) == []
    back = builder.requeue_held(office, now=1000.0 + 2 * 86400)
    assert back[0]["status"] == "queued" and back[0]["held"] is False


def test_hidden_tests_are_written_from_the_words_alone_and_run_beside_the_builders(tmp_path):
    from office_os.agency.brain import ScriptedBrain
    path = "tests/test_hidden_m.py"
    brain = ScriptedBrain([f"=== FILE: {path} ===\nfrom office_os.agency.m import f\n\n\ndef test_f():\n    assert f() == 1\n=== END FILE ==="])
    seen = []

    def run(cmd, **kw):
        raise AssertionError("not used")
    import office_os.agency.builder as b
    real = b.run_tests
    b.run_tests = lambda root, run=None, **kw: (seen.append((root / path).read_text()) or (True, "2 passed"))
    try:
        out = b.hidden_check(brain, tmp_path, "f returns 1", ["office_os/agency/m.py", "tests/test_agency_m.py"],
                             {"office_os/agency/m.py": "def f():\n    return 1\n"})
    finally:
        b.run_tests = real
    assert out["ok"] is True and "assert f() == 1" in seen[0] and not (tmp_path / path).exists()
    prompt = brain.calls[0]["messages"][0]["content"]
    assert "return 1" not in prompt and "f" in prompt


def test_hidden_tests_that_cannot_run_are_not_counted_as_a_failure(tmp_path):
    from office_os.agency.brain import ScriptedBrain
    import office_os.agency.builder as b
    path = "tests/test_hidden_m.py"
    brain = ScriptedBrain([f"=== FILE: {path} ===\nfrom office_os.agency.m import g\n=== END FILE ==="])
    got = {}
    real = b.run_tests

    def fake(root, run=None, **kw):
        got.update(kw)
        return False, "ImportError: cannot import name 'g'\n1 error in 0.1s"
    b.run_tests = fake
    try:
        out = b.hidden_check(brain, tmp_path, "f returns 1", ["office_os/agency/m.py"], {"office_os/agency/m.py": "def f():\n    return 1\n"})
    finally:
        b.run_tests = real
    assert out["ok"] is None and "didn't run" in out["note"] and got["paths"] == (path,) and got["stop_first"] is False


def test_a_group_tag_sends_new_builds_to_fresh_branches():
    gh = GitHub(prs=[{"number": 7, "head": {"ref": "crew/group-product-2026-12-31"}, "html_url": "u"}],
                branches={"crew/group-product-2026-12-31": "p1"})
    got = builder.add_to_group("o/r", "claude/crew-builds", "Product", "2026-12-31", {"a.py": "x"}, "A", "t", 0,
                               call=gh, tag="b")
    assert got["branch"] == "crew/group-product-2026-12-31-b" and got["opened"] and gh.refs["crew/group-product-2026-12-31"] == "p1"
