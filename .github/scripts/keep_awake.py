"""Wake a private Hugging Face Space and call its run_jobs endpoint.

Reads HF_TOKEN and SPACE_ID from the environment. Prints counts only; the
token is never printed. Standard library only.
"""
from __future__ import annotations

import json
import os
import sys
import time
import urllib.error
import urllib.request

API = "https://huggingface.co/api/spaces/"


def call(url: str, token: str, body=None, method: str = "GET", timeout: int = 60):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method, headers={
        "Authorization": f"Bearer {token}", "Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        return resp.status, resp.read().decode()


def space_host(space_id: str) -> str:
    owner, name = space_id.split("/", 1)
    return f"https://{owner.lower()}-{name.lower().replace('_', '-').replace('.', '-')}.hf.space"


def main() -> int:
    token, space = os.environ.get("HF_TOKEN", ""), os.environ.get("SPACE_ID", "")
    if not token or "/" not in space:
        print("HF_TOKEN or SPACE_ID isn't set")
        return 0
    _, raw = call(API + space + "/runtime", token)
    stage = json.loads(raw).get("stage", "?")
    print(f"Space stage: {stage}")
    if stage in ("SLEEPING", "PAUSED", "STOPPED"):
        if stage == "PAUSED":
            print("The Space is paused by its owner; leaving it alone.")
            return 0
        call(API + space + "/restart", token, body={}, method="POST")
        for _ in range(30):
            time.sleep(10)
            stage = json.loads(call(API + space + "/runtime", token)[1]).get("stage", "?")
            if stage == "RUNNING":
                break
        print(f"Space stage now: {stage}")
    if stage != "RUNNING":
        return 0
    host = space_host(space)
    try:
        _, raw = call(f"{host}/gradio_api/call/run_jobs", token, body={"data": []}, method="POST")
        event = json.loads(raw)["event_id"]
        _, stream = call(f"{host}/gradio_api/call/run_jobs/{event}", token, timeout=120)
    except (urllib.error.URLError, KeyError, ValueError) as exc:
        print(f"Couldn't run the Space's jobs: {type(exc).__name__}")
        return 1
    result = [ln[5:].strip() for ln in stream.splitlines() if ln.startswith("data:")]
    print("Jobs:", result[-1] if result else "no answer")
    return 0


if __name__ == "__main__":
    sys.exit(main())
