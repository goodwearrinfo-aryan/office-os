"""Command line for Office OS.

  python3 -m office_os status                 health, as text
  python3 -m office_os needs-you              approvals, failed and stuck tasks
  python3 -m office_os tasks [--status S] [--limit N]
  python3 -m office_os brain "Title" [--body B] [--category C]
  python3 -m office_os mini "prompt" [--type T] [--priority P]
  python3 -m office_os result <id>            a mini worker answer
  python3 -m office_os search "text"          find brain tasks
  python3 -m office_os digest [--out FILE]    markdown snapshot of the office
  python3 -m office_os doctor                 setup checks
  python3 -m office_os service-plist          launchd plist (see deploy/install.sh)
  python3 -m office_os serve [--port N]       HTTP API + dashboard
  python3 -m office_os mcp [--read-only]      MCP server on stdio
Add --json to any read command for raw JSON.
"""
from __future__ import annotations

import argparse
import dataclasses
import json
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, List, Optional

from . import api, bridge, config, digest, doctor, mcp_server, service, status
from .brain import STATUSES, BrainUnavailable


def _print(value: Any, as_json: bool = True) -> None:
    print(json.dumps(value, indent=2, default=str))


def _when(ts: Optional[float]) -> str:
    return datetime.fromtimestamp(ts).strftime("%d %b %H:%M") if ts else "-"


def _status_text(h: dict) -> str:
    lines = [f"Office OS {h['version']}: {'all checks pass' if h['ok'] else 'needs attention'}"]
    for c in h["checks"]:
        mark = "ok " if c["ok"] else "!! "
        lines.append(f"  {mark}{c['name']}" + (f"  ({c['reason']})" if c.get("reason") else ""))
    if h.get("brain"):
        t = h["brain"]["tasks"]
        lines.append("  tasks: " + ", ".join(f"{k.lower()} {v}" for k, v in t.items()))
    if h.get("duet"):
        lines.append(f"  approvals waiting: {h['duet']['pending_approvals']}")
    if h.get("mini"):
        m = h["mini"]
        lines.append(f"  mini worker: {'paused' if m['paused'] else 'running'}, "
                     f"{m['waiting']} waiting, {m['answered']} answered")
    return "\n".join(lines)


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="office_os", description="Office OS")
    sub = ap.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("status"); p.add_argument("--json", action="store_true")
    p = sub.add_parser("needs-you"); p.add_argument("--json", action="store_true")
    p = sub.add_parser("tasks")
    p.add_argument("--status", choices=STATUSES); p.add_argument("--limit", type=int, default=20)
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("brain")
    p.add_argument("title"); p.add_argument("--body", default="")
    p.add_argument("--category", default="general")
    p = sub.add_parser("mini")
    p.add_argument("prompt"); p.add_argument("--type", default="analysis")
    p.add_argument("--priority", type=int, default=3)
    p.add_argument("--repeat", choices=bridge.REPEATS); p.add_argument("--chain")
    p = sub.add_parser("result"); p.add_argument("id")
    p = sub.add_parser("search"); p.add_argument("text")
    p.add_argument("--limit", type=int, default=20); p.add_argument("--json", action="store_true")
    p = sub.add_parser("digest"); p.add_argument("--hours", type=float, default=24)
    p.add_argument("--out", help="write the digest to this file instead of printing it")
    p = sub.add_parser("doctor"); p.add_argument("--no-port", action="store_true")
    p.add_argument("--json", action="store_true")
    p = sub.add_parser("service-plist"); p.add_argument("--port", type=int, default=4748)
    p.add_argument("--python"); p.add_argument("--token-file")
    p = sub.add_parser("serve"); p.add_argument("--port", type=int); p.add_argument("--host")
    p = sub.add_parser("mcp"); p.add_argument("--read-only", action="store_true")

    args = ap.parse_args(argv)
    try:
        settings = config.load()
    except ValueError as exc:
        print(f"office-os: {exc}", file=sys.stderr)
        return 2

    try:
        if args.cmd == "status":
            h = status.health(settings)
            print(json.dumps(h, indent=2, default=str) if args.json else _status_text(h))
            return 0 if h["ok"] else 1
        if args.cmd == "needs-you":
            n = status.needs_you(settings)
            if args.json:
                _print(n, True)
            else:
                for a in n["approvals"]:
                    print(f"approval #{a['id']}  {a['summary']}  (from {a['requested_by'] or '?'})")
                for t in n["failed_last_24h"]:
                    print(f"failed    {t['task_id']}  {t['title']}")
                for t in n["stuck"]:
                    print(f"stuck     {t['task_id']}  {t['title']}  since {_when(t['updated_at'])}")
                if not any(n.values()):
                    print("Nothing needs you.")
            return 0
        if args.cmd == "tasks":
            rows = status.reader(settings).tasks(args.status, args.limit)
            if args.json:
                _print(rows, True)
            else:
                for t in rows:
                    print(f"{t['status']:11s} {_when(t['updated_at'])}  {t['task_id']:16s} {t['title']}")
            return 0
        if args.cmd == "brain":
            _print(bridge.submit_brain_task(settings, args.title, args.body, args.category), True)
            return 0
        if args.cmd == "mini":
            _print(bridge.submit_mini_task(settings, args.prompt, args.type, args.priority,
                                           args.repeat, args.chain), True)
            return 0
        if args.cmd == "result":
            _print(bridge.mini_result(settings, args.id), True)
            return 0
        if args.cmd == "search":
            rows = status.reader(settings).search_tasks(args.text, args.limit)
            if args.json:
                _print(rows)
            else:
                for t in rows:
                    print(f"{t['status']:11s} {_when(t['updated_at'])}  {t['task_id']:16s} {t['title']}")
                if not rows:
                    print("No tasks match.")
            return 0
        if args.cmd == "digest":
            text = digest.build(settings, args.hours)
            if args.out:
                bridge._atomic_write(Path(args.out).expanduser(), text)
                print(f"wrote {args.out}")
            else:
                print(text, end="")
            return 0
        if args.cmd == "doctor":
            report = doctor.run(settings, check_port=not args.no_port)
            print(json.dumps(report, indent=2) if args.json else doctor.text(report))
            return 0 if report["ok"] else 1
        if args.cmd == "service-plist":
            print(service.render(args.port, args.python, token_file=args.token_file), end="")
            return 0
        if args.cmd == "serve":
            changes = {}
            if args.port is not None:
                changes["port"] = args.port
            if args.host:
                changes["host"] = args.host
            api.serve(dataclasses.replace(settings, **changes))
            return 0
        if args.cmd == "mcp":
            mcp_server.serve(settings, read_only=args.read_only)
            return 0
    except (BrainUnavailable, bridge.BridgeError, api.ConfigError, ValueError) as exc:
        print(f"office-os: {exc}", file=sys.stderr)
        return 2
    return 1


if __name__ == "__main__":
    sys.exit(main())
