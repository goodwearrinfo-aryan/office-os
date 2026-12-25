import re

from office_os.agency import checks
from office_os.agency.brain import BrainError, ScriptedBrain
from office_os.agency.calls import CallAgent, CallConfig, twilio_signature, verify_twilio

CALLER = "+919876543210"


def agent(office, answers, **cfg):
    return CallAgent(office, ScriptedBrain(answers),
                     CallConfig(business="Good Wearr", knowledge="Open 10 to 7. Fittings by appointment.", **cfg))


def test_phone_call_takes_a_booking_and_asks_a_person(office):
    a = agent(office, [{"reply": "Saturday at 11 works.", "action": "continue",
                        "booking": {"date": "Saturday", "time": "11 AM", "people": 1, "service": "fitting"}},
                       {"reply": "Thanks for calling!", "action": "end"}])
    hello = a.answer({"CallSid": "CA1", "From": CALLER})
    assert "<Gather input=\"speech\"" in hello and "Good Wearr" in hello
    xml = a.turn({"CallSid": "CA1", "From": CALLER, "SpeechResult": "Can I book a fitting Saturday at 11?"})
    assert "A person from our team will confirm" in xml and "<Gather" in xml
    b = [c for c in checks.listing(office) if c["action"] == "booking.request"][0]
    assert b["status"] == "pending" and b["args"]["date"] == "Saturday" and CALLER not in b["summary"]
    assert "Good Wearr" in a.brain.calls[0]["messages"][0]["content"]
    assert "Can I book" in a.brain.calls[0]["messages"][1]["content"]
    end = a.turn({"CallSid": "CA1", "From": CALLER, "SpeechResult": "That's all"})
    assert "<Hangup/>" in end and "Goodbye" in end


def test_unknown_questions_go_to_a_person(office):
    a = agent(office, [{"reply": "Let me check.", "action": "handoff"}], handoff_number="+919811100000")
    xml = a.turn({"CallSid": "CA2", "From": CALLER, "SpeechResult": "Do you ship to Dubai?"})
    assert "<Dial>+919811100000</Dial>" in xml
    b = agent(office, [BrainError("NIM answered 503", 503)])
    xml = b.turn({"CallSid": "CA3", "From": CALLER, "SpeechResult": "hello"})
    assert "call you back" in xml and any(c["action"] == "call.back" for c in checks.listing(office))


def test_long_calls_end_politely_and_silence_is_asked_again(office):
    a = agent(office, [{"reply": "Sure.", "action": "continue"}] * 20)
    assert "say that again" in a.turn({"CallSid": "CA4", "From": CALLER, "SpeechResult": ""})
    for i in range(9):
        xml = a.turn({"CallSid": "CA4", "From": CALLER, "SpeechResult": f"question {i}"})
    assert "<Hangup/>" in xml and "call you back" in xml


def test_spoken_text_is_escaped():
    a = CallAgent.__new__(CallAgent)
    a.cfg = CallConfig()
    assert "&lt;Dial&gt;" in a._say("<Dial>123</Dial>")


def test_twilio_signature():
    params = {"CallSid": "CA1", "From": CALLER, "SpeechResult": "hi"}
    sig = twilio_signature("tok", "https://office.example/voice/turn", params)
    assert re.fullmatch(r"[A-Za-z0-9+/=]{28}", sig)
    assert verify_twilio("tok", "https://office.example/voice/turn", params, sig)
    assert not verify_twilio("tok", "https://office.example/voice/turn", dict(params, From="+1"), sig)
    assert not verify_twilio("", "u", params, sig)
