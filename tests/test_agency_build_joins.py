"""The joins into the build loop: lessons from failed builds, and more fix tries when calls are spare."""
import time

import pytest
from office_os.agency import builder


class Brain:
    def __init__(self, ready):
        self._ready = ready

    def ready(self, tier):
        return self._ready


def test_fix_tries_default_and_setting():
    assert builder.fix_tries({}) == 2
    assert builder.fix_tries({"OFFICE_BUILD_FIX_TRIES": "4"}, Brain(True)) == 4
    assert builder.fix_tries({"OFFICE_BUILD_FIX_TRIES": "9"}, Brain(True)) == 4
    assert builder.fix_tries({"OFFICE_BUILD_FIX_TRIES": "x"}) == 2


def test_extra_fix_tries_only_while_the_hard_models_answer():
    assert builder.fix_tries({"OFFICE_BUILD_FIX_TRIES": "4"}, Brain(False)) == 2


def test_lessons_note_from_failed_builds():
    jobs = [{"kind": "build", "status": "failed", "finished_at": i, "error": "the tests still fail",
             "partial": {"tail": "E   ImportError: cannot import name 'x'"}, "tries": 2} for i in range(3)]
    note = builder.lessons_note(jobs)
    assert note.startswith("Recent Office builds failed most") and "import" in note.lower()
    assert builder.lessons_note([]) == ""


def test_both_joins_are_off_until_switched_on():
    from office_os.agency import smart
    assert not smart.on({}, "LESSONS") and smart.on({"OFFICE_BUILD_LESSONS": "on"}, "LESSONS")
    assert builder.fix_tries({}) == builder.MAX_FIX_TRIES == 2


def test_quick_paths_are_the_jobs_own_shown_and_last_failing_test_files(tmp_path):
    for p in ("tests/test_a.py", "tests/test_b.py", "tests/test_c.py"):
        (tmp_path / p).parent.mkdir(parents=True, exist_ok=True)
        (tmp_path / p).write_text("")
    got = builder.quick_paths(tmp_path, ["office_os/a.py", "tests/test_a.py", "tests/test_gone.py"],
                              ["office_os/b.py", "tests/test_b.py"], ["tests/test_c.py::test_x", "tests/test_a.py::t"])
    assert got == ["tests/test_a.py", "tests/test_b.py", "tests/test_c.py"]


class Runs:
    def __init__(self, *codes):
        self.codes, self.cmds = list(codes), []

    def __call__(self, cmd, cwd, env, **kw):
        import subprocess
        self.cmds.append(cmd)
        code = self.codes.pop(0)
        return subprocess.CompletedProcess(cmd, code, stdout="1 passed" if code == 0 else "E   assert 1 == 2\n1 failed",
                                           stderr="")


def test_quick_check_fails_fast_and_a_quick_pass_still_needs_the_whole_suite(tmp_path):
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests/test_a.py").write_text("")
    on = {"OFFICE_BUILD_QUICK": "on"}
    run = Runs(1)
    ok, tail = builder.check_tests(tmp_path, on, ["tests/test_a.py"], [], [], run=run)
    assert not ok and len(run.cmds) == 1 and run.cmds[0][-1] == "tests/test_a.py" and "-x" not in run.cmds[0]
    run = Runs(0, 1)
    ok, _ = builder.check_tests(tmp_path, on, ["tests/test_a.py"], [], [], run=run)
    assert not ok and run.cmds[1][-1] == "tests"  # the whole suite decides
    run = Runs(0)
    assert builder.check_tests(tmp_path, {}, ["tests/test_a.py"], [], [], run=run)[0] and run.cmds[0][-1] == "tests"


def test_a_load_error_keeps_its_real_line_not_pytests_count():
    tail = ("==================================== ERRORS ====================================\n"
            "_______________ ERROR collecting tests/test_agency_pay_links.py _______________\n"
            "tests/test_agency_pay_links.py:3: in <module>\n    from office_os.agency.pay_links import make\n"
            "E   ImportError: cannot import name 'make' from 'office_os.agency.pay_links'\n"
            "=========================== short test summary info ============================\n"
            "ERROR tests/test_agency_pay_links.py\n!!!!!!!!!!!!!!!!!!!! Interrupted: 1 error during collection !!!!!!!!!!!!!!!!!!!!\n"
            "12 skipped, 1 error in 3.10s\n")
    note = builder.fail_note(tail)
    assert note["tests"] == ["tests/test_agency_pay_links.py"] and note["error"].startswith("E   ImportError: cannot import name 'make'")


def test_a_module_that_doesnt_import_is_reported_with_its_traceback_before_any_test_run(tmp_path):
    (tmp_path / "office_os").mkdir()
    (tmp_path / "office_os/__init__.py").write_text("")
    (tmp_path / "office_os/broken.py").write_text("x = undefined_name\n")
    (tmp_path / "office_os/fine.py").write_text("y = 1\n")
    assert builder.import_check(tmp_path, ["office_os/fine.py", "tests/test_fine.py"]) == (True, "")
    ok, why = builder.import_check(tmp_path, ["office_os/fine.py", "office_os/broken.py"])
    assert not ok and "office_os/broken.py doesn't import" in why and "NameError" in why
    run = Runs()  # no test run is started at all
    assert builder.check_tests(tmp_path, {}, ["office_os/broken.py"], [], [], run=run)[0] is False and run.cmds == []
    assert builder._failing(["office_os/broken.py", "tests/test_broken.py"], why) == ["office_os/broken.py"]


def test_downloads_are_signed_in_with_the_token_when_there_is_one(tmp_path, monkeypatch):
    import io
    import tarfile
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        data = b"x = 1\n"
        info = tarfile.TarInfo("repo-abc/a.py")
        info.size = len(data)
        tar.addfile(info, io.BytesIO(data))
    seen = []
    monkeypatch.setattr(builder, "http", lambda method, url, token="", body=None, raw=False:
                        seen.append(token) or buf.getvalue())
    builder.fetch_source("o/r", "main", tmp_path / "a", token="ghp_made_up")
    builder.fetch_source("o/r", "main", tmp_path / "b")
    assert seen == ["ghp_made_up", ""] and (tmp_path / "a/a.py").read_text() == "x = 1\n"


class Resp:
    def __init__(self, url, body=b"{}"):
        self.url, self.body = url, body

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def geturl(self):
        return self.url

    def read(self):
        return self.body


def test_a_token_saved_with_a_line_break_still_works(monkeypatch):
    sent = []
    monkeypatch.setattr(builder.urllib.request, "urlopen",
                        lambda req, timeout=0: sent.append(req.get_header("Authorization")) or Resp(req.full_url))
    assert builder.http("GET", "https://api.github.com/repos/o/r", token="ghp_made_up\n") == {}
    assert sent == ["Bearer ghp_made_up"]


def test_a_refused_token_reads_a_public_repo_without_it_once(monkeypatch):
    import urllib.error
    sent = []

    def urlopen(req, timeout=0):
        sent.append(req.get_header("Authorization"))
        if req.get_header("Authorization"):
            raise urllib.error.HTTPError(req.full_url, 401, "Bad credentials", {}, None)
        return Resp(req.full_url)
    monkeypatch.setattr(builder.urllib.request, "urlopen", urlopen)
    assert builder.http("GET", "https://api.github.com/repos/o/r", token="ghp_old") == {}
    assert sent == ["Bearer ghp_old", None]
    sent.clear()
    with pytest.raises(urllib.error.HTTPError):  # a write never goes out unsigned
        builder.http("POST", "https://api.github.com/repos/o/r/pulls", token="ghp_old", body={})
    assert sent == ["Bearer ghp_old"]


def test_a_job_whose_shown_file_isnt_built_yet_waits_without_a_model_call(office):
    import io
    import tarfile
    from office_os.agency import orchestra
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tar:
        for name in ("r-1/office_os/__init__.py", "r-1/office_os/agency/__init__.py"):
            info = tarfile.TarInfo(name)
            tar.addfile(info, io.BytesIO(b""))
    orchestra.add(office, "build", "Part 2", {"goal": "use part one", "write": ["office_os/agency/two.py"],
                                              "show": ["office_os/agency/one.py"], "branch": "two"}, ref="build:two:v1")
    j = orchestra.claim(office, "w1", lanes=("hard",))

    class NoModel:
        models = {"hard": "h", "fast": "f"}

        def chat(self, *a, **k):
            raise AssertionError("no model call while the part it builds on is missing")
    done = builder.run_build(office, NoModel(), j, "w1", env={}, get=lambda url: buf.getvalue(), run=Runs())
    assert done["status"] == "queued" and done["note"] == "waits for office_os/agency/one.py"
    assert done["not_before"] > time.time() + 1000 and done["tries"] == 0
    assert orchestra.claim(office, "w1", lanes=("hard",)) is None  # not picked again until then
