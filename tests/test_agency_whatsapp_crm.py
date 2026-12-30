import time

from office_os.agency import checks
from office_os.agency.brain import ScriptedBrain
from office_os.agency.crm import HubSpotCRM, JsonlCRM, WebhookCRM
from office_os.agency.whatsapp import AgentConfig, CloudAPISender, WhatsAppAgent

CUSTOMER = "919876543210"


def payload(text, msg_id="wamid.1", ts=None):
    return {"entry": [{"changes": [{"value": {
        "contacts": [{"wa_id": CUSTOMER, "profile": {"name": "Priya Shah"}}],
        "messages": [{"id": msg_id, "from": CUSTOMER, "timestamp": str(int(ts or time.time())),
                      "type": "text", "text": {"body": text}}]}}]}]}


ANSWER = {"intent": "hours", "reply": "Open 10 to 7.", "action": "reply", "confidence": 0.9}


class Sender:
    def __init__(self):
        self.sent, self.templates = [], []

    def __call__(self, to, text):
        self.sent.append((to, text))
        return {"messages": [{"id": "m1"}]}

    def template(self, to, name, lang, params):
        self.templates.append((to, name, lang, params))
        return {"messages": [{"id": "t1"}]}


def test_crm_sync_after_send(office, tmp_path):
    crm = JsonlCRM(tmp_path / "crm.jsonl")
    a = WhatsAppAgent(office, ScriptedBrain([ANSWER]), Sender(), AgentConfig(crm=crm))
    n = a.handle(payload("hours?"))[0]["check"]
    checks.decide(office, n, True, "yes", "aryan")
    a.carry_out(n)
    sync = [c for c in checks.listing(office) if c["action"] == "crm.sync"]
    assert len(sync) == 1 and sync[0]["status"] == "pending"  # the CRM write asks too
    assert not (tmp_path / "crm.jsonl").exists()
    checks.decide(office, sync[0]["id"], True, "yes log it", "aryan")
    assert a.carry_out(sync[0]["id"])["status"] == "done"
    lines = (tmp_path / "crm.jsonl").read_text().splitlines()
    assert '"name": "Priya Shah"' in lines[0] and "Open 10 to 7." in lines[1]
    # with the owner's policy, notes go in on their own
    a2 = WhatsAppAgent(office, ScriptedBrain([ANSWER]), Sender(),
                       AgentConfig(crm=crm, crm_auto="Aryan: CRM notes can go in without asking"))
    n2 = a2.handle(payload("hours again", msg_id="wamid.2"))[0]["check"]
    checks.decide(office, n2, True, "yes", "aryan")
    a2.carry_out(n2)
    assert len((tmp_path / "crm.jsonl").read_text().splitlines()) == 4


def test_template_after_window(office):
    s = Sender()
    a = WhatsAppAgent(office, ScriptedBrain([ANSWER]), s, AgentConfig(followup_template="order_followup"))
    n = a.handle(payload("hours?", ts=time.time() - 30 * 3600))[0]["check"]
    checks.decide(office, n, True, "yes", "aryan")
    out = a.carry_out(n)
    assert out["status"] == "failed" and s.sent == []
    t = checks.get(office, out["template_check"])
    assert t["action"] == "whatsapp.template" and t["status"] == "pending"
    checks.decide(office, t["id"], True, "yes send the template", "aryan")
    assert a.carry_out(t["id"])["status"] == "done"
    assert s.templates == [(CUSTOMER, "order_followup", "en", ["Priya Shah"])]


def test_template_body_and_crm_backends():
    seen = {}
    s = CloudAPISender("1", "tok", transport=lambda u, h, b: seen.update(b=b) or {})
    s.template("91", "order_followup", "hi", ["Priya"])
    assert seen["b"]["type"] == "template" and seen["b"]["template"]["language"] == {"code": "hi"}
    assert seen["b"]["template"]["components"][0]["parameters"][0]["text"] == "Priya"
    calls = []
    w = WebhookCRM("https://hooks.example/crm", "sh", transport=lambda m, u, h, b: calls.append((m, h, b)) or {})
    w.add_note("91", "hi")
    assert calls[0][1]["X-Office-Secret"] == "sh" and calls[0][2]["event"] == "note"
    hs_calls = []

    def hs(method, url, headers, body):
        hs_calls.append((method, url.rsplit("/v3/", 1)[-1]))
        if url.endswith("/search"):
            return {"results": []}
        return {"id": 77}
    out = HubSpotCRM("pat", transport=hs).add_note("91", "hello")
    assert out == {"id": "77", "contact": "77"}
    assert [c[1] for c in hs_calls] == ["objects/contacts/search", "objects/contacts/search",
                                        "objects/contacts", "objects/notes"]
