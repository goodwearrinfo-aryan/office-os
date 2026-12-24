import hashlib
import hmac
import json
from email.message import EmailMessage
from urllib.parse import urlencode

from office_os.agency import approvers, checks
from office_os.agency.whatsapp import DECIDE_RE


def new_check(office, summary="Reply to Priya: we open at 10"):
    return checks.ask(office, "whatsapp", "whatsapp.send", {"to": "91x", "text": "hi"}, summary, risk="low")


def test_telegram_and_slack_approvals(office):
    a, b = new_check(office), new_check(office, "Book ₹17.70 to Bank charges")
    sent = []
    tg = approvers.Telegram(office, "123:abc", "s3cret", ["555"], transport=lambda u, body: sent.append(body))
    tg.notify(a)
    assert sent[0]["chat_id"] == "555" and f"yes {a['id']}" in sent[0]["text"]
    upd = lambda chat, text: json.dumps({"message": {"chat": {"id": chat}, "text": text}}).encode()
    assert tg.handle({"X-Telegram-Bot-Api-Secret-Token": "wrong"}, upd(555, f"yes {a['id']}"))["refused"]
    assert tg.handle({"X-Telegram-Bot-Api-Secret-Token": "s3cret"}, upd(999, f"yes {a['id']}"))["refused"]
    out = tg.handle({"X-Telegram-Bot-Api-Secret-Token": "s3cret"}, upd(555, f"yes {a['id']} go"))
    assert out["status"] == "approved" and checks.get(office, a["id"])["decided_by"] == "telegram:555"

    now = 1_800_000_000
    sl = approvers.Slack(office, "slacksecret", ["U1"], clock=lambda: now)

    def signed(form, ts=now, secret="slacksecret"):
        body = urlencode(form).encode()
        sig = "v0=" + hmac.new(secret.encode(), f"v0:{ts}:".encode() + body, hashlib.sha256).hexdigest()
        return {"X-Slack-Request-Timestamp": str(ts), "X-Slack-Signature": sig}, body
    h, body = signed({"user_id": "U1", "text": f"no {b['id']} wrong account"}, secret="other")
    assert sl.handle(h, body)["refused"] == "bad signature"
    h, body = signed({"user_id": "U1", "text": f"no {b['id']} wrong account"}, ts=now - 900)
    assert sl.handle(h, body)["refused"] == "bad signature"  # replayed
    h, body = signed({"user_id": "U2", "text": f"no {b['id']}"})
    assert sl.handle(h, body)["refused"] == "user not allowed"
    h, body = signed({"user_id": "U1", "text": f"no {b['id']} wrong account"})
    assert sl.handle(h, body)["status"] == "declined"


def mail(sender, auth, body, subject="Re: Check #1"):
    m = EmailMessage()
    m["From"], m["To"], m["Subject"] = sender, "office@goodwearr.in", subject
    if auth:
        m["Authentication-Results"] = auth
    m.set_content(body)
    return m.as_bytes()


def test_email_approval_needs_proof(office):
    c = new_check(office)
    em = approvers.Email(office, "aryan@goodwearr.in", "smtp.x", "imap.x", "office@goodwearr.in", "pw")
    good = "mx.google.com; dkim=pass header.i=@goodwearr.in; spf=pass smtp.mailfrom=aryan@goodwearr.in"
    assert em.handle_message(mail("aryan@goodwearr.in", None, f"yes {c['id']}"))["refused"]
    assert em.handle_message(mail("aryan@goodwearr.in", "mx; dkim=pass header.i=@evil.com",
                                  f"yes {c['id']}"))["refused"]
    assert em.handle_message(mail("someone@else.com", good, f"yes {c['id']}"))["refused"]
    out = em.handle_message(mail("aryan@goodwearr.in", good,
                                 f"yes {c['id']} fine by me\n\nOn Tue, Office wrote:\n> Check #{c['id']}"))
    assert out["status"] == "approved"
    assert checks.get(office, c["id"])["owner_said"] == f"yes {c['id']} fine by me"


def test_decision_words_everywhere():
    for text in ("yes 12 ok", "No #12 wrong", "approve 12", "decline 12 later"):
        assert approvers.parse_decision(text)[0] == 12 and DECIDE_RE.match(text)
    assert approvers.parse_decision("yes please") is None


def test_notify_new_once(office):
    c = new_check(office)
    seen = []

    class Ch:
        def notify(self, check):
            seen.append(check["id"])

    class Broken:
        def notify(self, check):
            raise OSError("down")
    assert approvers.notify_new(office, [Ch(), Broken()]) == [c["id"]]
    assert approvers.notify_new(office, [Ch()]) == [] and seen == [c["id"]]
