"""A phone voice agent: answers live calls, talks with the caller, takes bookings.

Works with Twilio's voice webhooks (TwiML), so any Twilio number can point at
it. Each turn, the caller speaks, Twilio turns it into text, the brain answers
from the business's own notes, and the agent speaks the answer back and
listens again. Same rules as the WhatsApp agent:

  * a booking is never confirmed on the call: it becomes a human check, and
    the caller is told a person will confirm it
  * questions the notes can't answer go to a person: to the owner's number if
    one is set (the call is passed on), or the caller is told someone will
    call back, and a check is left
  * every request is checked against Twilio's X-Twilio-Signature
  * a call ends politely after MAX_TURNS, and numbers are masked in summaries

The webhook server is separate from the dashboard so its sign-in rules stay
strict. Calls cost whatever the phone provider charges; this code costs nothing.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import os
from dataclasses import dataclass
from http import HTTPStatus
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any, Dict, Optional
from urllib.parse import parse_qs
from xml.sax.saxutils import escape, quoteattr

from . import checks
from .brain import BrainError
from .store import Store, agency_root
from .whatsapp import mask

MAX_TURNS = 8
SYSTEM = (
    "You are the phone assistant for {business}, talking to a caller. Use only the business notes below. "
    "Speak naturally in at most two short sentences, in the caller's language. Never confirm a booking "
    "yourself: say a person will confirm it. If the notes don't answer it, set action to handoff. "
    "Answer only with JSON: {{\"reply\": text to say, \"action\": \"continue\"|\"handoff\"|\"end\", "
    "\"booking\": {{\"date\", \"time\", \"people\", \"service\"}} only when they ask to book}}.\n"
    "Business notes:\n{knowledge}")


def twilio_signature(auth_token: str, url: str, params: Dict[str, str]) -> str:
    data = url + "".join(k + params[k] for k in sorted(params))
    return base64.b64encode(hmac.new(auth_token.encode(), data.encode(), hashlib.sha1).digest()).decode()


def verify_twilio(auth_token: str, url: str, params: Dict[str, str], signature: Optional[str]) -> bool:
    if not auth_token or not signature:
        return False
    return hmac.compare_digest(twilio_signature(auth_token, url, params), signature)


@dataclass
class CallConfig:
    business: str = "our business"
    knowledge: str = ""
    language: str = "en-IN"
    voice: str = ""                     # a Twilio voice name; empty uses Twilio's default
    handoff_number: str = ""            # the owner's own number to pass calls to, if set
    greeting: str = "Hello, thanks for calling {business}. How can I help you?"


class CallAgent:
    def __init__(self, settings, brain, cfg: CallConfig):
        self.s, self.brain, self.cfg = settings, brain, cfg
        self.calls = Store(agency_root(settings), "calls")

    # --- TwiML helpers ---
    def _say(self, text: str) -> str:
        voice = f" voice={quoteattr(self.cfg.voice)}" if self.cfg.voice else ""
        return f"<Say language={quoteattr(self.cfg.language)}{voice}>{escape(text)}</Say>"

    def _listen(self, text: str) -> str:
        return (f"<Response><Gather input=\"speech\" action=\"/voice/turn\" method=\"POST\" "
                f"speechTimeout=\"auto\" language={quoteattr(self.cfg.language)}>{self._say(text)}</Gather>"
                f"{self._say('Sorry, I did not hear anything. Goodbye.')}<Hangup/></Response>")

    def _end(self, text: str) -> str:
        return f"<Response>{self._say(text)}<Hangup/></Response>"

    # --- call state ---
    def _call(self, sid: str, caller: str) -> Dict[str, Any]:
        found = self.calls.find(sid=sid)
        return found[0] if found else self.calls.add({"sid": sid, "caller": caller, "turns": []})

    def _note(self, call: Dict[str, Any], role: str, text: str) -> Dict[str, Any]:
        return self.calls.update(call["id"], lambda c: dict(c, turns=(c.get("turns") or []) + [
            {"role": role, "text": text[:500]}]))

    # --- the webhook ---
    def answer(self, params: Dict[str, str]) -> str:
        call = self._call(params.get("CallSid", ""), params.get("From", ""))
        hello = self.cfg.greeting.format(business=self.cfg.business)
        self._note(call, "agent", hello)
        return self._listen(hello)

    def turn(self, params: Dict[str, str]) -> str:
        sid, caller = params.get("CallSid", ""), params.get("From", "")
        call = self._call(sid, caller)
        heard = (params.get("SpeechResult") or "").strip()
        if not heard:
            return self._listen("Sorry, could you say that again?")
        call = self._note(call, "caller", heard)
        if sum(1 for t in call["turns"] if t["role"] == "caller") > MAX_TURNS:
            self._leave_for_person(sid, caller, "the call ran long")
            return self._end("Thank you for calling. Someone from our team will call you back. Goodbye.")
        history = "\n".join(f"{t['role']}: {t['text']}" for t in call["turns"])
        messages = [{"role": "system", "content": SYSTEM.format(business=self.cfg.business,
                                                               knowledge=self.cfg.knowledge or "(none)")},
                    {"role": "user", "content": history}]
        try:
            plan = self.brain.chat_json(messages, tier="fast", purpose="phone call")
        except BrainError:
            return self._hand_off(sid, caller, "the assistant couldn't answer")
        reply = str(plan.get("reply") or "").strip()[:400] or "Sorry, could you say that again?"
        action = plan.get("action") if plan.get("action") in ("continue", "handoff", "end") else "continue"
        booking = plan.get("booking") if isinstance(plan.get("booking"), dict) else None
        if booking:
            details = {k: str(booking.get(k, ""))[:80] for k in ("date", "time", "people", "service")}
            checks.ask(self.s, "phone", "booking.request", dict(details, to=caller, call=sid),
                       f"Book {mask(caller)} (phone call): "
                       + ", ".join(f"{k} {v}" for k, v in details.items() if v),
                       risk="medium", ref=f"callbook:{sid}:{details['date']}:{details['time']}")
            reply = reply.rstrip(".") + ". A person from our team will confirm your booking shortly."
        self._note(call, "agent", reply)
        if action == "handoff":
            return self._hand_off(sid, caller, "the caller asked something the notes don't cover", reply)
        if action == "end":
            return self._end(reply + " Goodbye.")
        return self._listen(reply)

    def _leave_for_person(self, sid: str, caller: str, why: str) -> Dict[str, Any]:
        return checks.ask(self.s, "phone", "call.back", {"to": caller, "call": sid},
                          f"Call back {mask(caller)}: {why}", risk="low", ref=f"callback:{sid}")

    def _hand_off(self, sid: str, caller: str, why: str, said: str = "") -> str:
        if self.cfg.handoff_number:
            return (f"<Response>{self._say(said) if said else ''}{self._say('Let me connect you to a person.')}"
                    f"<Dial>{escape(self.cfg.handoff_number)}</Dial></Response>")
        self._leave_for_person(sid, caller, why)
        return self._end((said + " " if said else "") + "Someone from our team will call you back soon. Goodbye.")


def make_handler(agent: CallAgent, auth_token: str, public_url: str):
    base = public_url.rstrip("/")

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, fmt, *args):
            pass

        def do_POST(self):
            try:
                n = int(self.headers.get("Content-Length", "0"))
            except ValueError:
                n = -1
            if n < 0 or n > 100_000:
                return self._send(HTTPStatus.REQUEST_ENTITY_TOO_LARGE, "")
            params = {k: v[-1] for k, v in parse_qs(self.rfile.read(n).decode()).items()}
            path = self.path.split("?")[0]
            if not verify_twilio(auth_token, base + self.path, params, self.headers.get("X-Twilio-Signature")):
                return self._send(HTTPStatus.FORBIDDEN, "")
            if path == "/voice":
                return self._send(HTTPStatus.OK, agent.answer(params))
            if path == "/voice/turn":
                return self._send(HTTPStatus.OK, agent.turn(params))
            return self._send(HTTPStatus.NOT_FOUND, "")

        def _send(self, status, xml: str):
            body = xml.encode()
            self.send_response(status)
            self.send_header("Content-Type", "text/xml")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
    return Handler


def serve(agent: CallAgent, host: str = "127.0.0.1", port: int = 4792,
          env: Optional[Dict[str, str]] = None) -> ThreadingHTTPServer:
    env = dict(os.environ if env is None else env)
    token, url = env.get("TWILIO_AUTH_TOKEN", ""), env.get("OFFICE_CALLS_PUBLIC_URL", "")
    if not token or not url.startswith("https://"):
        raise ValueError("set TWILIO_AUTH_TOKEN and OFFICE_CALLS_PUBLIC_URL (the https address Twilio calls)")
    return ThreadingHTTPServer((host, port), make_handler(agent, token, url))
