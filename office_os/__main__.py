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
  python3 -m office_os mcp [--scopes read,submit,approve | --read-only]
                                              MCP server on stdio
  python3 -m office_os mcp-config [--http]    how to connect an MCP client
  python3 -m office_os token add NAME --scopes read,submit [--expires-days N] [--owner EMAIL]
  python3 -m office_os token list | revoke NAME
  python3 -m office_os role set user|group WHO ROLE    viewer, operator, approver, admin
  python3 -m office_os role list | remove user|group WHO
  python3 -m office_os audit export [--format csv] [--since T] [--until T] [--out FILE]
  python3 -m office_os audit verify             check the log's hash chain
  python3 -m office_os backup --out DIR         tokens, roles and audit log as a .tar.gz
  python3 -m office_os restore FILE             put a backup back (keeps the old files)
  python3 -m office_os tenant add ID --tree DIR [--name N]   a customer, kept apart
  python3 -m office_os tenant list | remove ID
  python3 -m office_os --tenant ID <command>  any command, for one tenant
  python3 -m office_os approvals              pending Duet requests
  python3 -m office_os audit [--tool T]       who called what, newest first
Add --json to any read command for raw JSON.
"""
from __future__ import annotations

import argparse
import dataclasses
import json
import os
import sys
from datetime import datetime
from pathlib import Path
from typing import Any, List, Optional

from . import (api, audit, auth, backup, bridge, config, digest, doctor, identity, mcp_server,
               metrics, notify, service, status, tenants)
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


def _mcp_config(http: bool, port: int) -> str:
    repo = str(Path(__file__).resolve().parents[1])
    py = sys.executable
    if http:
        return "\n".join([
            "Claude Code, over HTTP (office_os serve must be running):",
            f"  claude mcp add --transport http office-os http://127.0.0.1:{port}/mcp \\",
            "    --header \"Authorization: Bearer $(cat ~/.office-os/claude-code.token)\"",
            "",
            "Make that token first (pick the scopes you want it to have):",
            "  python3 -m office_os token add claude-code --scopes read,submit "
            "> ~/.office-os/claude-code.token",
        ])
    desktop = {"mcpServers": {"office-os": {
        "command": py, "args": ["-m", "office_os", "mcp"],
        "env": {"PYTHONPATH": repo}}}}
    return "\n".join([
        "Claude Code, on this Mac (stdio, nothing listens on a port):",
        f"  claude mcp add office-os --env PYTHONPATH={repo} -- {py} -m office_os mcp",
        "",
        "Claude Desktop: add this to claude_desktop_config.json:",
        json.dumps(desktop, indent=2),
        "",
        "Add --scopes read,submit,approve after `mcp` to let that client approve Duet requests.",
    ])


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="office_os", description="Office OS")
    ap.add_argument("--tenant", default=os.environ.get("OFFICE_OS_TENANT") or None,
                    help="work on this tenant's office (see `tenant list`)")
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
    p.add_argument("--scopes", help="comma list of read, submit, approve (default read,submit; "
                                    "or $OFFICE_OS_MCP_SCOPES)")
    p = sub.add_parser("mcp-config"); p.add_argument("--http", action="store_true")
    p.add_argument("--port", type=int, default=4748)
    p = sub.add_parser("token"); tsub = p.add_subparsers(dest="token_cmd", required=True)
    t = tsub.add_parser("add"); t.add_argument("name")
    t.add_argument("--scopes", default="read,submit")
    t.add_argument("--expires-days", type=float, help="the token stops working after N days")
    t.add_argument("--owner", help="who the token is for (an email), shown in the audit log")
    tsub.add_parser("list")
    t = tsub.add_parser("revoke"); t.add_argument("name")
    p = sub.add_parser("approvals"); p.add_argument("--json", action="store_true")
    p = sub.add_parser("notify", help="desktop notices for new things that need you")
    p.add_argument("--every", type=float, help="keep checking every N seconds (30 or more)")
    p.add_argument("--print", action="store_true", help="print notices instead of showing them")
    p.add_argument("--dry-run", action="store_true", help="list what's new without showing or marking it")
    p = sub.add_parser("notify-plist", help="LaunchAgent plist that runs notify on a timer")
    p.add_argument("--every", type=int, default=300); p.add_argument("--python")
    p = sub.add_parser("metrics", help="the /metrics numbers, in Prometheus text format")
    p = sub.add_parser("audit"); p.add_argument("--tool"); p.add_argument("--limit", type=int, default=30)
    p.add_argument("--json", action="store_true")
    p.add_argument("audit_cmd", nargs="?", choices=["list", "export", "verify"], default="list")
    p.add_argument("--format", default="jsonl", choices=["jsonl", "csv"])
    p.add_argument("--since", help="Unix seconds or ISO 8601 (UTC if no zone)")
    p.add_argument("--until", help="Unix seconds or ISO 8601 (UTC if no zone)")
    p.add_argument("--who", help="only this caller (token name or sso:email)")
    p.add_argument("--out", help="write here instead of stdout")
    p = sub.add_parser("backup", help="tokens, roles and the audit log as a .tar.gz")
    p.add_argument("--out", required=True)
    p = sub.add_parser("restore", help="put a backup made by `backup` back")
    p.add_argument("archive")
    p = sub.add_parser("role", help="who may do what, for people signed in through SSO")
    rsub = p.add_subparsers(dest="role_cmd", required=True)
    r = rsub.add_parser("set"); r.add_argument("kind", choices=["user", "group"])
    r.add_argument("who"); r.add_argument("role", choices=list(identity.ROLE_ORDER))
    r = rsub.add_parser("remove"); r.add_argument("kind", choices=["user", "group"]); r.add_argument("who")
    r = rsub.add_parser("list"); r.add_argument("--json", action="store_true")

    p = sub.add_parser("tenant", help="customers served by this Office OS, each kept apart")
    tsub2 = p.add_subparsers(dest="tenant_cmd", required=True)
    t = tsub2.add_parser("add"); t.add_argument("id"); t.add_argument("--tree", required=True,
                                                                      help="the tenant's office folder")
    t.add_argument("--name", default="")
    for key in tenants.PATH_KEYS:
        t.add_argument("--" + key.replace("_", "-"), dest=key)
    t = tsub2.add_parser("list"); t.add_argument("--json", action="store_true")
    t = tsub2.add_parser("remove"); t.add_argument("id")

    args = ap.parse_args(argv)
    try:
        settings = config.load()
    except ValueError as exc:
        print(f"office-os: {exc}", file=sys.stderr)
        return 2

    if args.cmd == "tenant":
        return _tenant_cmd(settings, args)
    if args.tenant:
        if args.cmd == "serve":
            print("office-os: serve answers every tenant at /t/<id>/; leave out --tenant",
                  file=sys.stderr)
            return 2
        try:
            tenant_settings = tenants.settings_for(settings, tenants.check_id(args.tenant))
        except tenants.TenantError as exc:
            print(f"office-os: {exc}", file=sys.stderr)
            return 2
        if tenant_settings is None:
            print(f"office-os: no tenant {args.tenant}", file=sys.stderr)
            return 2
        settings = tenant_settings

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
            raw = args.scopes or os.environ.get("OFFICE_OS_MCP_SCOPES")
            scopes = auth.parse_scopes(raw) if raw and not args.read_only else None
            mcp_server.serve(settings, read_only=args.read_only, scopes=scopes)
            return 0
        if args.cmd == "notify":
            send = notify.print_sender if args.print else None
            if args.every:
                notify.loop(settings, args.every, send)
                return 0
            fresh = notify.run_once(settings, send, dry_run=args.dry_run)
            if args.dry_run:
                for i in fresh:
                    print(f"{i['title']}: {i['text']}")
            if not fresh:
                print("Nothing new needs you.")
            return 0
        if args.cmd == "notify-plist":
            print(service.render_notify(args.every, args.python), end="")
            return 0
        if args.cmd == "metrics":
            print(metrics.render(settings), end="")
            return 0
        if args.cmd == "mcp-config":
            print(_mcp_config(args.http, args.port))
            return 0
        if args.cmd == "token":
            if args.token_cmd == "add":
                token = auth.add_token(settings, args.name, args.scopes,
                                       expires_days=args.expires_days, owner=args.owner)
                granted = next(t["scopes"] for t in auth.list_tokens(settings) if t["name"] == args.name)
                print(token)
                print(f"\nSaved {args.name} with scopes {', '.join(granted)}. This is the only "
                      "time the token is shown; only its hash is kept in "
                      f"{settings.tokens_file}.", file=sys.stderr)
                return 0
            if args.token_cmd == "list":
                rows = auth.list_tokens(settings)
                for r in rows:
                    ends = f", ends {_when(r['expires_at'])}" if r.get("expires_at") else ""
                    owner = f", for {r['owner']}" if r.get("owner") else ""
                    print(f"{r['name']:20s} {','.join(r['scopes']):28s} made "
                          f"{_when(r['created_at'])}{ends}{owner}")
                if settings.token:
                    print(f"{'owner-token':20s} {'read,submit':22s} from OFFICE_OS_TOKEN")
                if not rows and not settings.token:
                    print("No tokens. Make one with: python3 -m office_os token add NAME")
                return 0
            if args.token_cmd == "revoke":
                if auth.revoke_token(settings, args.name):
                    print(f"Revoked {args.name}. Its sessions end on their next call.")
                    return 0
                print(f"No token named {args.name}.", file=sys.stderr)
                return 1
        if args.cmd == "approvals":
            rows = status.reader(settings).pending_approvals()
            if args.json:
                _print(rows)
            else:
                for a in rows:
                    print(f"#{a['id']:<4} {a['kind']:10s} {a['summary']}  "
                          f"(from {a['requested_by'] or '?'}, {_when(a['created_at'])})")
                if not rows:
                    print("No requests waiting.")
            return 0
        if args.cmd == "backup":
            result = backup.backup(settings, Path(args.out))
            print(f"Wrote {result['path']} ({len(result['files'])} files).")
            return 0
        if args.cmd == "restore":
            result = backup.restore(settings, Path(args.archive))
            print(f"Restored {', '.join(result['restored']) or 'nothing'} into {result['into']}.")
            return 0
        if args.cmd == "role":
            if args.role_cmd == "set":
                identity.set_role(settings, args.kind, args.who, args.role)
                print(f"{args.kind} {args.who} is now {args.role}: "
                      + ", ".join(sorted(identity.ROLE_SCOPES[args.role])))
                return 0
            if args.role_cmd == "remove":
                if identity.remove_role(settings, args.kind, args.who):
                    print(f"Removed {args.kind} {args.who}.")
                    return 0
                print(f"No {args.kind} {args.who}.", file=sys.stderr)
                return 1
            rows = identity.list_roles(settings)
            if args.json:
                _print(rows)
            else:
                for r in rows:
                    print(f"{r['kind']:6s} {r['who']:40s} {r['role']}")
                if not rows:
                    print("No roles yet. Add one with: python3 -m office_os role set user EMAIL admin")
            return 0
        if args.cmd == "audit" and args.audit_cmd == "export":
            text = audit.export(settings, args.format, since=api._parse_time(args.since),
                                until=api._parse_time(args.until), tool=args.tool, who=args.who)
            audit.record(settings, "local", "cli", "audit_export",
                         {"format": args.format, "since": args.since, "until": args.until}, True)
            if args.out:
                Path(args.out).write_text(text)
                print(f"Wrote {args.out}.", file=sys.stderr)
            else:
                sys.stdout.write(text)
            return 0
        if args.cmd == "audit" and args.audit_cmd == "verify":
            result = audit.verify(settings)
            if args.json:
                _print(result)
            elif result["ok"]:
                print(f"Audit log intact: {result['chained']} chained entries"
                      + (f", {result['legacy']} from before the chain" if result["legacy"] else "")
                      + (f". {result['note']}" if result.get("note") else "") + ".")
            else:
                print(f"Audit log BROKEN at entry {result['broken_at']}: {result['reason']}.")
            return 0 if result["ok"] else 1
        if args.cmd == "audit":
            rows = audit.recent(settings, args.limit, args.tool)
            if args.json:
                _print(rows)
            else:
                for r in rows:
                    mark = "ok " if r.get("ok") else "ERR"
                    print(f"{_when(r.get('ts'))}  {mark} {r.get('who', '?'):14s} "
                          f"{r.get('via', '?'):5s} {r.get('tool')}"
                          + (f"  ({r['error']})" if r.get("error") else ""))
                if not rows:
                    print("Nothing logged yet.")
            return 0
    except (BrainUnavailable, bridge.BridgeError, api.ConfigError, auth.AuthError,
            identity.IdentityError, backup.BackupError, ValueError) as exc:
        print(f"office-os: {exc}", file=sys.stderr)
        return 2
    return 1


def _tenant_cmd(base, args) -> int:
    try:
        if args.tenant_cmd == "add":
            paths = {k: getattr(args, k) for k in tenants.PATH_KEYS}
            entry = tenants.add(base, args.id, args.tree, args.name, **paths)
            audit.record(base, "local", "cli", "tenant_add", {"id": entry["id"],
                                                              "office_tree": entry["office_tree"]}, True)
            print(f"added tenant {entry['id']}: {entry['office_tree']}")
            print(f"  give it people:  office-os --tenant {entry['id']} role set group GROUP admin")
            print(f"  open it at:      /t/{entry['id']}/")
            return 0
        if args.tenant_cmd == "remove":
            gone = tenants.remove(base, args.id)
            if gone:
                audit.record(base, "local", "cli", "tenant_remove", {"id": args.id}, True)
            print(f"removed tenant {args.id} (its state folder is kept)" if gone
                  else f"no tenant {args.id}")
            return 0 if gone else 1
        rows = tenants.list_all(base)
        if args.json:
            _print(rows)
        else:
            for r in rows:
                print(f"{r['id']:20s} {r['name']:24s} {r['office_tree']}")
            if not rows:
                print("No tenants. Office OS serves one office.")
        return 0
    except tenants.TenantError as exc:
        print(f"office-os: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
