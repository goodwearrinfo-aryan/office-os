import io

import pytest

from office_os import api, auth, browser, dost, dost_api, dost_browse
from office_os.browser import Element, Page, Policy

PUBLIC = lambda host: ["93.184.216.34"]  # noqa: E731 - a public address for any host
POLICY = Policy(allowed_hosts=("example.com",), max_steps=10)
KW = {"policy": POLICY, "resolve": PUBLIC}


class FormSite(browser.Backend):
    """A contact form with a Send button, and a shop page with Pay now."""

    def __init__(self):
        self.clicked, self.typed, self.opened = [], [], []

    def _form(self, url="https://help.example.com/contact"):
        return Page(url=url, title="Contact us", text="Write to us.",
                    elements=[Element("e1", "textbox", "Message", "text"),
                              Element("e2", "button", "Send message"),
                              Element("e3", "button", "Pay now")])

    def open(self, url):
        self.opened.append(url)
        return self._form(url)

    def click(self, ref):
        self.clicked.append(ref)
        return Page(url="https://help.example.com/thanks", title="Thanks", text="We got it.", elements=[])

    def type(self, ref, text):
        self.typed.append((ref, text))
        return self._form()

    def select(self, ref, value): return self._form()
    def scroll(self): return self._form()
    def back(self): return self._form()
    def wait(self, seconds): return self._form()


def script(*acts):
    seq = list(acts)

    def decide(prompt):
        assert "Page:" in prompt
        return seq.pop(0) if seq else {"action": "give_up", "text": "out of steps"}
    return decide


def test_finished_job_is_ready_to_look_over(office):
    site = FormSite()
    t = dost_browse.start(office, "Find the support hours", "https://help.example.com/contact", backend=site,
                          decide=script({"action": "done", "text": "Open 9 to 6, Monday to Friday"}), **KW)
    assert t["state"] == "ready" and t["proposed_done"]
    assert t["done_note"] == "Open 9 to 6, Monday to Friday"
    assert t["title"] == "Browse: Find the support hours"


def test_a_press_that_matters_asks_and_goes_on_only_with_his_words(office):
    site = FormSite()
    t = dost_browse.start(office, "Send the refund request", "https://help.example.com/contact", backend=site,
                          decide=script({"action": "type", "ref": "e1", "text": "Refund for order"},
                                        {"action": "click", "ref": "e2"}), **KW)
    assert t["state"] == "ready" and t["question"] == 'Should I press "Send message" on help.example.com?'
    assert t["options"] == ["Go ahead", "Not now"]
    assert site.clicked == []                                 # nothing was pressed
    with pytest.raises(dost.DostError):
        dost_browse.answer(office, t["id"], "Go ahead", "", backend=site, decide=script(), **KW)

    site2 = FormSite()
    t = dost_browse.answer(office, t["id"], "Go ahead", "yes send it", backend=site2,
                           decide=script({"action": "type", "ref": "e1", "text": "Refund for order"},
                                         {"action": "click", "ref": "e2"},
                                         {"action": "done", "text": "Sent; ticket 4411"}), **KW)
    assert site2.clicked == ["e2"] and site2.opened == ["https://help.example.com/contact"]
    assert t["state"] == "ready" and t["done_note"] == "Sent; ticket 4411"
    assert any("You chose: Go ahead (you said: yes send it)" == u["text"] for u in t["updates"])
    rows = [r for r in (office.state / "browser.jsonl").read_text().splitlines() if "owner said: yes send it" in r]
    assert len(rows) == 1


def test_the_yes_covers_one_press_only(office):
    site = FormSite()
    t = dost_browse.start(office, "Send two messages", "https://help.example.com/contact", backend=site,
                          decide=script({"action": "click", "ref": "e2"}), **KW)

    class TwoSends(FormSite):
        def click(self, ref):
            self.clicked.append(ref)
            return self._form()

    site2 = TwoSends()
    t = dost_browse.answer(office, t["id"], "1", "go ahead", backend=site2,
                           decide=script({"action": "click", "ref": "e2"}, {"action": "click", "ref": "e2"}), **KW)
    assert site2.clicked == ["e2"] and t["state"] == "ready" and t["question"].startswith("Should I press")


def test_not_now_stops_the_task(office):
    site = FormSite()
    t = dost_browse.start(office, "Send it", "https://help.example.com/contact", backend=site,
                          decide=script({"action": "click", "ref": "e2"}), **KW)
    t = dost_browse.answer(office, t["id"], "Not now", "not now", backend=site, decide=script(), **KW)
    assert t["state"] == "stopped" and "not now" in t["blocked_reason"]
    with pytest.raises(dost.DostError):
        dost_browse.answer(office, t["id"], "Go ahead", "ok", backend=site, decide=script(), **KW)


def test_paying_is_never_offered(office):
    site = FormSite()
    t = dost_browse.start(office, "Pay the bill", "https://help.example.com/contact", backend=site,
                          decide=script({"action": "click", "ref": "e3"}), **KW)
    assert t["state"] == "stopped" and t["blocked_reason"] == 'pressing "Pay now" on help.example.com is yours to do'
    assert t["question"] is None and site.clicked == []


def test_refused_site_and_bad_input(office):
    t = dost_browse.start(office, "Look around", "https://evil.test/", backend=FormSite(), decide=script(), **KW)
    assert t["state"] == "stopped" and t["blocked_reason"].startswith("browser stopped:")
    t = dost_browse.start(office, "Give up", "https://help.example.com/contact", backend=FormSite(),
                          decide=script({"action": "give_up", "text": "no form here"}), **KW)
    assert t["state"] == "stopped" and "no form here" in t["blocked_reason"]
    with pytest.raises(dost.DostError):
        dost_browse.start(office, "x", "ftp://example.com", backend=FormSite(), decide=script(), **KW)


def test_tools(office, monkeypatch):
    monkeypatch.setattr(dost_browse, "_default_backend", lambda: FormSite())
    monkeypatch.setattr(dost_browse, "_default_decide",
                        lambda s, level="fast": script({"action": "click", "ref": "e2"}))
    monkeypatch.setenv("OFFICE_BROWSER_ALLOWED_HOSTS", "example.com")
    real = dost_browse.drive
    monkeypatch.setattr(dost_browse, "drive", lambda *a, **k: real(*a, **{**k, "resolve": PUBLIC}))
    bot = auth.Principal("dost-bot", frozenset({auth.READ, auth.SUBMIT}), "http")
    owner = auth.Principal("dost-owner", frozenset({auth.READ, auth.SUBMIT, auth.APPROVE}), "http")
    st, t = api.route(office, "POST", "/api/dost/browse", {},
                      {"goal": "Send the form", "url": "https://help.example.com/contact"}, bot)
    assert st == 200 and t["question"].startswith("Should I press"), t
    assert api.route(office, "POST", f"/api/dost/tasks/{t['id']}/browse-answer", {},
                     {"answer": "Go ahead", "owner_said": "send"}, bot)[0] == 403
    monkeypatch.setattr(dost_browse, "_default_decide",
                        lambda s, level="fast": script({"action": "click", "ref": "e2"},
                                                       {"action": "done", "text": "sent"}))
    st, t = api.route(office, "POST", f"/api/dost/tasks/{t['id']}/browse-answer", {},
                      {"answer": "Go ahead", "owner_said": "send"}, owner)
    assert st == 200 and t["done_note"] == "sent"
    out = io.StringIO()
    assert dost_api.cli(office, ["browse", "Find hours", "https://help.example.com/contact"], out) == 0


@pytest.fixture(autouse=True)
def _fresh_rate_limit(monkeypatch):
    # tools.call allows 30 acting calls a minute per caller name; these tests share names.
    from office_os import auth as _auth, tools as _tools
    monkeypatch.setattr(_tools, "_limiter", _auth.RateLimiter())
