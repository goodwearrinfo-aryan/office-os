import pytest

from office_os.agency import checks, sales
from office_os.agency.brain import BrainError, ScriptedBrain

NOW = 1_798_000_000.0
H = 3600


def test_capture_merges_channels_into_one_lead(office):
    a = sales.capture(office, "website", {"name": "Meena Rao", "phone": "098100 12345", "email": "Meena@Rao.in",
                                          "message": "Need a quote for 200 pcs sports bras, urgent", "ref": "pk10"},
                      now=NOW, business="Good Wearr")
    b = sales.capture(office, "whatsapp", {"from": "919810012345", "text": "Hi, any update?"}, now=NOW + 60)
    c = sales.capture(office, "instagram", {"sender_id": "1789", "username": "fitgirl", "text": "price?"}, now=NOW)
    assert b["id"] == a["id"] and b["merged"] and b["sources"] == ["website", "whatsapp"]
    assert a["phone"] == "+919810012345" and a["email"] == "meena@rao.in"
    assert c["id"] != a["id"] and c["instagram_id"] == "1789"
    assert len(sales.leads(office)) == 2
    with pytest.raises(sales.SalesError):
        sales.capture(office, "website", {"name": "No contact"})


def test_lead_scoring_rules_and_brain(office):
    hot = sales.score({"phone": "+91x", "email": "buyer@gym.in", "message": "bulk order 300 pcs, price please"})
    cold = sales.score({"email": "a@gmail.com", "message": "just looking, student project"})
    assert hot["band"] == "hot" and cold["band"] == "cold" and hot["scored_by"] == "rules"
    mixed = sales.score({"phone": "+91x", "message": "price for 20 pieces"}, ScriptedBrain([{"value": 9, "why": "ready"}]))
    assert mixed["scored_by"] == "rules+nim" and 4 <= mixed["score"] <= 9
    down = sales.score({"phone": "+91x", "message": "price"}, ScriptedBrain([BrainError("cap")]))
    assert down["scored_by"] == "rules"


def test_instant_first_reply_waits_for_yes(office):
    brain = ScriptedBrain([{"value": 8, "why": "bulk"}, {"text": "Hi Meena! Happy to quote 200 pieces."}])
    lead = sales.capture(office, "website", {"name": "Meena", "phone": "9810012345", "message": "quote for 200 pcs"},
                         now=NOW, brain=brain, business="Good Wearr")
    [c] = [c for c in checks.listing(office, "pending") if c["source"] == "sales"]
    assert c["args"]["kind"] == "first_reply" and c["args"]["to"] == "+919810012345"
    assert c["args"]["text"] == "Hi Meena! Happy to quote 200 pieces." and lead["stage"] == "new"


def test_followups_stop_when_lead_answers(office):
    lead = sales.capture(office, "website", {"name": "Ravi", "email": "ravi@shop.in", "message": "price list"}, now=NOW)
    assert sales.due(office, now=NOW + 30 * H) == []  # nothing sent yet, nothing to follow up
    sales.mark_sent(office, lead["id"], "first_reply", now=NOW)
    [f1] = sales.due(office, now=NOW + 25 * H)
    assert f1["args"]["kind"] == "followup" and f1["args"]["channel"] == "email" and "Ravi" in f1["args"]["text"]
    assert sales.due(office, now=NOW + 26 * H)[0]["id"] == f1["id"]  # same check, not a new one
    sales.mark_sent(office, lead["id"], "followup", now=NOW + 26 * H)
    sales.capture(office, "website", {"email": "ravi@shop.in", "message": "yes send it"}, now=NOW + 40 * H)
    assert sales.due(office, now=NOW + 200 * H) == []  # he answered: a person takes over


def test_opt_out_and_closed_leads_get_nothing(office):
    a = sales.capture(office, "website", {"email": "a@b.in", "message": "hi"}, now=NOW)
    b = sales.capture(office, "website", {"email": "c@d.in", "message": "hi"}, now=NOW)
    for l in (a, b):
        sales.mark_sent(office, l["id"], "first_reply", now=NOW)
    sales.opt_out(office, a["id"])
    sales.set_stage(office, b["id"], "lost")
    assert sales.due(office, now=NOW + 100 * H) == []


def test_meeting_slots_skip_busy_and_weekends(office):
    from datetime import datetime
    start = datetime(2026, 12, 24, 10, 0, tzinfo=sales.IST).timestamp()  # a Thursday
    busy = [(start, start + 2 * H)]
    slots = sales.free_slots(busy, start, days=3, minutes=60, limit=20)
    assert slots[0] == start + 2 * H
    assert all(datetime.fromtimestamp(s, sales.IST).weekday() < 5 for s in slots)
    lead = sales.capture(office, "website", {"email": "a@b.in", "message": "call me"}, now=NOW)
    c = sales.ask_booking(office, lead["id"], slots[0], 60)
    assert c["status"] == "pending" and "Thu 24 Dec, 12:00 PM" in c["summary"]


def test_quote_gst_split_and_send_waits(office):
    items = [{"item": "Sports bra", "qty": 200, "price": 349}, {"item": "Shorts", "qty": 50, "price": 499.5, "gst_rate": 5}]
    same = sales.make_quote(items, "UP", "up", "Q-101", "Meena")
    other = sales.make_quote(items, "UP", "MH", "Q-102")
    assert same["subtotal"] == 200 * 34900 + 50 * 49950
    assert set(same["tax"]) == {"cgst", "sgst"} and set(other["tax"]) == {"igst"}
    assert sum(same["tax"].values()) == other["tax"]["igst"] == 837600 + 124875
    assert "Total ₹1,04,399.75" in sales.quote_text(same)
    lead = sales.capture(office, "website", {"email": "m@r.in", "message": "quote"}, now=NOW)
    c = sales.ask_send_quote(office, lead["id"], same)
    assert c["args"]["kind"] == "quote" and c["risk"] == "medium"


def test_crm_dedupe_proposes_merges(office):
    contacts = [{"id": 1, "name": "Meena Rao", "phone": "+91 98100 12345", "email": ""},
                {"id": 2, "name": "meena rao", "phone": "", "email": "MEENA@rao.in", "company": "Rao Fit"},
                {"id": 3, "name": "M Rao", "phone": "9810012345", "email": "meena@rao.in"},
                {"id": 4, "name": "Ravi", "phone": "9811111111"}]
    [g] = sales.duplicates(contacts)
    assert sorted([g["keep"]] + g["merge"]) == [1, 2, 3]
    assert g["result"]["company"] == "Rao Fit"
    [c] = sales.ask_merges(office, [g])
    assert c["action"] == "crm_merge" and c["status"] == "pending"


def test_call_summary_by_hard_model(office):
    brain = ScriptedBrain([{"summary": "Wants 200 bras in black.", "next_steps": ["Aryan sends quote"],
                            "follow_up_on": "2026-12-28", "buying_signal": "high"}])
    lead = sales.capture(office, "website", {"email": "m@r.in", "message": "hi"}, now=NOW)
    out = sales.summarize_call(office, brain, "Customer: I need two hundred black bras by January. Me: sure.", lead["id"])
    assert out["buying_signal"] == "high" and brain.calls[0]["tier"] == "hard"
    assert sales.leads(office)[0]["calls"][0]["next_steps"] == ["Aryan sends quote"]
    with pytest.raises(sales.SalesError):
        sales.summarize_call(office, brain, "hi")


def test_quiet_quote_gets_one_nudge(office):
    lead = sales.capture(office, "website", {"email": "m@r.in", "message": "quote"}, now=NOW)
    sales.mark_sent(office, lead["id"], "quote", now=NOW)
    assert sales.due(office, now=NOW + 10 * H) == []
    [n] = sales.due(office, now=NOW + 49 * H)
    assert n["args"]["kind"] == "nudge"
    sales.mark_sent(office, lead["id"], "nudge", now=NOW + 50 * H)
    assert sales.due(office, now=NOW + 300 * H) == []


def test_referral_report_counts_wins(office):
    for i, stage in enumerate(["won", "lost", "new"]):
        l = sales.capture(office, "website", {"email": f"x{i}@y.in", "message": "hi", "ref": "pk10"}, now=NOW)
        sales.set_stage(office, l["id"], stage)
    sales.capture(office, "website", {"email": "z@y.in", "message": "hi", "ref": "GYM5"}, now=NOW)
    rep = sales.referral_report(office)
    assert rep[0] == {"code": "PK10", "leads": 3, "won": 1, "lost": 1, "open": 1, "win_rate": 0.33}
    assert sales.summary(office)["leads"] == 4
