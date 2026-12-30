"""Voice notes: turn a customer's spoken WhatsApp message into text.

Any speech-to-text service with the OpenAI-style /audio/transcriptions
endpoint works (a Whisper NIM, a self-hosted Whisper server, and others):

  OFFICE_ASR_URL    the full endpoint, https only
  OFFICE_ASR_MODEL  the model name it expects (default whisper-large-v3)
  OFFICE_ASR_KEY    its key (falls back to NVIDIA_API_KEY)

Without OFFICE_ASR_URL, voice notes go to a person, as before. This is for
voice notes, not live phone calls.
"""
from __future__ import annotations

import json
import os
import uuid
import urllib.error
import urllib.request
from typing import Callable, Dict, Optional

MAX_AUDIO = 25_000_000


class Transcriber:
    def __init__(self, url: str, key: str = "", model: str = "whisper-large-v3",
                 transport: Optional[Callable[[str, Dict[str, str], bytes], Dict]] = None):
        if not url.startswith("https://"):
            raise ValueError("OFFICE_ASR_URL must be an https:// address")
        self.url, self.key, self.model, self.transport = url, key, model, transport

    def __call__(self, audio: bytes, filename: str = "voice.ogg", language: str = "") -> str:
        if not audio or len(audio) > MAX_AUDIO:
            raise ValueError("the voice note is empty or too long")
        boundary = uuid.uuid4().hex
        parts = [(b"model", self.model.encode())] + ([(b"language", language.encode())] if language else [])
        body = b""
        for name, value in parts:
            body += (f"--{boundary}\r\nContent-Disposition: form-data; name=\"{name.decode()}\"\r\n\r\n").encode()
            body += value + b"\r\n"
        body += (f"--{boundary}\r\nContent-Disposition: form-data; name=\"file\"; filename=\"{filename}\"\r\n"
                 "Content-Type: audio/ogg\r\n\r\n").encode() + audio + f"\r\n--{boundary}--\r\n".encode()
        headers = {"Content-Type": f"multipart/form-data; boundary={boundary}"}
        if self.key:
            headers["Authorization"] = f"Bearer {self.key}"
        if self.transport:
            out = self.transport(self.url, headers, body)
        else:
            req = urllib.request.Request(self.url, data=body, headers=headers, method="POST")
            try:
                with urllib.request.urlopen(req, timeout=120) as resp:
                    out = json.loads(resp.read().decode())
            except urllib.error.HTTPError as exc:
                raise RuntimeError(f"speech-to-text answered {exc.code}")
        text = str((out or {}).get("text", "")).strip()
        if not text:
            raise RuntimeError("speech-to-text heard nothing")
        return text


class Speaker:
    """Text to speech through any OpenAI-style /audio/speech endpoint, as OGG/Opus
    (what WhatsApp plays as a voice message). OFFICE_TTS_URL, OFFICE_TTS_MODEL,
    OFFICE_TTS_VOICE, OFFICE_TTS_KEY. Off unless OFFICE_TTS_URL is set."""

    def __init__(self, url: str, key: str = "", model: str = "tts-1", voice: str = "alloy",
                 transport: Optional[Callable[[str, Dict[str, str], Dict], bytes]] = None):
        if not url.startswith("https://"):
            raise ValueError("OFFICE_TTS_URL must be an https:// address")
        self.url, self.key, self.model, self.voice, self.transport = url, key, model, voice, transport

    def __call__(self, text: str) -> bytes:
        text = " ".join(str(text).split())[:1000]
        if not text:
            raise ValueError("nothing to say")
        body = {"model": self.model, "input": text, "voice": self.voice, "response_format": "opus"}
        headers = {"Content-Type": "application/json"}
        if self.key:
            headers["Authorization"] = f"Bearer {self.key}"
        if self.transport:
            audio = self.transport(self.url, headers, body)
        else:
            req = urllib.request.Request(self.url, data=json.dumps(body).encode(), headers=headers, method="POST")
            try:
                with urllib.request.urlopen(req, timeout=60) as resp:
                    audio = resp.read(MAX_AUDIO)
            except urllib.error.HTTPError as exc:
                raise RuntimeError(f"text-to-speech answered {exc.code}")
        if not audio:
            raise RuntimeError("text-to-speech sent no audio")
        return audio


def speaker_from_env(env: Optional[Dict[str, str]] = None) -> Optional[Speaker]:
    e = dict(os.environ if env is None else env)
    if not e.get("OFFICE_TTS_URL"):
        return None
    return Speaker(e["OFFICE_TTS_URL"], e.get("OFFICE_TTS_KEY") or e.get("NVIDIA_API_KEY", ""),
                   e.get("OFFICE_TTS_MODEL", "tts-1"), e.get("OFFICE_TTS_VOICE", "alloy"))


def from_env(env: Optional[Dict[str, str]] = None) -> Optional[Transcriber]:
    e = dict(os.environ if env is None else env)
    if not e.get("OFFICE_ASR_URL"):
        return None
    return Transcriber(e["OFFICE_ASR_URL"], e.get("OFFICE_ASR_KEY") or e.get("NVIDIA_API_KEY", ""),
                       e.get("OFFICE_ASR_MODEL", "whisper-large-v3"))
