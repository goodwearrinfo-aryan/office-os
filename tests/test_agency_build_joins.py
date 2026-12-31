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
