import time

from office_os.agency import checks
from office_os.agency.brain import ScriptedBrain
from office_os.agency.voice import Transcriber, from_env
from office_os.agency.whatsapp import AgentConfig, WhatsAppAgent

CUSTOMER = "919876543210"


def voice_payload(msg_id="wamid.v1"):
    return {"entry": [{"changes": [{"value": {
        "contacts": [{"wa_id": CUSTOMER, "profile": {"name": "Priya"}}],
        "messages": [{"id": msg_id, "from": CUSTOMER, "timestamp": str(int(time.time())), "type": "audio",
                      "audio": {"id": "media-123", "mime_type": "audio/ogg"}}]}}]}]}


class Sender:
    def __init__(self):
        self.sent = []

    def __call__(self, to, text):
        self.sent.append(text)
        return {"messages": [{"id": "m"}]}

    def media(self, media_id):
        assert media_id == "media-123"
        return b"OggS-fake-audio"


def test_voice_note_understood_and_booking_waits(office):
    heard = []
    transcribe = Transcriber("https://asr.example/v1/audio/transcriptions", "k",
                             transport=lambda u, h, b: heard.append((h, b)) or {"text": "Book two for Saturday at 7"})
    booked = []
    plan = {"intent": "booking", "reply": "Done, see you Saturday at 7!", "action": "reply", "confidence": 0.9,
            "booking": {"date": "Saturday", "time": "7 PM", "people": 2}}
    brain = ScriptedBrain([plan])
    s = Sender()
    a = WhatsAppAgent(office, brain, s, AgentConfig(transcribe=transcribe,
                                                    booking=lambda d: booked.append(d) or {"ref": "B1"}))
    out = a.handle(voice_payload())[0]
    assert out["action"] == "booking" and out["voice"]
    assert "Book two for Saturday" in brain.calls[0]["messages"][1]["content"]
    assert heard[0][0]["Authorization"] == "Bearer k" and b"OggS-fake-audio" in heard[0][1]
    # the confirmation can't go out before the booking is done
    checks.decide(office, out["check"], True, "yes", "aryan")
    assert a.carry_out(out["check"])["status"] == "failed" and s.sent == []
    checks.decide(office, out["booking_check"], True, "yes book them", "aryan")
    assert a.carry_out(out["booking_check"])["status"] == "done"
    assert booked[0]["date"] == "Saturday" and booked[0]["people"] == "2"


def test_voice_note_without_speech_to_text_goes_to_person(office):
    a = WhatsAppAgent(office, ScriptedBrain([]), Sender(), AgentConfig())
    out = a.handle(voice_payload("wamid.v2"))[0]
    assert out["action"] == "handoff"


def test_transcriber_config():
    assert from_env({}) is None
    t = from_env({"OFFICE_ASR_URL": "https://x/v1/audio/transcriptions", "NVIDIA_API_KEY": "nv"})
    assert t.key == "nv" and t.model == "whisper-large-v3"
    import pytest
    with pytest.raises(ValueError):
        Transcriber("http://plain")


class SpeakingSender(Sender):
    def __init__(self):
        super().__init__()
        self.audios = []

    def audio(self, to, ogg):
        self.audios.append((to, ogg))
        return {"messages": [{"id": "a1"}]}


def test_voice_reply_speaks_the_approved_words(office):
    from office_os.agency.voice import Speaker, speaker_from_env
    said = []
    speak = Speaker("https://tts.example/v1/audio/speech", "k",
                    transport=lambda u, h, b: said.append(b) or b"OggS-reply")
    transcribe = Transcriber("https://asr.example/v1/audio/transcriptions", transport=lambda u, h, b: {"text": "hours?"})
    s = SpeakingSender()
    plan = {"intent": "hours", "reply": "We're open 10 to 7.", "action": "reply", "confidence": 0.9}
    a = WhatsAppAgent(office, ScriptedBrain([plan]), s, AgentConfig(transcribe=transcribe, speak=speak))
    out = a.handle(voice_payload("wamid.v9"))[0]
    c = checks.get(office, out["check"])
    assert c["args"]["speak"] and "by voice" in c["summary"] and s.audios == []  # nothing before the yes
    checks.decide(office, c["id"], True, "yes", "aryan")
    assert a.carry_out(c["id"])["status"] == "done"
    assert s.audios == [(CUSTOMER, b"OggS-reply")] and said[0]["input"] == "We're open 10 to 7."
    assert said[0]["response_format"] == "opus" and s.sent == []
    assert speaker_from_env({}) is None


def test_voice_reply_falls_back_to_text(office):
    from office_os.agency.voice import Speaker

    def broken(u, h, b):
        raise RuntimeError("tts down")
    transcribe = Transcriber("https://asr.example/v1/audio/transcriptions", transport=lambda u, h, b: {"text": "hi"})
    s = SpeakingSender()
    plan = {"intent": "hi", "reply": "Hello!", "action": "reply", "confidence": 0.9}
    a = WhatsAppAgent(office, ScriptedBrain([plan]), s,
                      AgentConfig(transcribe=transcribe, speak=Speaker("https://tts.example/s", transport=broken)))
    n = a.handle(voice_payload("wamid.v10"))[0]["check"]
    checks.decide(office, n, True, "yes", "aryan")
    a.carry_out(n)
    assert s.sent == ["Hello!"] and s.audios == []


def test_cloud_sender_uploads_audio():
    from office_os.agency.whatsapp import CloudAPISender
    calls = []

    def transport(url, headers, body):
        calls.append((url, headers, body))
        return {"id": "media-9"} if url.endswith("/media") else {"messages": [{"id": "m"}]}
    CloudAPISender("123", "tok", transport=transport).audio("91", b"OggS")
    assert calls[0][0].endswith("/123/media") and b"OggS" in calls[0][2]
    assert calls[1][2]["type"] == "audio" and calls[1][2]["audio"] == {"id": "media-9"}
