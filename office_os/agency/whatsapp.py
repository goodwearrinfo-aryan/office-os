"""WhatsApp Business agent that drafts, then asks a person before it acts.

Flow for each incoming customer message (WhatsApp Cloud API webhook):

  1. The webhook's X-Hub-Signature-256 is checked against the app secret;
     anything unsigned or wrongly signed is dropped.
  2. A message seen before (same WhatsApp message id) is skipped, so Meta's
     retries never draft twice.
  3. STOP / UNSUBSCRIBE opts the number out: nothing is ever drafted for it
     again until it writes START.
  4. The brain reads the last few turns and the business's own knowledge
     notes and answers in JSON: intent, reply, action (reply, handoff, none)
     and how sure it is.
  5. The reply becomes a human check. Nothing reaches the customer until a
     person approves it on the dashboard, or by replying "YES 12" / "NO 12"
     from an owner number. The owner can let named low-risk intents (say,
     opening hours) go out alone by writing a policy; anything else asks.
  6. Before sending, the 24-hour customer-care window is checked: outside it
     WhatsApp only allows approved templates, so a free-text reply is refused.

Phone numbers are masked in every summary and log line.
"""
from __future__ import annotations

import hashlib
import hmac
import json
import os
import re
import time
import urllib.error
import urllib.request
from dataclasses import dataclass, field
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Callable, Dict, List, Optional
from urllib.parse import parse_qs, urlsplit

from . import checks
from .brain import BrainError
from .store import Store, agency_root

GRAPH = "https://graph.facebook.com/v21.0"
WINDOW = 24 * 3600
STOP_WORDS = {"stop", "unsubscribe", "stop all", "cancel"}
START_WORDS = {"start", "unstop", "subscribe"}
ACTIONS = ("reply", "handoff", "none")
DECIDE_RE = re.compile(r"^\s*(yes|no|y|n|approve|decline)\s*#?(\d+)\b\s*(.*)$", re.I)
MAX_TURNS = 10
MAX_BODY = 1_000_000


def mask(number: str) -> str:
    digits = re.sub(r"\D", "", str(number))
    return ("+" + digits[:2] + "•" * max(0, len(digits) - 6) + digits[-4:]) if len(digits) > 6 else "•••"


def verify_signature(app_secret: str, body: bytes, header: Optional[str]) -> bool:
    if not app_secret or not header or not header.startswith("sha256="):
        return False
    want = hmac.new(app_secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(want, header.split("=", 1)[1].strip())


@dataclass
class Incoming:
    msg_id: str
    sender: str
    name: str
    text: str
    ts: float
    kind: str
    media: str = ""


def parse_webhook(payload: Dict[str, Any]) -> List[Incoming]:
    """Pull the customer messages out of a Cloud API webhook payload."""
    out: List[Incoming] = []
    for entry in payload.get("entry") or []:
        for change in entry.get("changes") or []:
            value = change.get("value") or {}
            names = {c.get("wa_id"): (c.get("profile") or {}).get("name", "")
                     for c in value.get("contacts") or []}
            for m in value.get("messages") or []:
                kind = m.get("type", "")
                if kind == "text":
                    text = (m.get("text") or {}).get("body", "")
                elif kind == "button":
                    text = (m.get("button") or {}).get("text", "")
                elif kind == "interactive":
                    i = m.get("interactive") or {}
                    text = ((i.get("button_reply") or i.get("list_reply") or {}).get("title", ""))
                elif kind == "audio":
                    text = ""
                    m["_media"] = (m.get("audio") or {}).get("id", "")
                else:
                    text = ""  # media, location, etc.: handed to a person, not drafted
                try:
                    ts = float(m.get("timestamp", time.time()))
                except (TypeError, ValueError):
                    ts = time.time()
                out.append(Incoming(str(m.get("id", "")), str(m.get("from", "")),
                                    names.get(m.get("from"), ""), text.strip(), ts, kind, m.get("_media", "")))
    return out


Sender = Callable[[str, str], Dict[str, Any]]


class CloudAPISender:
    """Sends a text through the WhatsApp Cloud API. Token from WHATSAPP_TOKEN."""

    def __init__(self, phone_number_id: str, token: str, transport=None):
        if not phone_number_id or not token:
            raise ValueError("set WHATSAPP_PHONE_NUMBER_ID and WHATSAPP_TOKEN")
        self.url = f"{GRAPH}/{phone_number_id}/messages"
        self.token = token
        self.transport = transport

    def __call__(self, to: str, text: str) -> Dict[str, Any]:
        return self._send({"messaging_product": "whatsapp", "to": to, "type": "text",
                           "text": {"preview_url": False, "body": text}})

    def template(self, to: str, name: str, lang: str = "en", params: Optional[List[str]] = None):
        """An approved template message: the only kind WhatsApp allows outside the 24-hour window."""
        tpl: Dict[str, Any] = {"name": name, "language": {"code": lang}}
        if params:
            tpl["components"] = [{"type": "body", "parameters": [{"type": "text", "text": str(p)} for p in params]}]
        return self._send({"messaging_product": "whatsapp", "to": to, "type": "template", "template": tpl})

    def audio(self, to: str, ogg: bytes) -> Dict[str, Any]:
        """Upload a spoken reply (OGG/Opus) and send it as a voice message."""
        import uuid as _uuid
        boundary = _uuid.uuid4().hex
        body = (f"--{boundary}\r\nContent-Disposition: form-data; name=\"messaging_product\"\r\n\r\nwhatsapp\r\n"
                f"--{boundary}\r\nContent-Disposition: form-data; name=\"type\"\r\n\r\naudio/ogg\r\n"
                f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"reply.ogg\"\r\n"
                "Content-Type: audio/ogg\r\n\r\n").encode() + ogg + f"\r\n--{boundary}--\r\n".encode()
        headers = {"Authorization": f"Bearer {self.token}",
                   "Content-Type": f"multipart/form-data; boundary={boundary}"}
        upload_url = self.url.rsplit("/messages", 1)[0] + "/media"
        if self.transport:
            media = self.transport(upload_url, headers, body)
        else:
            req = urllib.request.Request(upload_url, data=body, headers=headers, method="POST")
            with urllib.request.urlopen(req, timeout=30) as resp:
                media = json.loads(resp.read().decode())
        media_id = (media or {}).get("id")
        if not media_id:
            raise RuntimeError("WhatsApp didn't take the voice reply")
        return self._send({"messaging_product": "whatsapp", "to": to, "type": "audio", "audio": {"id": media_id}})

    def media(self, media_id: str) -> bytes:
        """Download a customer's media (a voice note) by its id."""
        headers = {"Authorization": f"Bearer {self.token}"}
        if self.transport:
            return self.transport(f"{GRAPH}/{media_id}", headers, None)
        req = urllib.request.Request(f"{GRAPH}/{media_id}", headers=headers)
        with urllib.request.urlopen(req, timeout=20) as resp:
            url = json.loads(resp.read().decode())["url"]
        if not url.startswith("https://"):
            raise RuntimeError("WhatsApp gave a media address that isn't https")
        with urllib.request.urlopen(urllib.request.Request(url, headers=headers), timeout=60) as resp:
            return resp.read(25_000_000)

    def _send(self, body: Dict[str, Any]) -> Dict[str, Any]:
        headers = {"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"}
        if self.transport:
            return self.transport(self.url, headers, body)
        req = urllib.request.Request(self.url, data=json.dumps(body).encode(), headers=headers,
                                     method="POST")
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                return json.loads(resp.read().decode())
        except urllib.error.HTTPError as exc:
            raise RuntimeError(f"WhatsApp answered {exc.code}")


@dataclass
class AgentConfig:
    business: str = "our business"
    knowledge: str = ""                # the business's own notes: hours, prices, policies
    owner_numbers: frozenset = frozenset()
    auto_intents: Dict[str, str] = field(default_factory=dict)  # intent -> owner's own words
    auto_confidence: float = 0.85
    notify_owner: bool = False         # send the owner a "check #n" message on WhatsApp
    followup_template: str = ""        # an approved template to offer once the 24-hour window has closed
    template_lang: str = "en"
    crm: Any = None                    # a crm.py back end, or None
    crm_auto: str = ""                 # the owner's own words that let CRM notes go in without asking
    transcribe: Any = None             # voice.Transcriber: voice notes become text
    booking: Any = None                # a callable(details) that books; each booking waits for a yes
    speak: Any = None                  # voice.Speaker: answer a voice note with a voice note
    catalog: Any = None                # orders.Catalog: orders are priced from it and booked after a yes
    order_prefix: str = "WA"           # invoice number prefix for WhatsApp orders


SYSTEM = (
    "You answer WhatsApp messages for {business}. Use only the business notes below; if the "
    "notes don't answer it, say a person will reply and set action to handoff. Never promise "
    "prices, refunds or dates the notes don't state. Reply in the customer's language, in at "
    "most three short sentences. Answer only with JSON: {{\"intent\": short_snake_case, "
    "\"reply\": text, \"action\": \"reply\"|\"handoff\"|\"none\", \"confidence\": 0..1, and when they ask to "
    "book: \"booking\": {{\"date\", \"time\", \"people\", \"service\"}}, and when they order "
    "products: \"order\": [{{\"item\": what they called it, \"qty\": number}}] (never prices)}}.\n"
    "Business notes:\n{knowledge}")


class WhatsAppAgent:
    def __init__(self, settings, brain, sender: Optional[Sender], config: AgentConfig,
                 clock: Callable[[], float] = time.time):
        self.s, self.brain, self.send, self.cfg, self.clock = settings, brain, sender, config, clock
        root = agency_root(settings)
        self.seen = Store(root, "wa_seen")
        self.people = Store(root, "wa_people")

    # --- people and history ---
    def _person(self, number: str) -> Dict[str, Any]:
        found = self.people.find(number=number)
        if found:
            return found[0]
        return self.people.add({"number": number, "opted_out": False, "turns": [],
                                "last_inbound": 0.0})

    def _note_turn(self, number: str, role: str, text: str, inbound_ts: Optional[float] = None):
        p = self._person(number)

        def change(item):
            item["turns"] = (item.get("turns") or [])[-(MAX_TURNS - 1):] + [{"role": role, "text": text}]
            if inbound_ts:
                item["last_inbound"] = max(item.get("last_inbound", 0.0), inbound_ts)
            return item
        return self.people.update(p["id"], change)

    def _set_opt(self, number: str, out: bool):
        p = self._person(number)
        return self.people.update(p["id"], lambda i: dict(i, opted_out=out))

    # --- the webhook ---
    def handle(self, payload: Dict[str, Any]) -> List[Dict[str, Any]]:
        results = []
        for msg in parse_webhook(payload):
            if not msg.msg_id or self.seen.find(msg_id=msg.msg_id):
                results.append({"skipped": "seen", "msg_id": msg.msg_id})
                continue
            self.seen.add({"msg_id": msg.msg_id})
            results.append(self._one(msg))
        return results

    def _one(self, msg: Incoming) -> Dict[str, Any]:
        if msg.sender in self.cfg.owner_numbers:
            m = DECIDE_RE.match(msg.text)
            if m:
                yes = m.group(1).lower() in ("yes", "y", "approve")
                return self.owner_decides(int(m.group(2)), yes, msg.text, f"whatsapp:{mask(msg.sender)}")
        low = msg.text.lower().strip()
        if low in STOP_WORDS:
            self._set_opt(msg.sender, True)
            return {"opted_out": mask(msg.sender)}
        if low in START_WORDS:
            self._set_opt(msg.sender, False)
        person = self._person(msg.sender)
        if person.get("opted_out"):
            return {"skipped": "opted out", "who": mask(msg.sender)}
        if msg.kind == "audio" and msg.media and self.cfg.transcribe and hasattr(self.send, "media"):
            try:
                msg.text = self.cfg.transcribe(self.send.media(msg.media)).strip()
                msg.kind = "voice"
            except Exception:
                msg.text = ""  # couldn't hear it: a person listens instead
        person = self._note_turn(msg.sender, "customer",
                                 (f"(voice note) {msg.text}" if msg.kind == "voice" else msg.text) or f"[{msg.kind}]",
                                 msg.ts)
        if msg.name and not person.get("name"):
            person = self.people.update(person["id"], lambda i: dict(i, name=msg.name))
        if not msg.text:
            c = checks.ask(self.s, "whatsapp", "whatsapp.handoff", {"to": msg.sender, "kind": msg.kind},
                           f"{msg.name or mask(msg.sender)} sent a {msg.kind}; a person should look",
                           risk="low", ref=msg.msg_id)
            return {"check": c["id"], "action": "handoff"}
        return self._draft(msg, person)

    def _draft(self, msg: Incoming, person: Dict[str, Any]) -> Dict[str, Any]:
        history = "\n".join(f"{t['role']}: {t['text']}" for t in person.get("turns", []))
        messages = [{"role": "system", "content": SYSTEM.format(business=self.cfg.business,
                                                               knowledge=self.cfg.knowledge or "(none)")},
                    {"role": "user", "content": history}]
        try:
            plan = self.brain.chat_json(messages, tier="fast", purpose="whatsapp draft")
        except BrainError as exc:
            c = checks.ask(self.s, "whatsapp", "whatsapp.handoff", {"to": msg.sender},
                           f"Couldn't draft a reply to {msg.name or mask(msg.sender)} ({exc}); "
                           "a person should answer", risk="low", ref=msg.msg_id)
            return {"check": c["id"], "action": "handoff"}
        action = plan.get("action") if plan.get("action") in ACTIONS else "handoff"
        reply = str(plan.get("reply") or "").strip()[:1000]
        intent = re.sub(r"[^a-z0-9_]", "", str(plan.get("intent") or "unknown").lower())[:40] or "unknown"
        try:
            sure = float(plan.get("confidence", 0))
        except (TypeError, ValueError):
            sure = 0.0
        if action == "none" or not reply:
            return {"action": "none", "intent": intent}
        wanted = plan.get("order") if isinstance(plan.get("order"), list) else None
        if wanted and self.cfg.catalog is not None:
            return self._order(msg, wanted, intent)
        booking = plan.get("booking") if isinstance(plan.get("booking"), dict) else None
        if booking and self.cfg.booking:
            who = msg.name or mask(msg.sender)
            details = {k: str(booking.get(k, ""))[:80] for k in ("date", "time", "people", "service")}
            b = checks.ask(self.s, "whatsapp", "booking.request", dict(details, to=msg.sender, name=msg.name),
                           f"Book {who}: " + ", ".join(f"{k} {v}" for k, v in details.items() if v),
                           risk="medium", ref=f"book:{msg.msg_id}")
            c = checks.ask(self.s, "whatsapp", "whatsapp.send",
                           {"to": msg.sender, "text": reply, "intent": intent, "after_booking": b["id"]},
                           f"Reply to {who} once booking #{b['id']} is approved: {reply}", risk="low",
                           ref=msg.msg_id)
            return {"check": c["id"], "booking_check": b["id"], "action": "booking", "intent": intent,
                    "voice": msg.kind == "voice"}
        who = msg.name or mask(msg.sender)
        c = checks.ask(self.s, "whatsapp", "whatsapp.send",
                       {"to": msg.sender, "text": reply, "intent": intent, "handoff": action == "handoff",
                        "speak": msg.kind == "voice" and bool(self.cfg.speak)},
                       f"Reply to {who} ({intent}){' by voice' if msg.kind == 'voice' and self.cfg.speak else ''}: {reply}", risk="low" if action == "reply" else "medium",
                       ref=msg.msg_id)
        out = {"check": c["id"], "action": action, "intent": intent, "confidence": sure,
               "voice": msg.kind == "voice"}
        rule = self.cfg.auto_intents.get(intent)
        if rule and action == "reply" and sure >= self.cfg.auto_confidence:
            checks.decide(self.s, c["id"], True, rule, "policy")
            out["sent"] = self.carry_out(c["id"])
        elif self.cfg.notify_owner and self.send:
            for owner in self.cfg.owner_numbers:
                self.send(owner, f"Check #{c['id']}: {c['summary'][:300]}\nReply YES {c['id']} or NO {c['id']}.")
        return out

    def _order(self, msg: Incoming, wanted: List[Any], intent: str) -> Dict[str, Any]:
        """Price the order from the catalogue (never from the model), then ask the owner to book it.
        The confirmation to the customer waits until the order is booked."""
        from . import orders
        who = msg.name or mask(msg.sender)
        priced = orders.price(self.cfg.catalog, [w for w in wanted if isinstance(w, dict)][:30])
        if priced["problems"] or not priced["lines"]:
            c = checks.ask(self.s, "whatsapp", "whatsapp.handoff", {"to": msg.sender},
                           f"{who} wants to order, but a person should check: " + "; ".join(priced["problems"]),
                           risk="low", ref=msg.msg_id)
            return {"check": c["id"], "action": "handoff", "intent": intent, "problems": priced["problems"]}
        o = orders.ask_to_book(self.s, msg.sender, msg.name, priced, msg.msg_id)
        text = orders.confirmation(priced, self.cfg.business)
        c = checks.ask(self.s, "whatsapp", "whatsapp.send",
                       {"to": msg.sender, "text": text, "intent": intent, "after_order": o["id"]},
                       f"Confirm {who}'s order once #{o['id']} is booked: {orders.summary_text(priced)}",
                       risk="low", ref=msg.msg_id)
        return {"check": c["id"], "order_check": o["id"], "action": "order", "intent": intent,
                "total": priced["total"]}

    # --- deciding and sending ---
    def owner_decides(self, n: int, yes: bool, said: str, who: str) -> Dict[str, Any]:
        try:
            c = checks.decide(self.s, n, yes, said, who)
        except checks.CheckError as exc:
            return {"error": str(exc)}
        if yes:
            return {"check": n, "approved": True, "sent": self.carry_out(n)}
        return {"check": n, "approved": False}

    def carry_out(self, n: int) -> Dict[str, Any]:
        c = checks.claim(self.s, n)
        if c["action"] == "whatsapp.handoff":
            return checks.finish(self.s, n, True, "handed to a person")
        if c["action"] == "crm.sync":
            return self._crm_now(n, c["args"])
        if c["action"] == "whatsapp.template":
            return self._template_now(n, c["args"])
        if c["action"] == "booking.request":
            if not self.cfg.booking:
                return checks.finish(self.s, n, False, "no booking tool configured")
            try:
                return checks.finish(self.s, n, True, self.cfg.booking(c["args"]))
            except Exception as exc:
                return checks.finish(self.s, n, False, f"booking failed: {exc}")
        if c["action"] == "order.book":
            from . import orders
            try:
                done = checks.finish(self.s, n, True, orders.book(self.s, c["args"], self.cfg.catalog,
                                                                    self.cfg.order_prefix))
            except Exception as exc:
                return checks.finish(self.s, n, False, f"order not booked: {exc}")
            for early in checks.listing(self.s):  # a confirmation approved before the booking: ask again
                if early["args"].get("after_order") == n and early["status"] == checks.FAILED:
                    again = checks.ask(self.s, "whatsapp", "whatsapp.send",
                                       {k: v for k, v in early["args"].items() if k != "after_order"},
                                       early["summary"].replace(" once #", ", booked as #"), risk="low",
                                       ref=f"confirm:{n}")
                    done = dict(done, confirmation_check=again["id"])
            return done
        after_order = c["args"].get("after_order")
        if after_order:
            o = checks.get(self.s, after_order)
            if not o or o["status"] != checks.DONE:
                return checks.finish(self.s, n, False, f"order #{after_order} isn't booked, so the confirmation "
                                                       "wasn't sent")
        after = c["args"].get("after_booking")
        if after:
            b = checks.get(self.s, after)
            if not b or b["status"] != checks.DONE:
                return checks.finish(self.s, n, False, f"booking #{after} isn't done, so the confirmation wasn't sent")
        if c["action"] != "whatsapp.send":
            return checks.finish(self.s, n, False, f"not a WhatsApp action: {c['action']}")
        to, text = c["args"]["to"], c["args"]["text"]
        person = self._person(to)
        if person.get("opted_out"):
            return checks.finish(self.s, n, False, "the customer opted out")
        if self.clock() - float(person.get("last_inbound", 0)) > WINDOW:
            done = checks.finish(self.s, n, False, "outside WhatsApp's 24-hour window; needs a template")
            if self.cfg.followup_template:
                t = checks.ask(self.s, "whatsapp", "whatsapp.template",
                               {"to": to, "name": self.cfg.followup_template, "lang": self.cfg.template_lang,
                                "params": [person.get("name") or "there"]},
                               f"The 24-hour window closed; send {mask(to)} the approved "
                               f"'{self.cfg.followup_template}' template instead?", risk="low", ref=f"tpl:{n}")
                done = dict(done, template_check=t["id"])
            return done
        if not self.send:
            return checks.finish(self.s, n, False, "no WhatsApp sender configured")
        spoken = False
        if c["args"].get("speak") and self.cfg.speak and hasattr(self.send, "audio"):
            try:  # the same approved words, spoken; plain text if anything goes wrong
                sent = self.send.audio(to, self.cfg.speak(text))
                spoken = True
            except Exception:
                spoken = False
        if not spoken:
            try:
                sent = self.send(to, text)
            except Exception as exc:  # the API said no: keep the reason, don't retry blindly
                return checks.finish(self.s, n, False, f"send failed: {exc}")
        self._note_turn(to, "business", ("(voice) " if spoken else "") + text)
        done = checks.finish(self.s, n, True, {"message_id": ((sent or {}).get("messages") or [{}])[0].get("id")})
        self._crm(to, f"WhatsApp reply sent ({c['args'].get('intent', 'reply')}): {text}", ref=f"crm:{n}")
        return done

    # --- CRM and templates ---
    def _crm(self, to: str, note: str, ref: str) -> Optional[Dict[str, Any]]:
        if not self.cfg.crm:
            return None
        person = self._person(to)
        args = {"to": to, "name": person.get("name", ""), "note": note}
        c = checks.ask(self.s, "whatsapp", "crm.sync", args, f"Log in the CRM for {mask(to)}: {note[:120]}",
                       risk="low", ref=ref)
        if self.cfg.crm_auto and c["status"] == checks.PENDING:
            checks.decide(self.s, c["id"], True, self.cfg.crm_auto, "policy")
            return self.carry_out(c["id"])
        return c

    def _crm_now(self, n: int, args: Dict[str, Any]) -> Dict[str, Any]:
        if not self.cfg.crm:
            return checks.finish(self.s, n, False, "no CRM configured")
        try:
            self.cfg.crm.upsert_contact(args["to"], args.get("name", ""))
            out = self.cfg.crm.add_note(args["to"], args["note"])
        except Exception as exc:
            return checks.finish(self.s, n, False, f"CRM refused: {exc}")
        return checks.finish(self.s, n, True, out)

    def _template_now(self, n: int, args: Dict[str, Any]) -> Dict[str, Any]:
        if self._person(args["to"]).get("opted_out"):
            return checks.finish(self.s, n, False, "the customer opted out")
        if not self.send or not hasattr(self.send, "template"):
            return checks.finish(self.s, n, False, "this sender can't send templates")
        try:
            sent = self.send.template(args["to"], args["name"], args.get("lang", "en"), args.get("params"))
        except Exception as exc:
            return checks.finish(self.s, n, False, f"send failed: {exc}")
        return checks.finish(self.s, n, True, {"message_id": ((sent or {}).get("messages") or [{}])[0].get("id")})


# --- a small webhook server, separate from the dashboard so its auth stays strict ---
def make_webhook_handler(agent: WhatsAppAgent, app_secret: str, verify_token: str):
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass

        def _send(self, status, body=b"", ctype="text/plain"):
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):  # Meta's subscription check
            q = {k: v[-1] for k, v in parse_qs(urlsplit(self.path).query).items()}
            if (q.get("hub.mode") == "subscribe" and verify_token
                    and hmac.compare_digest(q.get("hub.verify_token", ""), verify_token)):
                return self._send(HTTPStatus.OK, q.get("hub.challenge", "").encode())
            return self._send(HTTPStatus.FORBIDDEN)

        def do_POST(self):
            try:
                n = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                n = -1
            if n < 0 or n > MAX_BODY:
                return self._send(HTTPStatus.REQUEST_ENTITY_TOO_LARGE)
            body = self.rfile.read(n)
            if not verify_signature(app_secret, body, self.headers.get("X-Hub-Signature-256")):
                return self._send(HTTPStatus.UNAUTHORIZED)
            try:
                payload = json.loads(body.decode())
            except ValueError:
                return self._send(HTTPStatus.BAD_REQUEST)
            results = agent.handle(payload if isinstance(payload, dict) else {})
            return self._send(HTTPStatus.OK, json.dumps({"handled": len(results)}).encode(),
                              "application/json")
    return Handler


def serve_webhook(agent: WhatsAppAgent, host: str = "127.0.0.1", port: int = 4790,
                  env: Optional[Dict[str, str]] = None) -> ThreadingHTTPServer:
    env = dict(os.environ if env is None else env)
    secret, token = env.get("WHATSAPP_APP_SECRET", ""), env.get("WHATSAPP_VERIFY_TOKEN", "")
    if not secret or not token:
        raise ValueError("set WHATSAPP_APP_SECRET and WHATSAPP_VERIFY_TOKEN")
    return ThreadingHTTPServer((host, port), make_webhook_handler(agent, secret, token))
