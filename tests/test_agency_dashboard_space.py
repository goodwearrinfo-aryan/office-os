from office_os.agency import checks, releases, space


def test_space_functions_decide_with_words(office):
    c = checks.ask(office, "whatsapp", "whatsapp.send", {}, "Reply to Priya: hi", risk="low")
    assert space.check_rows(office)[0][:2] == [c["id"], "Reply to Priya: hi"]
    assert space.decide_check(office, c["id"], True, "", "hf:aryan").startswith("Not done")
    assert space.decide_check(office, c["id"], True, "yes send", "hf:aryan") == f"Check #{c['id']} is approved."
    assert space.check_rows(office) == [] and space.check_rows(office, True)[0][5] == "yes send"
    r = releases.register(office, "whatsapp", "abcdef123")
    assert space.release_rows(office)[0][3] == "built"
    assert "Not done" in space.decide_release(office, r["id"], True, "ship", "hf:aryan")
    assert "ours adds" in space.gaps_text("accounting") and "0 of" in space.brain_text(office)


def test_space_state_dir(tmp_path):
    s = space.settings_for_space({"HOME": str(tmp_path), "OFFICE_OS_STATE": str(tmp_path / "st")})
    assert str(s.state) == str(tmp_path / "st")


def test_space_tabs_read_everything(office, tmp_path):
    from office_os.agency.brain import ScriptedBrain
    from office_os.agency.pipelines import EXAMPLES, Runner, Tool
    assert space.whatsapp_summary(office)["customers"] == 0
    bank, books = tmp_path / "b.csv", tmp_path / "k.csv"
    bank.write_text("Date,Narration,Amount\n01/12/2026,UPI from A,500\n02/12/2026,SMS CHARGES,-17.70\n")
    books.write_text("Date,Particulars,Amount\n01/12/2026,A receipt,500\n")
    out = space.reconcile_files(office, str(bank), str(books), ask=True)
    assert out["summary"]["matched"] == 1 and len(out["checks"]) == 1
    Runner(office, ScriptedBrain([{"value": 1, "why": "x"}]), {"crm_note": Tool(lambda a, c: 1),
           "send_message": Tool(lambda a, c: 1, writes=True)}).start(EXAMPLES["lead-followup"],
                                                                      {"lead": {"name": "M", "phone": "9"}})
    assert space.run_rows(office)[0][1:3] == ["lead-followup", "done"]
    assert space.browser_rows(office) == []
    log = office.state / "browser" / "actions.jsonl"
    log.parent.mkdir(parents=True)
    log.write_text('{"ts": "12:00", "action": "open", "target": "example.com", "status": "ok"}\nbad\n')
    assert space.browser_rows(office) == [["12:00", "open", "example.com", "ok"]]


def test_space_checks_pipeline_text():
    import json
    from office_os.agency.pipelines import EXAMPLES
    out = space.check_pipeline(json.dumps(EXAMPLES["lead-followup"]))
    assert out.startswith("Ready") and "crm_note" in out and "send_message" not in out
    bad = {"name": "x", "steps": [{"id": "t", "type": "branch"}]}
    assert space.check_pipeline(json.dumps(bad)).startswith("Not ready")
    assert space.check_pipeline("nope").startswith("That isn't JSON")


def test_space_aging_and_reports(office, tmp_path):
    f = tmp_path / "open.csv"
    f.write_text("party,invoice,due date,amount,paid\nMyntra,INV-1,2020-01-01,100,0\n")
    out = space.aging_file(office, str(f), ask=True)
    assert out["totals"]["90+"] == 100 and len(out["checks"]) == 1
    g = tmp_path / "ledger.csv"
    g.write_text("account,type,debit,credit\nSales,income,,100\nBank,asset,100,\n")
    assert space.reports_file(str(g))["profit_and_loss"]["profit"] == 100


def test_space_runs_the_models(office):
    from office_os.agency import orchestra
    assert "can't start" in space.run_models(office, env={})
    assert space.plan_jobs(office).startswith("Queued")
    env = {"NVIDIA_API_KEY": "k" * 12, "OFFICE_NIM_DAILY_CALLS": "50"}
    out = space.run_models(office, n=2, env=env,
                           transport=lambda u, h, b: {"choices": [{"message": {"content": "1. Plan step"}}]})
    assert out.startswith("Ran 2 job(s).")
    assert space.activity_rows(office)[0][4] == "done" and space.job_rows(office)
    assert "working on" in space.models_now(office) or "waiting" in space.models_now(office)
