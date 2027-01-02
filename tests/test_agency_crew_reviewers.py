from office_os import auth, tools
from office_os.agency import orchestra, space

PR = {"number": 7, "title": "Add a thing", "about": "", "head": "abc123", "files": 1,
      "diff": "--- a.py\n+x = 1", "diffs": ["--- a.py\n+x = 1", "--- b.py\n+y = 2"]}


def _finish(office, kind, text):
    for j in orchestra._jobs(office).all():
        if j["kind"] == kind and j["status"] == "queued":
            orchestra._jobs(office).update(j["id"], lambda x, t=text: dict(x, status="done", output=t))
            text = None if text is None else text
            return j


def test_every_part_must_pass_and_one_fail_fails_the_pr(office):
    orchestra.plan(office, prs=[dict(PR, repo="goodwearrinfo-aryan/office-os")])
    reviews = [j for j in orchestra.jobs(office, 50) if j["kind"] == "pr_review"]
    assert len(reviews) == 2 and "Start with one line: PASS or FAIL" in orchestra.PROMPTS["pr_review"]
    _finish(office, "pr_review", "PASS: small and tested")
    assert orchestra.verdicts(office)[0]["verdict"] == "waiting"
    _finish(office, "pr_review", "FAIL: it deletes old logs without asking")
    v = orchestra.verdicts(office)[0]
    assert v["verdict"] == "FAIL" and "deletes old logs" in v["why"][0] and v["parts_reviewed"] == "2 of 2"


def test_a_key_in_an_added_line_fails_without_any_model_call(office):
    key = "nvapi-" + "a" * 40
    orchestra.plan(office, prs=[dict(PR, diffs=[f"--- c.py\n+KEY = '{key}'"])])
    v = orchestra.verdicts(office)[0]
    assert v["verdict"] == "FAIL" and v["why"] == ["holds an NVIDIA key"] and key not in str(v)
    assert orchestra.secrets_in(f"--- c.py\n-KEY = '{key}'") == []       # a removed line is fine


def test_other_repos_are_reviewed_too_with_their_own_refs(office):
    prs = {"goodwearrinfo-aryan/office-os": [PR], "goodwearrinfo-aryan/pm-quant": [dict(PR, number=3)]}

    def fetch(url):
        for repo, items in prs.items():
            if f"/repos/{repo}/pulls?" in url:
                return [{"number": p["number"], "title": p["title"], "body": "", "head": {"sha": p["head"]},
                         "base": {"ref": "main"}} for p in items]
            if f"/repos/{repo}/pulls/" in url:
                return [{"filename": "a.py", "additions": 1, "deletions": 0, "patch": "+x = 1"}]
        return []
    got = space.review_prs({"OFFICE_REVIEW_REPO": "goodwearrinfo-aryan/office-os, goodwearrinfo-aryan/pm-quant"},
                           fetch=fetch)
    assert {p["repo"] for p in got} == {"goodwearrinfo-aryan/office-os", "goodwearrinfo-aryan/pm-quant"}
    orchestra.plan(office, prs=got)
    titles = [j["title"] for j in orchestra.jobs(office, 50) if j["kind"] == "pr_review"]
    assert any(t.startswith("Review pm-quant PR #3") for t in titles) and any(t.startswith("Review PR #7") for t in titles)
    rows = tools.call(office, "crew_reviews", {}, auth.Principal("chatgpt", frozenset({auth.READ}), "http"))
    assert {r["repo"] for r in rows} == {"goodwearrinfo-aryan/office-os", "goodwearrinfo-aryan/pm-quant"}
    assert space.verdict_rows(office)[0][2] == "waiting"
