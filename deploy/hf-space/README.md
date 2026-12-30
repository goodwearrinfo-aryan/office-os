---
title: Office
emoji: ✅
colorFrom: gray
colorTo: green
sdk: gradio
app_file: app.py
pinned: false
---

Office in one place: approvals, the WhatsApp agent, accounting, agent
pipelines and the browser log, plus releases and how each
piece compares with the agencies. Keep this Space **private** so only you can
open it.

Files: copy `app.py`, `requirements.txt` and this README into the Space.
On free CPU hardware the disk is wiped when the Space restarts. To keep
decisions for free, add two Space secrets: `OFFICE_STATE_REPO` (a dataset
name such as `you/office-os-state`; the app makes it private if it doesn't
exist) and `HF_TOKEN` (a token that can write to it). The app restores from
it at start and saves after every decision and once a minute when something
changed. "Test brain" makes one short Nemotron call against the daily cap. Keys (NVIDIA_API_KEY and the WhatsApp,
Telegram and Slack secrets) go in the Space's secrets, never in these files.
