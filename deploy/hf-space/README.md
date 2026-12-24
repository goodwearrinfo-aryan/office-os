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
On free CPU hardware the disk is wiped when the Space restarts; add
persistent storage (it mounts at /data, which the app uses on its own) if
decisions must survive restarts. Keys (NVIDIA_API_KEY and the WhatsApp,
Telegram and Slack secrets) go in the Space's secrets, never in these files.
