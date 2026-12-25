"""Approve or decline checks from chat apps and email, not only the dashboard.

Each channel sends the owner a notice for a new check and reads the owner's
answer. The answer must be in the owner's own words and start with the
decision and the check number, the same everywhere:

    yes 12 send it        no 12 wrong price        approve #12 fine

Only allow-listed senders count, and every channel proves the message is
really from its platform before it is read:

  telegram  bot webhook; Telegram's X-Telegram-Bot-Api-Secret-Token header
            must match, and only allow-listed chat ids may decide
  slack     a slash command (/office yes 12 ...); Slack's v0 request
            signature is checked and must be under 5 minutes old, and only
            allow-listed user ids may decide
  email     a notice by SMTP; answers are read over IMAP and count only from
            the owner's address with a passing DKIM or SPF result for that
            address's own domain, as the receiving mail server recorded it

WhatsApp approvals live in whatsapp.py and use the same words.
"""
from __future__ import annotations

import email
import email.policy
import hashlib
import hmac
import imaplib
import json
import re
import smtplib
import time
import urllib.request
from email.message import EmailMessage
from email.utils import parseaddr
from typing import Any, Callable, Dict, Iterable, List, Optional
from urllib.parse import parse_qs

from . import checks

DECIDE_RE = re.compile(r"^\s*(yes|no|y|n|approve|decline)\s*#?(\d+)\b\s*(.*)$", re.I | re.S)
SLACK_MAX_AGE = 300


def parse_decision(text: str):
    """'yes 12 send it' -> (12, True). None if it isn't a decision."""
    m = DECIDE_RE.match(text or "")
    if not m:
        return None
    return int(m.group(2)), m.group(1).lower() in ("yes", "y", "approve")


def notice_text(c: Dict[str, Any]) -> str:
    return (f"Check #{c['id']} ({c['risk']} risk, from {c['source']}): {c['summary'][:400]}\n"
            f"Answer: yes {c['id']} <your words>  or  no {c['id']} <your words>")


def decide_from(settings, text: str, who: str) -> Dict[str, Any]:
    d = parse_decision(text)
    if d is None:
        return {"ignored": "not a decision; start with yes or no and the check number"}
    n, yes = d
    try:
        c = checks.decide(settings, n, yes, " ".join(text.split()), who)
    except checks.CheckError as exc:
        return {"error": str(exc)}
    return {"check": n, "status": c["status"]}


# --- Telegram ---
class Telegram:
    def __init__(self, settings, bot_token: str, secret: str, chat_ids: Iterable[str], transport=None):
        if not bot_token or not secret:
            raise ValueError("set TELEGRAM_BOT_TOKEN and TELEGRAM_WEBHOOK_SECRET")
        self.s, self.token, self.secret = settings, bot_token, secret
        self.chats = {str(c) for c in chat_ids}
        self.transport = transport

    def notify(self, c: Dict[str, Any]) -> List[Any]:
        out = []
        for chat in sorted(self.chats):
            body = {"chat_id": chat, "text": notice_text(c)}
            url = f"https://api.telegram.org/bot{self.token}/sendMessage"
            out.append(self.transport(url, body) if self.transport else _post_json(url, body))
        return out

    def handle(self, headers: Dict[str, str], body: bytes) -> Dict[str, Any]:
        got = headers.get("X-Telegram-Bot-Api-Secret-Token", "")
        if not hmac.compare_digest(got, self.secret):
            return {"refused": "bad secret"}
        try:
            update = json.loads(body.decode())
        except ValueError:
            return {"refused": "not JSON"}
        msg = update.get("message") or {}
        chat = str((msg.get("chat") or {}).get("id", ""))
        if chat not in self.chats:
            return {"refused": "chat not allowed"}
        return decide_from(self.s, str(msg.get("text", "")), f"telegram:{chat}")


# --- Slack ---
class Slack:
    def __init__(self, settings, signing_secret: str, user_ids: Iterable[str], webhook_url: str = "",
                 transport=None, clock: Callable[[], float] = time.time):
        if not signing_secret:
            raise ValueError("set SLACK_SIGNING_SECRET")
        self.s, self.secret, self.users = settings, signing_secret, set(user_ids)
        self.webhook_url, self.transport, self.clock = webhook_url, transport, clock

    def notify(self, c: Dict[str, Any]) -> Any:
        if not self.webhook_url:
            return None
        body = {"text": notice_text(c).replace("Answer: ", "Answer with /office ")}
        return self.transport(self.webhook_url, body) if self.transport else _post_json(self.webhook_url, body)

    def signed(self, headers: Dict[str, str], body: bytes) -> bool:
        ts, sig = headers.get("X-Slack-Request-Timestamp", ""), headers.get("X-Slack-Signature", "")
        try:
            if abs(self.clock() - int(ts)) > SLACK_MAX_AGE:
                return False
        except ValueError:
            return False
        want = "v0=" + hmac.new(self.secret.encode(), f"v0:{ts}:".encode() + body, hashlib.sha256).hexdigest()
        return hmac.compare_digest(want, sig)

    def handle(self, headers: Dict[str, str], body: bytes) -> Dict[str, Any]:
        if not self.signed(headers, body):
            return {"refused": "bad signature"}
        form = {k: v[-1] for k, v in parse_qs(body.decode()).items()}
        user = form.get("user_id", "")
        if user not in self.users:
            return {"refused": "user not allowed"}
        return decide_from(self.s, form.get("text", ""), f"slack:{user}")


# --- Email ---
AUTH_RESULT_RE = re.compile(r"\b(dkim|spf)=pass\b[^;]*?(?:header\.[id]|smtp\.mailfrom)=([^\s;]+)", re.I)


def mail_is_from(msg, owner: str) -> bool:
    """True when From is the owner and the receiving server recorded DKIM or SPF passing for their domain."""
    sender = parseaddr(str(msg.get("From", "")))[1].lower()
    if sender != owner.lower():
        return False
    domain = owner.lower().rsplit("@", 1)[-1]
    for header in msg.get_all("Authentication-Results", []) or []:
        for _kind, who in AUTH_RESULT_RE.findall(str(header)):
            who = who.lower().lstrip("@")
            if who == domain or who.endswith("@" + domain) or who.endswith("." + domain):
                return True
    return False


def answer_text(msg) -> str:
    """The first lines the owner wrote, above any quoted notice."""
    part = msg.get_body(preferencelist=("plain",)) if hasattr(msg, "get_body") else None
    text = part.get_content() if part is not None else ""
    lines = []
    for line in text.splitlines():
        if line.startswith(">") or re.match(r"^On .+wrote:$", line.strip()):
            break
        lines.append(line)
    return " ".join(" ".join(lines).split())


class Email:
    def __init__(self, settings, owner: str, smtp_host: str, imap_host: str, user: str, password: str,
                 smtp_port: int = 587, imap_port: int = 993):
        if not all((owner, smtp_host, imap_host, user, password)):
            raise ValueError("set OFFICE_APPROVER_EMAIL and the SMTP/IMAP host, user and password")
        self.s, self.owner = settings, owner
        self.smtp, self.imap = (smtp_host, smtp_port), (imap_host, imap_port)
        self.user, self.password = user, password

    def notify(self, c: Dict[str, Any]) -> None:
        m = EmailMessage()
        m["From"], m["To"] = self.user, self.owner
        m["Subject"] = f"Check #{c['id']}: {c['summary'][:80]}"
        m.set_content(notice_text(c) + "\n\nReply with your answer on the first line.")
        with smtplib.SMTP(*self.smtp, timeout=20) as s:
            s.starttls()
            s.login(self.user, self.password)
            s.send_message(m)

    def handle_message(self, raw: bytes) -> Dict[str, Any]:
        msg = email.message_from_bytes(raw, policy=email.policy.default)
        if not mail_is_from(msg, self.owner):
            return {"refused": "not provably from the owner"}
        text = answer_text(msg)
        if parse_decision(text) is None:  # answers may also sit in the subject: "yes 12 Re: Check #12"
            subj = re.sub(r"^\s*(re|fwd?):\s*", "", str(msg.get("Subject", "")), flags=re.I)
            text = text if parse_decision(subj) is None else subj
        return decide_from(self.s, text, f"email:{self.owner}")

    def poll(self) -> List[Dict[str, Any]]:
        out = []
        box = imaplib.IMAP4_SSL(*self.imap)
        try:
            box.login(self.user, self.password)
            box.select("INBOX")
            _, data = box.search(None, "UNSEEN", "FROM", f'"{self.owner}"')
            for num in (data[0] or b"").split():
                _, parts = box.fetch(num, "(RFC822)")
                raw = parts[0][1] if parts and isinstance(parts[0], tuple) else b""
                out.append(self.handle_message(raw))
        finally:
            try:
                box.logout()
            except Exception:
                pass
        return out


def _post_json(url: str, body: Dict[str, Any]) -> Any:
    req = urllib.request.Request(url, data=json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=20) as resp:
        raw = resp.read().decode()
    try:
        return json.loads(raw)
    except ValueError:
        return raw


def notify_new(settings, channels: Iterable[Any]) -> List[int]:
    """Send each channel a notice for every pending check it hasn't been told about."""
    from .store import Store, agency_root
    told = Store(agency_root(settings), "notified")
    done = {i["check"] for i in told.all()}
    sent = []
    for c in checks.listing(settings, checks.PENDING):
        if c["id"] in done:
            continue
        for ch in channels:
            try:
                ch.notify(c)
            except Exception as exc:  # one channel down shouldn't stop the others
                told.add({"check": -c["id"], "error": f"{type(ch).__name__}: {exc}"[:200]})
        told.add({"check": c["id"]})
        sent.append(c["id"])
    return sent


def make_handler(telegram: Optional[Telegram], slack: Optional[Slack]):
    from http import HTTPStatus
    from http.server import BaseHTTPRequestHandler

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass

        def do_POST(self):
            try:
                n = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                n = -1
            if n < 0 or n > 100_000:
                self.send_response(HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
                self.end_headers()
                return
            body = self.rfile.read(n)
            headers = {k: v for k, v in self.headers.items()}
            path = self.path.split("?")[0]
            if path == "/telegram" and telegram:
                out = telegram.handle(headers, body)
            elif path == "/slack" and slack:
                out = slack.handle(headers, body)
            else:
                out = {"refused": "not found"}
            refused = "refused" in out
            payload = json.dumps(out if path != "/slack" or refused else
                                 {"response_type": "ephemeral",
                                  "text": out.get("error") or out.get("ignored") or
                                  f"Check #{out['check']} is {out['status']}."}).encode()
            self.send_response(HTTPStatus.FORBIDDEN if refused else HTTPStatus.OK)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)
    return Handler


def channels_from_env(settings, env=None) -> Dict[str, Any]:
    """The approval channels whose secrets are set (TELEGRAM_*, SLACK_*, OFFICE_APPROVER_EMAIL and mail)."""
    import os
    e = dict(os.environ if env is None else env)
    ids = lambda name: [x.strip() for x in e.get(name, "").split(",") if x.strip()]
    out: Dict[str, Any] = {}
    if e.get("TELEGRAM_BOT_TOKEN"):
        out["telegram"] = Telegram(settings, e["TELEGRAM_BOT_TOKEN"], e.get("TELEGRAM_WEBHOOK_SECRET", ""),
                                   ids("TELEGRAM_CHAT_IDS"))
    if e.get("SLACK_SIGNING_SECRET"):
        out["slack"] = Slack(settings, e["SLACK_SIGNING_SECRET"], ids("SLACK_USER_IDS"), e.get("SLACK_WEBHOOK_URL", ""))
    if e.get("OFFICE_APPROVER_EMAIL"):
        out["email"] = Email(settings, e["OFFICE_APPROVER_EMAIL"], e.get("OFFICE_SMTP_HOST", ""),
                             e.get("OFFICE_IMAP_HOST", ""), e.get("OFFICE_MAIL_USER", ""),
                             e.get("OFFICE_MAIL_PASSWORD", ""))
    return out


def run_due(settings, channels: Dict[str, Any]) -> Dict[str, Any]:
    """The jobs a timer runs: tell the channels about new checks and read email answers."""
    out: Dict[str, Any] = {"notified": notify_new(settings, [c for c in channels.values() if c]),
                           "channels": sorted(channels)}
    if channels.get("email"):
        try:
            out["email_answers"] = channels["email"].poll()
        except Exception as exc:
            out["email_error"] = type(exc).__name__
    out["waiting"] = len(checks.listing(settings, checks.PENDING))
    return out
