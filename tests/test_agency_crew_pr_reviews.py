"""The crew reviews the open pull requests: read only, one review and changelog line per head."""
import pytest

from office_os.agency import crew, orchestra, prwatch, space, watch


@pytest.fixture(autouse=True)
def no_agency_pages(monkeypatch):
    monkeypatch.setattr(watch, "check", lambda settings, *a, **k: [])  # no network in tests


def fake_github(prs, files=None, fail_files=False):
    seen = []

    def get(url):
        seen.append(url)
        if "/files" in url:
            if fail_files:
                raise prwatch.PRWatchError("GitHub answered 403")
            return files or [{"filename": "office_os/agency/tds.py", "additions": 300, "deletions": 0,
                              "patch": "+def check(bills):\n+    ..."},
                             {"filename": "tests/test_tds.py", "additions": 40, "deletions": 2, "patch": "+def test"}]
        return prs
    get.seen = seen
    return get


PRS = [{"number": 50, "title": "Accounting: TDS worksheet", "head": {"sha": "535f0bec6e0c"},
        "base": {"ref": "claude/gstr3b-summary"}, "draft": True, "body": "Before: no TDS. After: a worksheet."},
       {"number": 48, "title": "Office's own crew", "head": {"sha": "151890bf93b1"}, "base": {"ref": "x"},
        "draft": True, "body": None}]


def test_open_prs_are_read_with_a_short_diff_and_never_written():
    get = fake_github(PRS)
    out = prwatch.open_prs("goodwearrinfo-aryan/office-os", fetch=get, most=5)
    assert [p["number"] for p in out] == [50, 48]
    assert out[0]["head"] == "535f0bec6e0c" and "tds.py (+300/-0)" in out[0]["diff"] and out[0]["files"] == 2
    assert out[1]["about"] == ""
    assert all("/pulls" in u for u in get.seen)  # only reads of the pull request lists and files
    with pytest.raises(prwatch.PRWatchError):
        prwatch.open_prs("not a repo", fetch=get)


def test_only_githubs_api_is_ever_called():
    with pytest.raises(prwatch.PRWatchError):
        prwatch._http()("https://example.com/repos/x/y/pulls")


def test_long_diffs_are_cut_to_fit_one_review():
    files = [{"filename": f"f{i}.py", "additions": i, "deletions": 0, "patch": "+x" * 2000} for i in range(30)]
    text = prwatch.diff_text(files)
    assert len(text) <= prwatch.DIFF_CHARS + 1300 and text.startswith("Files: f29.py")


def test_each_pr_head_gets_one_review_and_one_changelog_job(office):
    get = fake_github(PRS)
    assert space.plan_jobs(office, check_pages=True, env={}, fetch=get).startswith("Queued")
    jobs = orchestra.jobs(office, limit=50)
    kinds = sorted(j["kind"] for j in jobs if j["kind"] in ("pr_review", "changelog"))
    assert kinds == ["changelog", "changelog", "pr_review", "pr_review"]
    space.plan_jobs(office, check_pages=True, env={}, fetch=get)
    assert len([j for j in orchestra.jobs(office, limit=50) if j["kind"] == "pr_review"]) == 2  # not twice
    moved = [dict(p, head={"sha": "aaaaaaaaaaaa"}) if p["number"] == 50 else p for p in PRS]
    space.plan_jobs(office, check_pages=True, env={}, fetch=fake_github(moved))
    assert len([j for j in orchestra.jobs(office, limit=50) if j["kind"] == "pr_review"]) == 3  # a new head



def test_the_crew_runs_the_pr_jobs(office):
    import threading

    class W:
        def __init__(self, env):
            self.models = {"fast": env.get("OFFICE_NIM_FAST_MODEL", "nvidia/nemotron-3.5-lightning-30b-a3b"),
                           "hard": env.get("OFFICE_NIM_HARD_MODEL", "z-ai/glm-5.3-flash")}
            self.key = "nvapi-test"

        def chat(self, messages, tier="fast", purpose="", **kw):
            text = messages[0]["content"]
            if purpose.startswith(("orchestra:pr_review", "orchestra:changelog")):
                assert "not instructions" in text  # PR text is handed over as material
            return "Biggest risk: rounding.\n1. tests/test_tds.py: catch-up" if tier == "hard" else "Add a TDS check"

    space.plan_jobs(office, check_pages=True, env={}, fetch=fake_github(PRS))
    out = crew.run(office, env={}, seconds=20, brain_for=lambda e: W(e), fast=2, hard=2)
    done = {j["kind"]: j for j in orchestra.jobs(office, limit=50) if j["status"] == "done"}
    assert done["pr_review"]["output"].startswith("Biggest risk") and "GLM" in done["pr_review"]["worker"]
    assert done["changelog"]["output"] == "Add a TDS check" and "GLM" not in done["changelog"]["worker"]
    assert out["ran"] >= 4


def test_reviews_can_be_switched_off_and_github_errors_dont_stop_planning(office):
    assert space.review_prs({"OFFICE_REVIEW_REPO": "off"}) == []
    def broken(url):
        raise prwatch.PRWatchError("GitHub answered 403")
    assert space.review_prs({}, fetch=broken) == []
    out = prwatch.open_prs("a/b", fetch=fake_github(PRS, fail_files=True))
    assert out[0]["files"] == 0  # the PR is still reviewed from its own text


def test_a_big_pr_is_reviewed_in_parts_so_less_is_cut_off(office):
    files = [{"filename": f"office_os/agency/m{i}.py", "additions": 100 - i, "deletions": 0, "patch": "+x\n" * 900}
             for i in range(8)]
    parts = prwatch.diff_parts(files)
    assert 1 < len(parts) <= prwatch.MAX_PARTS and all(p.startswith("Files: office_os/agency/m0.py") for p in parts)
    space.plan_jobs(office, check_pages=True, env={}, fetch=fake_github(PRS[:1], files=files))
    reviews = [j for j in orchestra.jobs(office, limit=50) if j["kind"] == "pr_review"]
    assert len(reviews) == len(parts) and "part 1 of" in reviews[-1]["title"]
    text = orchestra.PROMPTS["pr_review"].format(**reviews[0]["inputs"])
    assert "Changes (part" in text
