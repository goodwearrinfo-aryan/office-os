import hashlib
import hmac
import json
import time

import pytest

from office_os.agency import checks
from office_os.agency.brain import BrainError, ScriptedBrain
from office_os.agency.whatsapp import (AgentConfig, CloudAPISender, WhatsAppAgent, mask,
                                       parse_webhook, verify_signature)

OWNER = "919811100000"
CUSTOMER = "919876543210"


def payload(text, msg_id="wamid.1", sender=CUSTOMER, kind="text", ts=None):
    m = {"id": msg_id, "from": sender, "timestamp": str(int(ts or time.time())), "type": kind}
    if kind == "text":
        m["text"] = {"body": text}
    return {"entry": [{"changes": [{"value": {
        "contacts": [{"wa_id": sender, "profile": {"name": "Priya"}}], "messages": [m]}}]}]}


class FakeSender:
    def __init__(self):
        self.sent = []

    def __call__(self, to, text):
        self.sent.append((to, text))
        return {"messages": [{"id": f"out.{len(self.sent)}"}]}


def agent(office, answers, **cfg):
    sender = FakeSender()
    a = WhatsAppAgent(office, ScriptedBrain(answers), sender,
                      AgentConfig(business="Good Wearr", knowledge="Open 10 to 7, Mon to Sat.",
                                  owner_numbers=frozenset({OWNER}), **cfg))
    return a, sender


def answer(reply="We're open 10 to 7.", intent="hours", action="reply", confidence=0.95):
    return {"intent": intent, "reply": reply, "action": action, "confidence": confidence}


def test_reply_waits_for_yes(office):
    a, sender = agent(office, [answer()])
    out = a.handle(payload("When are you open?"))
    assert out[0]["check"] and sender.sent == []
    c = checks.get(office, out[0]["check"])
    assert c["status"] == "pending" and "Priya" in c["summary"] and CUSTOMER not in c["summary"]
    checks.decide(office, c["id"], True, "yes send", "aryan")
    a.carry_out(c["id"])
    assert sender.sent == [(CUSTOMER, "We're open 10 to 7.")]
    assert checks.get(office, c["id"])["status"] == "done"


def test_prompt_uses_notes(office):
    a, _ = agent(office, [answer()])
    a.handle(payload("hours?"))
    system = a.brain.calls[0]["messages"][0]["content"]
    assert "Open 10 to 7" in system and "Good Wearr" in system and a.brain.calls[0]["tier"] == "fast"


def test_owner_yes_on_whatsapp(office):
    a, sender = agent(office, [answer()])
    n = a.handle(payload("hours?"))[0]["check"]
    out = a.handle(payload(f"YES {n} looks right", msg_id="wamid.2", sender=OWNER))
    assert out[0]["approved"] and sender.sent[-1][0] == CUSTOMER
    assert checks.get(office, n)["owner_said"] == f"YES {n} looks right"
    # a stranger can't approve by texting YES
    m = a.handle(payload("price?", msg_id="wamid.3"))
    a.brain.answers.append(answer())
    n2 = a.handle(payload("hello", msg_id="wamid.4"))[0]["check"]
    a.handle(payload(f"YES {n2}", msg_id="wamid.5", sender="910000000000"))
    assert checks.get(office, n2)["status"] == "pending"


def test_owner_no_on_whatsapp(office):
    a, sender = agent(office, [answer()])
    n = a.handle(payload("hours?"))[0]["check"]
    out = a.handle(payload(f"no {n}", msg_id="wamid.2", sender=OWNER))
    assert out[0]["approved"] is False and sender.sent == []


def test_auto_intent_policy(office):
    a, sender = agent(office, [answer(), answer(intent="refund", reply="Refund done")],
                      auto_intents={"hours": "Aryan: opening hours can go out on their own"})
    out = a.handle(payload("hours?"))
    assert out[0]["sent"]["status"] == "done" and len(sender.sent) == 1
    out = a.handle(payload("refund me", msg_id="wamid.2"))
    assert "sent" not in out[0] and len(sender.sent) == 1  # anything not named still asks
    low = agent(office, [answer(confidence=0.4)], auto_intents={"hours": "ok"})
    out = low[0].handle(payload("hours??", msg_id="wamid.9"))
    assert "sent" not in out[0]


def test_stop_opts_out(office):
    a, sender = agent(office, [answer(), answer()])
    n = a.handle(payload("hours?"))[0]["check"]
    assert a.handle(payload("STOP", msg_id="wamid.2"))[0]["opted_out"]
    assert a.handle(payload("hello", msg_id="wamid.3"))[0]["skipped"] == "opted out"
    checks.decide(office, n, True, "yes", "aryan")
    assert a.carry_out(n)["status"] == "failed" and sender.sent == []
    a.handle(payload("start", msg_id="wamid.4"))
    assert "check" in a.handle(payload("hi again", msg_id="wamid.5"))[0]


def test_window_refused(office):
    a, sender = agent(office, [answer()])
    n = a.handle(payload("hours?", ts=time.time() - 30 * 3600))[0]["check"]
    checks.decide(office, n, True, "yes", "aryan")
    out = a.carry_out(n)
    assert out["status"] == "failed" and "24-hour" in out["result"] and sender.sent == []


def test_signature_and_dedupe(office):
    body = json.dumps(payload("hi")).encode()
    good = "sha256=" + hmac.new(b"s3cret", body, hashlib.sha256).hexdigest()
    assert verify_signature("s3cret", body, good)
    assert not verify_signature("s3cret", body, "sha256=00")
    assert not verify_signature("s3cret", body, None)
    a, _ = agent(office, [answer()])
    a.handle(payload("hi"))
    assert a.handle(payload("hi"))[0]["skipped"] == "seen"  # Meta retried
    assert len(a.brain.calls) == 1


def test_media_goes_to_person(office):
    a, _ = agent(office, [])
    out = a.handle(payload("", kind="image"))
    assert out[0]["action"] == "handoff"
    assert checks.get(office, out[0]["check"])["action"] == "whatsapp.handoff"


def test_brain_down_hands_off(office):
    a, _ = agent(office, [BrainError("NIM answered 503")])
    out = a.handle(payload("hi"))
    assert out[0]["action"] == "handoff"


def test_cloud_sender_body():
    seen = {}
    s = CloudAPISender("12345", "tok", transport=lambda u, h, b: seen.update(u=u, h=h, b=b) or {"messages": [{"id": "x"}]})
    s("919876543210", "hello")
    assert seen["u"].endswith("/12345/messages") and seen["h"]["Authorization"] == "Bearer tok"
    assert seen["b"]["to"] == "919876543210" and seen["b"]["text"]["body"] == "hello"
    with pytest.raises(ValueError):
        CloudAPISender("", "")


def test_mask_and_parse():
    assert mask("919876543210").endswith("3210") and "98765" not in mask("919876543210")
    msgs = parse_webhook({"entry": [{"changes": [{"value": {"messages": [
        {"id": "a", "from": "1", "type": "interactive", "timestamp": "1",
         "interactive": {"button_reply": {"title": "Track order"}}}]}}]}]})
    assert msgs[0].text == "Track order"
