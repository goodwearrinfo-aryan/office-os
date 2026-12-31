"""The joins into the build loop: lessons from failed builds, and more fix tries when calls are spare."""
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
