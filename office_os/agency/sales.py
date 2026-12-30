"""Sales and leads: automations 1 to 10 from Office's list of 100.

  capture     website forms, WhatsApp and Instagram messages into one lead list,
              merged by phone or email so one person is one lead (1)
  score       a 0-10 score from plain rules, sharpened by the fast NIM model
              when there's a key; hot, warm or cold (2)
  first reply a reply drafted the moment a lead arrives, waiting for a yes (3)
  follow-ups  a sequence (default after 1, 3 and 7 days) that stops the moment
              the lead answers, opts out, or is won or lost (4)
  meetings    free slots from busy times and working hours; booking waits (5)
  quotes      GST-correct quotes: CGST+SGST in the same state, IGST across (6)
  cleanup     duplicate contacts found by phone, email and name, merges asked (7)
  calls       a call transcript summed up with next steps, by the hard model (8)
  nudges      a lead that got a quote and went quiet gets one nudge (9)
  referrals   partner codes, the leads they bring and how many were won (10)

Every message to a lead and every change to a CRM is a human check: nothing is
sent from here. Phone numbers are stored in E.164 and shown masked.
"""
from __future__ import annotations

import json
import re
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Dict, Iterable, List, Optional, Tuple

from . import checks
from .brain import BrainError
from .store import Store, agency_root

SOURCE = "sales"
STAGES = ("new", "contacted", "quoted", "won", "lost")
FREE_MAIL = {"gmail.com", "yahoo.com", "yahoo.co.in", "outlook.com", "hotmail.com", "rediffmail.com",
             "icloud.com", "proton.me", "protonmail.com"}
HOT_WORDS = ("bulk", "wholesale", "order", "price", "quote", "urgent", "today", "asap", "pcs", "pieces",
             "dozen", "rate", "buy", "dealer", "distributor", "budget")
COLD_WORDS = ("just looking", "student", "project", "free", "job", "internship", "spam")
DEFAULT_SEQUENCE = [
    {"after_hours": 24, "text": "Hi {name}, just checking you saw our reply. Happy to answer anything."},
    {"after_hours": 72, "text": "Hi {name}, should I keep this open for you, or is now not a good time?"},
    {"after_hours": 168, "text": "Hi {name}, I'll close this for now. Reply any time and we'll pick it up."},
]
IST = timezone(timedelta(hours=5, minutes=30))


class SalesError(ValueError):
    pass


def _leads(settings) -> Store:
    return Store(agency_root(settings), "leads")


def phone_e164(raw: Any, country: str = "91") -> str:
    digits = re.sub(r"\D", "", str(raw or ""))
    if not digits:
        return ""
    if digits.startswith("00"):
        digits = digits[2:]
    if len(digits) == 11 and digits.startswith("0"):
        digits = digits[1:]
    if len(digits) == 10:
        digits = country + digits
    return "+" + digits if 10 <= len(digits) <= 15 else ""


def email_norm(raw: Any) -> str:
    e = str(raw or "").strip().lower()
    return e if re.fullmatch(r"[^@\s]+@[^@\s]+\.[a-z]{2,}", e) else ""


def mask(phone: str) -> str:
    d = re.sub(r"\D", "", phone or "")
    return "+" + d[:2] + "•" * max(0, len(d) - 6) + d[-4:] if len(d) > 6 else "•••"


# --- 1. capture ---
def normalize(source: str, payload: Dict[str, Any]) -> Dict[str, Any]:
    """One shape for every channel. Instagram gives no phone, only its own id."""
    p = payload or {}
    if source == "website":
        lead = {"name": p.get("name") or p.get("full_name") or "", "phone": phone_e164(p.get("phone") or p.get("mobile")),
                "email": email_norm(p.get("email")), "message": p.get("message") or p.get("enquiry") or "",
                "utm": {k: p[k] for k in ("utm_source", "utm_medium", "utm_campaign") if p.get(k)},
                "referral": p.get("ref") or p.get("referral") or ""}
    elif source == "whatsapp":
        lead = {"name": p.get("name") or p.get("profile_name") or "", "phone": phone_e164(p.get("from")),
                "email": "", "message": p.get("text") or "", "utm": {}, "referral": ""}
    elif source == "instagram":
        lead = {"name": p.get("username") or "", "phone": "", "email": "",
                "instagram_id": str(p.get("sender_id") or ""), "message": p.get("text") or "", "utm": {},
                "referral": ""}
    else:
        raise SalesError("source must be website, whatsapp or instagram")
    if not (lead["phone"] or lead["email"] or lead.get("instagram_id")):
        raise SalesError("a lead needs a phone, an email or an Instagram id")
    lead["name"] = " ".join(str(lead["name"]).split())[:80]
    lead["message"] = " ".join(str(lead["message"]).split())[:2000]
    return dict(lead, source=source)


def _match(existing: Dict[str, Any], lead: Dict[str, Any]) -> bool:
    return any(lead.get(k) and existing.get(k) == lead.get(k) for k in ("phone", "email", "instagram_id"))


def capture(settings, source: str, payload: Dict[str, Any], now: Optional[float] = None,
            brain=None, business: str = "us") -> Dict[str, Any]:
    """Add or merge a lead, score it, and draft the first reply (waiting for a yes)."""
    now = time.time() if now is None else now
    lead = normalize(source, payload)
    store = _leads(settings)
    match = next((l for l in store.all() if _match(l, lead)), None)
    touch = {"at": now, "source": source, "direction": "in", "text": lead["message"]}
    if match:
        def merge(l: Dict[str, Any]) -> Dict[str, Any]:
            for k in ("name", "phone", "email", "instagram_id", "referral"):
                if lead.get(k) and not l.get(k):
                    l[k] = lead[k]
            l["sources"] = sorted(set(l.get("sources", [])) | {source})
            l["touches"] = (l.get("touches") or []) + [touch]
            l["last_in"] = now
            return l
        saved = store.update(match["id"], merge)
        saved["merged"] = True
        return saved
    rec = dict(lead, sources=[source], touches=[touch], stage="new", last_in=now, last_out=None,
               followups_sent=0, opted_out=False)
    rec.update(score(rec, brain))
    saved = store.add(rec)
    draft_first_reply(settings, saved, brain, business, now)
    return _leads(settings).get(saved["id"])


# --- 2. score ---
def rule_score(lead: Dict[str, Any]) -> Tuple[int, List[str]]:
    s, why = 3, []
    msg = (lead.get("message") or "").lower()
    if lead.get("phone"):
        s += 1
        why.append("left a phone number")
    dom = (lead.get("email") or "").split("@")[-1]
    if dom and dom not in FREE_MAIL:
        s += 2
        why.append(f"company email ({dom})")
    hits = [w for w in HOT_WORDS if re.search(r"\b" + re.escape(w) + r"\b", msg)]
    if hits:
        s += min(3, len(hits))
        why.append("asks about " + ", ".join(hits[:3]))
    if re.search(r"\b\d{2,}\s*(pcs|pieces|units|qty|nos)?\b", msg):
        s += 1
        why.append("mentions a quantity")
    if any(w in msg for w in COLD_WORDS):
        s -= 3
        why.append("sounds like browsing, not buying")
    if len(msg) < 5:
        s -= 1
        why.append("said almost nothing")
    return max(0, min(10, s)), why


def band(value: int) -> str:
    return "hot" if value >= 7 else ("warm" if value >= 4 else "cold")


def score(lead: Dict[str, Any], brain=None) -> Dict[str, Any]:
    value, why = rule_score(lead)
    by = "rules"
    if brain is not None and lead.get("message"):
        try:
            out = brain.chat_json([
                {"role": "system", "content": "Score a sales lead for a small Indian business from 0 to 10 "
                 "for how likely it is to buy soon. Reply only with JSON {\"value\": n, \"why\": short reason}."},
                {"role": "user", "content": json.dumps({"message": lead["message"], "rules_said": value})}],
                tier="fast", purpose="lead score", max_tokens=120)
            v = int(out.get("value"))
            if 0 <= v <= 10:
                value = round((value + v) / 2)  # the rules keep the model honest
                why = why + [str(out.get("why", ""))[:120]]
                by = "rules+nim"
        except (BrainError, TypeError, ValueError):
            pass
    return {"score": value, "band": band(value), "why": [w for w in why if w], "scored_by": by}


# --- 3. instant first reply ---
def _channel(lead: Dict[str, Any]) -> Tuple[str, str]:
    if lead.get("phone") and ("whatsapp" in lead.get("sources", []) or not lead.get("email")):
        return "whatsapp", lead["phone"]
    if lead.get("email"):
        return "email", lead["email"]
    if lead.get("instagram_id"):
        return "instagram", lead["instagram_id"]
    return "whatsapp", lead.get("phone", "")


def draft_first_reply(settings, lead: Dict[str, Any], brain=None, business: str = "us",
                      now: Optional[float] = None) -> Dict[str, Any]:
    now = time.time() if now is None else now
    name = (lead.get("name") or "there").split()[0]
    text = f"Hi {name}, thanks for reaching out to {business}! Could you tell me what you need and how many, so I can send prices?"
    if brain is not None and lead.get("message"):
        try:
            out = brain.chat_json([
                {"role": "system", "content": f"You reply for {business}. Write a short, warm first reply (2 "
                 "sentences, no promises on price or stock) to this enquiry. JSON {\"text\": ...}."},
                {"role": "user", "content": lead["message"]}], tier="fast", purpose="first reply", max_tokens=150)
            text = str(out.get("text") or text)[:600]
        except BrainError:
            pass
    channel, to = _channel(lead)
    return checks.ask(settings, SOURCE, "send_message", {"lead": lead["id"], "channel": channel, "to": to,
                                                         "text": text, "kind": "first_reply"},
                      f"First reply to {lead.get('name') or 'a new lead'} ({lead['band']}, {channel}): {text}",
                      risk="low", ref=f"sales:first:{lead['id']}")


def mark_sent(settings, lead_id: Any, kind: str, now: Optional[float] = None) -> Dict[str, Any]:
    """Call once a check's message really went out."""
    now = time.time() if now is None else now

    def change(l: Dict[str, Any]) -> Dict[str, Any]:
        l["last_out"] = now
        l["touches"] = (l.get("touches") or []) + [{"at": now, "direction": "out", "kind": kind}]
        if l.get("stage") == "new":
            l["stage"] = "contacted"
        if kind == "followup":
            l["followups_sent"] = int(l.get("followups_sent", 0)) + 1
        if kind == "quote":
            l["stage"], l["quoted_at"] = "quoted", now
        if kind == "nudge":
            l["nudged"] = True
        return l
    return _leads(settings).update(lead_id, change)


def set_stage(settings, lead_id: Any, stage: str) -> Dict[str, Any]:
    if stage not in STAGES:
        raise SalesError(f"stage must be one of {', '.join(STAGES)}")
    return _leads(settings).update(lead_id, lambda l: dict(l, stage=stage))


def opt_out(settings, lead_id: Any) -> Dict[str, Any]:
    return _leads(settings).update(lead_id, lambda l: dict(l, opted_out=True))


# --- 4. follow-ups and 9. nudges ---
def due(settings, now: Optional[float] = None, sequence: Optional[List[Dict[str, Any]]] = None,
        nudge_after_hours: int = 48) -> List[Dict[str, Any]]:
    """Ask for each follow-up or nudge that is due now. Safe to run on a timer."""
    now = time.time() if now is None else now
    seq = sequence or DEFAULT_SEQUENCE
    asked = []
    for l in _leads(settings).all():
        if l.get("opted_out") or l.get("stage") in ("won", "lost") or not l.get("last_out"):
            continue
        if (l.get("last_in") or 0) > l["last_out"]:
            continue  # they answered: a person replies, not a sequence
        name = (l.get("name") or "there").split()[0]
        channel, to = _channel(l)
        if l.get("stage") == "quoted":
            if not l.get("nudged") and now - l.get("quoted_at", l["last_out"]) >= nudge_after_hours * 3600:
                text = f"Hi {name}, did the quote work for you? Happy to adjust quantities or answer questions."
                asked.append(checks.ask(settings, SOURCE, "send_message",
                                        {"lead": l["id"], "channel": channel, "to": to, "text": text, "kind": "nudge"},
                                        f"Nudge {l.get('name') or 'lead'} about the quote: {text}", risk="low",
                                        ref=f"sales:nudge:{l['id']}"))
            continue
        n = int(l.get("followups_sent", 0))
        if n >= len(seq):
            continue
        step = seq[n]
        if now - l["last_out"] >= step["after_hours"] * 3600:
            text = step["text"].format(name=name)
            asked.append(checks.ask(settings, SOURCE, "send_message",
                                    {"lead": l["id"], "channel": channel, "to": to, "text": text, "kind": "followup"},
                                    f"Follow-up {n + 1} to {l.get('name') or 'lead'}: {text}", risk="low",
                                    ref=f"sales:follow:{l['id']}:{n}"))
    return asked


# --- 5. meetings ---
def free_slots(busy: Iterable[Tuple[float, float]], start: float, days: int = 5, minutes: int = 30,
               hours: Tuple[int, int] = (10, 18), tz: timezone = IST, skip_weekends: bool = True,
               limit: int = 6) -> List[float]:
    busy = sorted(busy)
    day0 = datetime.fromtimestamp(start, tz).replace(hour=0, minute=0, second=0, microsecond=0)
    out: List[float] = []
    for d in range(days + 1):
        day = day0 + timedelta(days=d)
        if skip_weekends and day.weekday() >= 5:
            continue
        t = day.replace(hour=hours[0]).timestamp()
        end = day.replace(hour=hours[1]).timestamp()
        while t + minutes * 60 <= end and len(out) < limit:
            slot_end = t + minutes * 60
            if t >= start and not any(b0 < slot_end and b1 > t for b0, b1 in busy):
                out.append(t)
            t += minutes * 60
    return out


def ask_booking(settings, lead_id: Any, slot: float, minutes: int = 30, tz: timezone = IST) -> Dict[str, Any]:
    l = _leads(settings).get(lead_id)
    if not l:
        raise SalesError(f"no lead #{lead_id}")
    when = datetime.fromtimestamp(slot, tz).strftime("%a %d %b, %I:%M %p").replace(" 0", " ")
    return checks.ask(settings, SOURCE, "book_meeting", {"lead": l["id"], "start": slot, "minutes": minutes},
                      f"Book a {minutes}-minute call with {l.get('name') or 'the lead'} on {when}", risk="medium",
                      ref=f"sales:meet:{l['id']}:{int(slot)}")


# --- 6. quotes ---
def make_quote(items: List[Dict[str, Any]], seller_state: str, buyer_state: str, number: str,
               customer: str = "", gst_rate: float = 12.0, valid_days: int = 7) -> Dict[str, Any]:
    """Amounts in paise. Same state: CGST + SGST, each half the rate; other state: IGST."""
    if not items:
        raise SalesError("a quote needs at least one item")
    lines, sub = [], 0
    for it in items:
        qty, price = int(it["qty"]), int(round(float(it["price"]) * 100))
        if qty <= 0 or price < 0:
            raise SalesError("quantity must be positive and price can't be negative")
        rate = float(it.get("gst_rate", gst_rate))
        amt = qty * price
        lines.append({"item": str(it["item"]), "qty": qty, "price": price, "amount": amt, "gst_rate": rate})
        sub += amt
    same = seller_state.strip().upper() == buyer_state.strip().upper()
    tax: Dict[str, int] = {}
    for ln in lines:
        t = int(round(ln["amount"] * ln["gst_rate"] / 100))
        if same:
            tax["cgst"] = tax.get("cgst", 0) + t // 2
            tax["sgst"] = tax.get("sgst", 0) + t - t // 2
        else:
            tax["igst"] = tax.get("igst", 0) + t
    total = sub + sum(tax.values())
    return {"number": number, "customer": customer, "lines": lines, "subtotal": sub, "tax": tax,
            "total": total, "valid_days": valid_days, "intra_state": same}


def rupees(paise: int) -> str:
    r, p = divmod(int(paise), 100)
    s = str(r)
    if len(s) > 3:  # Indian grouping: 1,23,456
        head, tail = s[:-3], s[-3:]
        head = ",".join(re.findall(r"\d{1,2}", head[::-1]))[::-1] if len(head) > 2 else head
        s = head + "," + tail
    return f"₹{s}.{p:02d}"


def quote_text(q: Dict[str, Any]) -> str:
    rows = [f"Quote {q['number']}" + (f" for {q['customer']}" if q["customer"] else "")]
    rows += [f"{ln['item']}: {ln['qty']} x {rupees(ln['price'])} = {rupees(ln['amount'])}" for ln in q["lines"]]
    rows.append(f"Subtotal {rupees(q['subtotal'])}")
    rows += [f"{k.upper()} {rupees(v)}" for k, v in q["tax"].items()]
    rows.append(f"Total {rupees(q['total'])}, valid for {q['valid_days']} days")
    return "\n".join(rows)


def ask_send_quote(settings, lead_id: Any, q: Dict[str, Any]) -> Dict[str, Any]:
    l = _leads(settings).get(lead_id)
    if not l:
        raise SalesError(f"no lead #{lead_id}")
    channel, to = _channel(l)
    return checks.ask(settings, SOURCE, "send_message", {"lead": l["id"], "channel": channel, "to": to,
                                                         "text": quote_text(q), "kind": "quote", "quote": q},
                      f"Send quote {q['number']} ({rupees(q['total'])}) to {l.get('name') or 'the lead'}",
                      risk="medium", ref=f"sales:quote:{q['number']}")


# --- 7. CRM cleanup ---
def _name_key(name: str) -> str:
    words = sorted(w for w in re.sub(r"[^a-z ]", "", (name or "").lower()).split() if len(w) > 1)
    return " ".join(words)


def duplicates(contacts: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    """Groups of contacts that are one person: same phone, same email, or same name and company."""
    parent = list(range(len(contacts)))

    def find(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    seen: Dict[str, int] = {}
    for i, c in enumerate(contacts):
        keys = []
        ph, em = phone_e164(c.get("phone")), email_norm(c.get("email"))
        if ph:
            keys.append("p:" + ph)
        if em:
            keys.append("e:" + em)
        nk = _name_key(c.get("name", ""))
        if nk and c.get("company"):
            keys.append("n:" + nk + "|" + _name_key(c["company"]))
        for k in keys:
            if k in seen:
                parent[find(i)] = find(seen[k])
            else:
                seen[k] = i
    groups: Dict[int, List[int]] = {}
    for i in range(len(contacts)):
        groups.setdefault(find(i), []).append(i)
    out = []
    for members in groups.values():
        if len(members) < 2:
            continue
        rows = [contacts[i] for i in members]
        keep = max(rows, key=lambda c: (sum(1 for v in c.values() if v), str(c.get("updated_at", ""))))
        merged = dict(keep)
        for r in rows:
            for k, v in r.items():
                if v and not merged.get(k):
                    merged[k] = v
        out.append({"keep": keep.get("id"), "merge": [r.get("id") for r in rows if r is not keep], "result": merged})
    return out


def ask_merges(settings, groups: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
    return [checks.ask(settings, SOURCE, "crm_merge", g,
                       f"Merge {len(g['merge'])} duplicate(s) into {g['result'].get('name') or g['keep']}",
                       risk="medium", ref=f"sales:merge:{g['keep']}:{','.join(map(str, g['merge']))}")
            for g in groups]


# --- 8. call summaries ---
def summarize_call(settings, brain, transcript: str, lead_id: Any = None) -> Dict[str, Any]:
    text = " ".join((transcript or "").split())
    if len(text) < 20:
        raise SalesError("the transcript is too short to sum up")
    out = brain.chat_json([
        {"role": "system", "content": "Sum up a sales call for a busy owner. Reply only with JSON {\"summary\": "
         "2 sentences, \"next_steps\": [short items, who does what], \"follow_up_on\": YYYY-MM-DD or null, "
         "\"buying_signal\": high|medium|low}. Don't invent prices or dates that weren't said."},
        {"role": "user", "content": text[:12000]}], tier="hard", purpose="call summary", max_tokens=400)
    res = {"summary": str(out.get("summary", ""))[:600],
           "next_steps": [str(s)[:200] for s in (out.get("next_steps") or [])][:8],
           "follow_up_on": out.get("follow_up_on") if re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(out.get("follow_up_on"))) else None,
           "buying_signal": out.get("buying_signal") if out.get("buying_signal") in ("high", "medium", "low") else "medium"}
    if lead_id is not None:
        _leads(settings).update(lead_id, lambda l: dict(l, calls=(l.get("calls") or []) + [res]))
    return res


# --- 10. referrals ---
def referral_report(settings) -> List[Dict[str, Any]]:
    by: Dict[str, Dict[str, Any]] = {}
    for l in _leads(settings).all():
        code = (l.get("referral") or "").strip().upper()
        if not code:
            continue
        r = by.setdefault(code, {"code": code, "leads": 0, "won": 0, "lost": 0, "open": 0})
        r["leads"] += 1
        stage = l.get("stage")
        r["won" if stage == "won" else "lost" if stage == "lost" else "open"] += 1
    for r in by.values():
        r["win_rate"] = round(r["won"] / r["leads"], 2) if r["leads"] else 0.0
    return sorted(by.values(), key=lambda r: (-r["won"], -r["leads"], r["code"]))


def leads(settings, band_: Optional[str] = None) -> List[Dict[str, Any]]:
    items = _leads(settings).all()
    return [l for l in items if band_ is None or l.get("band") == band_]


def summary(settings) -> Dict[str, Any]:
    items = _leads(settings).all()
    return {"leads": len(items), "hot": sum(1 for l in items if l.get("band") == "hot"),
            "by_stage": {s: sum(1 for l in items if l.get("stage") == s) for s in STAGES},
            "waiting": sum(1 for c in checks.listing(settings, checks.PENDING) if c["source"] == SOURCE),
            "referrals": referral_report(settings)}
