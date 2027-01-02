"""python3 -m office_os.agency <command>

  checks [--status pending]          what waits on a person
  decide ID approve|decline --said "your words"
  releases                           every release and where it stands
  verify PIECE [--repo DIR]          run PIECE's tests, score it, record a release
  release-decide ID approve|decline --said "your words" [--override]
  reconcile BANK.csv BOOKS.csv [--ask]   match a bank statement to the books
  gst INVOICES.csv                   check GST invoices
  whatsapp-webhook [--port 4790]     run the WhatsApp webhook (needs its env vars)
  approvers [--port 4791]            Telegram and Slack approvals (needs their env vars)
  notify                             tell Telegram, Slack and email about new checks;
                                     with email set up, also read the owner's answers
  n8n-check [--no-brain]             look over n8n (N8N_URL, N8N_API_KEY) and back it up
  n8n-backup [--keep 30]             save every workflow
  n8n-diff [OLD NEW]                 what changed between two backups (default: the last two)
  n8n-security COMPOSE [--env .env]  review a compose file (and n8n's own audit if reachable)
  n8n-setup DIR --version 1.x.y [--domain D]   write a compose file and .env for a new n8n
  n8n-inventory                      a plain runbook of every workflow
  n8n-upgrade COMPOSE [--to 1.x.y]   ask to upgrade when a newer n8n is out
  n8n-restore BACKUP WORKFLOW_ID     ask to put a workflow back from a backup
  n8n-run                            carry out the n8n checks you approved
  migrate FILE [--out DIR] [--ask]   Make blueprint or Zapier export to n8n workflows
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import re
import subprocess
import sys
import tempfile
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import List, Optional

from .. import config
from . import accounting, checks, comparison, releases


def _print(v) -> None:
    print(json.dumps(v, indent=2, default=str))


def run_tests(repo: Path, piece: str):
    files = sorted(str(f) for f in (repo / "tests").glob(f"test_agency_{piece}*.py"))
    if not files:
        raise SystemExit(f"no tests for {piece} in {repo / 'tests'}")
    with tempfile.TemporaryDirectory() as tmp:
        report = Path(tmp) / "junit.xml"
        proc = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider",
                               *files, f"--junitxml={report}"], cwd=str(repo),
                              capture_output=True, text=True)
        passed, failed = [], []
        if report.is_file():
            for case in ET.parse(report).getroot().iter("testcase"):
                bad = any(child.tag in ("failure", "error") for child in case)
                skipped = any(child.tag == "skipped" for child in case)
                if skipped:
                    continue
                (failed if bad else passed).append(case.get("name", "").split("[")[0])
    if not passed and not failed:
        failed = ["pytest didn't run: " + (proc.stdout + proc.stderr).strip()[-200:]]
    return passed, failed


def _csv_env(name: str) -> List[str]:
    return [x.strip() for x in os.environ.get(name, "").split(",") if x.strip()]


def _channels(s, approvers):
    return approvers.channels_from_env(s)


def main(argv: Optional[List[str]] = None) -> int:
    ap = argparse.ArgumentParser(prog="office_os.agency")
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("checks"); p.add_argument("--status")
    p = sub.add_parser("decide"); p.add_argument("id"); p.add_argument("verb", choices=["approve", "decline"])
    p.add_argument("--said", required=True)
    sub.add_parser("releases")
    p = sub.add_parser("verify"); p.add_argument("piece", choices=releases.PIECES)
    p.add_argument("--repo", default=str(Path(__file__).resolve().parents[2]))
    p = sub.add_parser("release-decide"); p.add_argument("id")
    p.add_argument("verb", choices=["approve", "decline"]); p.add_argument("--said", required=True)
    p.add_argument("--override", action="store_true")
    p = sub.add_parser("reconcile"); p.add_argument("bank"); p.add_argument("books")
    p.add_argument("--window", type=int, default=3); p.add_argument("--ask", action="store_true")
    p = sub.add_parser("gst"); p.add_argument("invoices")
    sub.add_parser("accounting-run")
    p = sub.add_parser("whatsapp-webhook"); p.add_argument("--port", type=int, default=4790)
    p.add_argument("--host", default="127.0.0.1")
    p = sub.add_parser("approvers"); p.add_argument("--port", type=int, default=4791)
    p.add_argument("--host", default="127.0.0.1")
    sub.add_parser("notify")
    p = sub.add_parser("build-rates", help="how many build jobs passed, and how many on the first try")
    p.add_argument("--hours", type=float, default=0, help="only jobs that finished in the last N hours")
    p = sub.add_parser("calls-webhook", help="answer phone calls from Twilio (needs its env vars)")
    p.add_argument("--port", type=int, default=4792); p.add_argument("--host", default="127.0.0.1")
    p = sub.add_parser("compare-all", help="score every piece and re-read the agencies' pages")
    p.add_argument("--repo", default=str(Path(__file__).resolve().parents[2]))
    p.add_argument("--no-web", action="store_true")
    p = sub.add_parser("n8n-check"); p.add_argument("--no-brain", action="store_true")
    p.add_argument("--hours", type=int, default=24)
    p = sub.add_parser("n8n-backup"); p.add_argument("--keep", type=int, default=30)
    p = sub.add_parser("n8n-diff"); p.add_argument("old", nargs="?"); p.add_argument("new", nargs="?")
    p = sub.add_parser("n8n-security"); p.add_argument("compose"); p.add_argument("--env", default="")
    p = sub.add_parser("n8n-setup"); p.add_argument("dir"); p.add_argument("--version", required=True)
    p.add_argument("--domain", default="localhost"); p.add_argument("--tz", default="Asia/Kolkata")
    sub.add_parser("n8n-inventory")
    p = sub.add_parser("n8n-upgrade"); p.add_argument("compose"); p.add_argument("--to", default="")
    p = sub.add_parser("n8n-restore"); p.add_argument("backup"); p.add_argument("workflow_id")
    sub.add_parser("n8n-run")
    p = sub.add_parser("migrate"); p.add_argument("file"); p.add_argument("--out", default="")
    p.add_argument("--ask", action="store_true"); p.add_argument("--suggest", action="store_true")
    args = ap.parse_args(argv)
    s = config.load()
    who = os.environ.get("USER", "owner") + "@cli"
    try:
        if args.cmd == "build-rates":
            import time as _time
            from . import orchestra, smart
            since = _time.time() - args.hours * 3600 if args.hours else 0.0
            _print(smart.pass_rates(orchestra._jobs(s).all(), since=since))
        elif args.cmd == "checks":
            _print(checks.listing(s, args.status))
        elif args.cmd == "decide":
            _print(checks.decide(s, args.id, args.verb == "approve", args.said, who))
        elif args.cmd == "releases":
            _print(releases.listing(s))
        elif args.cmd == "verify":
            repo = Path(args.repo)
            commit = subprocess.run(["git", "rev-parse", "HEAD"], cwd=str(repo), capture_output=True,
                                    text=True).stdout.strip() or "unknown"
            passed, failed = run_tests(repo, args.piece)
            comp = comparison.score(args.piece, passed)
            r = releases.register(s, args.piece, commit)
            tests = {"passed": len(passed), "failed": len(failed), "failures": failed[:20]}
            try:
                _print(releases.verify(s, r["id"], tests, comp))
            except releases.ReleaseError as exc:
                print(f"not verified: {exc}", file=sys.stderr)
                _print({"release": r["id"], "tests": tests, "comparison": comp})
                return 1
        elif args.cmd == "release-decide":
            _print(releases.decide(s, args.id, args.verb == "approve", args.said, who, args.override))
        elif args.cmd == "reconcile":
            from . import bankfile
            bank = bankfile.lines_from(args.bank)
            books = accounting.read_lines(Path(args.books).read_text(), "books")
            out = accounting.reconcile(bank, books, args.window)
            if args.ask:
                out["checks"] = [c["id"] for c in accounting.ask_to_post(s, out)]
            _print(out)
        elif args.cmd == "gst":
            with open(args.invoices, newline="") as fh:
                _print(accounting.check_invoices(csv.DictReader(fh)))
        elif args.cmd == "accounting-run":
            from .accounting_runner import carry_out
            _print(carry_out(s))
        elif args.cmd == "whatsapp-webhook":
            from .brain import Brain
            from .whatsapp import AgentConfig, CloudAPISender, WhatsAppAgent, serve_webhook
            owners = frozenset(n.strip() for n in os.environ.get("WHATSAPP_OWNER_NUMBERS", "").split(",") if n.strip())
            notes_file = os.environ.get("WHATSAPP_NOTES_FILE", "")
            notes = Path(notes_file).read_text() if notes_file else ""
            sender = CloudAPISender(os.environ.get("WHATSAPP_PHONE_NUMBER_ID", ""),
                                    os.environ.get("WHATSAPP_TOKEN", ""))
            from . import orders, voice
            agent = WhatsAppAgent(s, Brain(s), sender, AgentConfig(
                business=os.environ.get("WHATSAPP_BUSINESS_NAME", "our business"),
                knowledge=notes, owner_numbers=owners, transcribe=voice.from_env(), speak=voice.speaker_from_env(),
                followup_template=os.environ.get("WHATSAPP_FOLLOWUP_TEMPLATE", ""),
                catalog=orders.load_catalog(s)))
            server = serve_webhook(agent, args.host, args.port)
            print(f"WhatsApp webhook on http://{args.host}:{args.port}/ (put it behind HTTPS)")
            server.serve_forever()
        elif args.cmd == "calls-webhook":
            from .brain import Brain
            from .calls import CallAgent, CallConfig, serve
            notes_file = os.environ.get("WHATSAPP_NOTES_FILE", "")
            agent = CallAgent(s, Brain(s), CallConfig(
                business=os.environ.get("WHATSAPP_BUSINESS_NAME", "our business"),
                knowledge=Path(notes_file).read_text() if notes_file else "",
                handoff_number=os.environ.get("OFFICE_CALLS_HANDOFF_NUMBER", ""),
                voice=os.environ.get("OFFICE_CALLS_VOICE", "")))
            server = serve(agent, args.host, args.port)
            print(f"phone webhook on http://{args.host}:{args.port}/voice (put it behind HTTPS)")
            server.serve_forever()
        elif args.cmd == "compare-all":
            from . import watch
            passed: List[str] = []
            failed: List[str] = []
            for piece in comparison.THEIRS:
                p_ok, p_bad = run_tests(Path(args.repo), piece)
                passed += p_ok
                failed += p_bad
            page = watch.summary(watch.scores(passed), [] if args.no_web else watch.check(s))
            if failed:
                page += f"\n{len(failed)} test(s) failed: {', '.join(failed[:10])}\n"
            print(page)
            return 1 if failed else 0
        elif args.cmd in ("approvers", "notify"):
            from . import approvers
            chans = _channels(s, approvers)
            if args.cmd == "notify":
                _print(approvers.run_due(s, chans))
            else:
                from http.server import ThreadingHTTPServer
                server = ThreadingHTTPServer((args.host, args.port),
                                             approvers.make_handler(chans.get("telegram"), chans.get("slack")))
                print(f"approvals on http://{args.host}:{args.port}/telegram and /slack (put it behind HTTPS)")
                server.serve_forever()
        elif args.cmd.startswith("n8n-") or args.cmd == "migrate":
            return _n8n(s, args)
    except (checks.CheckError, releases.ReleaseError, accounting.AccountingError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


def _n8n(s, args) -> int:
    from . import migrate, n8n
    from .brain import Brain
    try:
        if args.cmd == "n8n-security":
            audit = None
            if os.environ.get("N8N_URL"):
                try:
                    audit = n8n.client_from_env().audit()
                except n8n.N8nError as exc:
                    print(f"n8n's own audit skipped: {exc}", file=sys.stderr)
            env_text = Path(args.env).read_text() if args.env else ""
            _print(n8n.security_review(Path(args.compose).read_text(), env_text, audit))
        elif args.cmd == "n8n-setup":
            _print({"wrote": n8n.setup(Path(args.dir), args.version, args.domain, args.tz)})
        elif args.cmd == "n8n-diff":
            names = [args.old, args.new] if args.old and args.new else n8n.backups(s)[-2:]
            if len(names) < 2:
                raise n8n.N8nError("need two backups to compare")
            root = n8n.backup_root(s)
            _print(n8n.diff(*[Path(x) if os.sep in x else root / x for x in names]))
        elif args.cmd == "n8n-upgrade":
            latest = args.to or n8n.latest_release()
            c = n8n.ask_upgrade(s, Path(args.compose), latest)
            _print(c or n8n.upgrade_plan(Path(args.compose).read_text(), latest))
        elif args.cmd == "n8n-restore":
            root = n8n.backup_root(s)
            folder = Path(args.backup) if os.sep in args.backup else root / args.backup
            _print(n8n.ask_restore(s, folder, args.workflow_id))
        elif args.cmd == "migrate":
            data = json.loads(Path(args.file).read_text())
            out = []
            for wf, rep in migrate.convert(data):
                if args.suggest:
                    migrate.suggest(Brain(s), wf, rep)
                item = {"report": rep}
                if args.out:
                    dest = Path(args.out)
                    dest.mkdir(parents=True, exist_ok=True)
                    path = dest / (re.sub(r"[^\w\-]+", "-", wf["name"]).strip("-")[:60] + ".json")
                    path.write_text(json.dumps(wf, indent=1))
                    item["file"] = str(path)
                if args.ask:
                    item["check"] = migrate.ask_import(s, wf, rep)["id"]
                out.append(item)
            _print(out)
        else:
            client = n8n.client_from_env()
            if args.cmd == "n8n-check":
                brain = None if args.no_brain or not os.environ.get("NVIDIA_API_KEY") else Brain(s)
                rep = n8n.check(s, client, brain, window_hours=args.hours)
                rep["backup"] = n8n.backup(s, client)
                _print(rep)
            elif args.cmd == "n8n-backup":
                _print(n8n.backup(s, client, keep=args.keep))
            elif args.cmd == "n8n-inventory":
                full = [w if w.get("nodes") is not None else client.workflow(w["id"]) for w in client.workflows()]
                print(n8n.inventory(full))
            elif args.cmd == "n8n-run":
                _print(n8n.run_approved(s, client))
    except (n8n.N8nError, migrate.MigrateError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
