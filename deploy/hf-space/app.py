"""Office approvals on a Hugging Face Space (Gradio).

Keep the Space private: then only you, signed in to Hugging Face, can open it.
Nothing here sends, pays or deploys; it records your yes or no, in your words.
"""
import gradio as gr

from office_os.agency import releases, space
from office_os.agency.space_sync import StateSync

S = space.settings_for_space()
SYNC = StateSync(S.state)
SYNC.pull()
# Dost's chat (/dost): bring back its own data before anything opens it; see office_os/space_dost.py
from office_os import space_dost  # noqa: E402
space_dost.restore(S)
# Office's own workers: every free NIM model the key may use, working in parallel in the
# background, with an orchestrator handing out jobs by difficulty. Nothing is sent or merged.
CREW = space.start_crew(S, after=lambda _r: SYNC.push("crew"))
EDITOR = space.editor_dir()


def who(request: gr.Request) -> str:
    name = getattr(request, "username", None) if request else None
    return f"hf:{name}" if name else "hf-space"


def approvals_tab():
    show_all = gr.Checkbox(label="Show decided checks too", value=False)
    checks_tbl = gr.Dataframe(headers=space.CHECK_COLUMNS, value=space.check_rows(S), interactive=False,
                              label="Waiting on you")
    with gr.Row():
        c_id = gr.Number(label="Check #", precision=0)
        c_said = gr.Textbox(label="Your words", placeholder="yes, send it")
        c_verb = gr.Radio(["Approve", "Decline"], value="Approve", label="Decision")
        c_btn = gr.Button("Decide check", variant="primary")
    releases_tbl = gr.Dataframe(headers=space.RELEASE_COLUMNS, value=space.release_rows(S),
                                interactive=False, label="Releases")
    with gr.Row():
        r_id = gr.Number(label="Release #", precision=0)
        r_said = gr.Textbox(label="Your words", placeholder="ship it")
        r_verb = gr.Radio(["Approve", "Decline"], value="Approve", label="Decision")
        r_over = gr.Checkbox(label="Approve though it isn't ahead", value=False)
        r_btn = gr.Button("Decide release")
    with gr.Accordion("How each piece compares with the agencies", open=False):
        gr.Textbox(value="\n\n".join(space.gaps_text(p) for p in releases.PIECES),
                   lines=18, show_label=False, interactive=False)
    brain = gr.Markdown(space.brain_text(S))
    with gr.Row():
        test_btn = gr.Button("Test brain")
        test_out = gr.Markdown()
    saved = gr.Markdown(SYNC.status())
    msg = gr.Markdown()
    outs = [checks_tbl, releases_tbl, brain]
    show_all.change(refresh, [show_all], outs)
    c_btn.click(on_check, [c_id, c_said, c_verb, show_all], [msg] + outs)
    r_btn.click(on_release, [r_id, r_said, r_verb, r_over, show_all], [msg] + outs)
    test_btn.click(lambda: (space.test_brain(S), space.brain_text(S)), None, [test_out, brain])
    gr.Timer(60).tick(tick, [show_all], outs + [saved])


def refresh(show_all):
    return space.check_rows(S, show_all), space.release_rows(S), space.brain_text(S)


def on_check(n, said, verb, show_all, request: gr.Request):
    msg = space.decide_check(S, n, verb == "Approve", said, who(request))
    SYNC.push(f"check {n} {verb.lower()}")
    return (msg, *refresh(show_all))


def on_release(n, said, verb, override, show_all, request: gr.Request):
    msg = space.decide_release(S, n, verb == "Approve", said, who(request), override)
    SYNC.push(f"release {n} {verb.lower()}")
    return (msg, *refresh(show_all))


def run_jobs():
    """Called by the keep-awake workflow: run due jobs, give the models work, then save."""
    from office_os.agency import approvers
    out = approvers.run_due(S, approvers.channels_from_env(S))
    space.start_crew(S, after=lambda _r: SYNC.push("crew"))  # starts it again if the Space restarted
    space.plan_jobs(S, check_pages=True)
    models = space.run_models(S, n=3)
    pipelines = "The crew starts due pipelines." if space.crew_running() else space.run_triggers(S)
    SYNC.push("jobs")
    return {"waiting": out["waiting"], "notified": len(out["notified"]), "channels": out["channels"],
            "models": models, "pipelines": pipelines}


def run_one():
    msg = space.run_models(S, 1)
    SYNC.push("models")
    return space.models_now(S), space.activity_rows(S), space.job_rows(S), msg


def models_tick():
    msg = space.run_models(S, n=1) if space.Brain(S).key else space.models_now(S)
    if not space.crew_running():
        space.run_triggers(S)
    SYNC.push("models")
    return space.models_now(S), space.activity_rows(S), space.job_rows(S), msg


def tick(show_all):
    try:  # approved accounting steps (booking, month locks, pushes to apps) are done once, here
        from office_os.agency.accounting_runner import carry_out
        carry_out(S)
    except Exception:
        pass  # the Accounting tab's "Do approved steps" button shows any error
    SYNC.push("timer")
    return (*refresh(show_all), SYNC.status())






def _safe(fn):
    def run(*a):
        try:
            return fn(*a)
        except Exception as exc:  # shown to the owner, never a stack trace
            return {"error": str(exc)}
    return run


def accounting_more():
    from office_os.agency import accounting_tab as acct
    with gr.Accordion("Capture an invoice or bill (PDF, text or photo)", open=False):
        doc = gr.File(label="Invoice or bill", type="filepath")
        kind = gr.Radio(["bill", "invoice"], value="bill", label="It is a")
        cap = gr.JSON(label="What was read, and what needs a look")
        gr.Button("Read it").click(_safe(lambda f, k: acct.capture_file(S, f, k) if f else {"error": "add a file"}),
                                   [doc, kind], cap)
    with gr.Accordion("Receivables and payables", open=False):
        side = gr.Radio(["invoice", "bill"], value="invoice", label="Who owes")
        age = gr.JSON(label="Aging")
        gr.Button("Show aging").click(_safe(lambda k: acct.aging(S, k)), side, age)
        bank2 = gr.File(label="Bank statement (CSV or Excel) to match against open invoices and bills", type="filepath")
        m = gr.JSON(label="Matched receipts and payments (each waits on Approvals)")
        gr.Button("Match").click(_safe(lambda f: acct.match_bank(S, f) if f else {"error": "add a file"}), bank2, m)
        rem = gr.JSON(label="Reminders")
        gr.Button("Draft reminders for late customers").click(_safe(lambda: acct.draft_reminders(S)), None, rem)
    with gr.Accordion("E-way bill: prepare the upload file for a shipment", open=False):
        with gr.Row():
            ew_no = gr.Textbox(label="Invoice number in the books")
            ew_km = gr.Textbox(label="Road distance (km)")
        with gr.Row():
            ew_veh = gr.Textbox(label="Vehicle number (or leave blank and give a transporter ID)")
            ew_tid = gr.Textbox(label="Transporter ID")
        with gr.Row():
            ew_addr = gr.Textbox(label="Buyer address line")
            ew_place = gr.Textbox(label="Buyer city or town")
            ew_pin = gr.Textbox(label="Buyer PIN code")
            ew_state = gr.Textbox(label="Buyer state code (if no GSTIN)")
        ew_out = gr.JSON(label="What the portal would refuse, and how long the bill lasts")
        ew_file = gr.File(label="E-way bill JSON (upload it on the e-way bill portal yourself)")

        def _ew(n, km, v, t, a, c, p, st):
            try:
                out = acct.ewaybill_prep(S, n, km, v, t, a, c, p, st)
            except Exception as exc:  # shown to the owner, never a stack trace
                return {"error": str(exc)}, None
            return out, out.get("file")
        gr.Button("Prepare").click(_ew, [ew_no, ew_km, ew_veh, ew_tid, ew_addr, ew_place, ew_pin, ew_state],
                                   [ew_out, ew_file])
    with gr.Accordion("E-invoice: prepare the IRP file for a sales invoice", open=False):
        with gr.Row():
            ei_no = gr.Textbox(label="Invoice number in the books")
            ei_pin = gr.Textbox(label="Buyer PIN code")
        with gr.Row():
            ei_addr = gr.Textbox(label="Buyer address line")
            ei_place = gr.Textbox(label="Buyer city or town")
        ei_big = gr.Checkbox(label="Turnover is ₹10 crore or more (30-day limit applies)", value=False)
        ei_out = gr.JSON(label="What the portal would refuse, if anything")
        ei_file = gr.File(label="E-invoice JSON (upload it on the e-invoice portal yourself)")

        def _ei(n, p, a, c, big):
            try:
                out = acct.einvoice_prep(S, n, a, c, p, big)
            except Exception as exc:  # shown to the owner, never a stack trace
                return {"error": str(exc)}, None
            return out, out.get("file")
        gr.Button("Prepare").click(_ei, [ei_no, ei_pin, ei_addr, ei_place, ei_big], [ei_out, ei_file])
    with gr.Accordion("GSTR-1: prepare the month's sales return", open=False):
        with gr.Row():
            g1_month = gr.Textbox(label="Month (YYYY-MM)")
            g1_gstin = gr.Textbox(label="Your GSTIN (blank: OFFICE_GSTIN)")
        g1_reg = gr.File(label="Sales register CSV (blank: the invoices in Office's books)", type="filepath")
        g1_out = gr.JSON(label="Summary and problems to fix before filing")
        g1_file = gr.File(label="GSTR-1 draft for the GST offline tool (check it, then upload it yourself)")

        def _g1(mo, g, r):
            try:
                out = acct.gstr1_prep(S, mo, g or "", r or "")
            except Exception as exc:  # shown to the owner, never a stack trace
                return {"error": str(exc)}, None
            return out, out.get("file")
        gr.Button("Prepare").click(_g1, [g1_month, g1_gstin, g1_reg], [g1_out, g1_file])
    with gr.Accordion("GSTR-2B: check purchase GST credit before filing", open=False):
        with gr.Row():
            g2b = gr.File(label="GSTR-2B from the GST portal (JSON, or the Excel saved as CSV)", type="filepath")
            reg = gr.File(label="Purchase register CSV (blank: the bills in Office's books)", type="filepath")
        g_ask = gr.Checkbox(label="Draft follow-ups for suppliers with credit at risk (on the Approvals tab)",
                            value=False)
        g_out = gr.JSON(label="Credit that's safe, at risk or blocked, bill by bill")
        gr.Button("Match").click(_safe(lambda f, r, q: acct.gstr2b_match(S, f, r or "", q) if f
                                       else {"error": "add the GSTR-2B file"}), [g2b, reg, g_ask], g_out)
    with gr.Accordion("GSTR-3B: work out the month's tax to pay", open=False):
        with gr.Row():
            g3_month = gr.Textbox(label="Month (YYYY-MM)")
            g3_gstin = gr.Textbox(label="Your GSTIN (blank: OFFICE_GSTIN)")
        with gr.Row():
            g3_2b = gr.File(label="GSTR-2B (JSON or CSV); blank: no purchase credit", type="filepath")
            g3_sales = gr.File(label="Sales register CSV (blank: the books)", type="filepath")
            g3_buys = gr.File(label="Purchase register CSV (blank: the books)", type="filepath")
        g3_out = gr.JSON(label="GSTR-3B worksheet (check it, then file it yourself)")
        gr.Button("Work it out").click(_safe(lambda m, g, b, s2, p2: acct.gstr3b_prep(S, m, g or "", s2 or "", b or "",
                                                                                    p2 or "")),
                                       [g3_month, g3_gstin, g3_2b, g3_sales, g3_buys], g3_out)
    with gr.Accordion("TDS: what to deduct, deposit and report", open=False):
        with gr.Row():
            tds_reg = gr.File(label="Purchase and expense register CSV (blank: the books)", type="filepath")
            tds_payer = gr.Radio(["business", "individual"], value="business",
                                 label="Who pays (business: company, firm, or audited individual)")
            tds_q = gr.Textbox(label="Quarter for return lines (Q1 to Q4; blank: all)")
        tds_out = gr.JSON(label="TDS worksheet (check it with your CA; Office doesn't deposit or file)")
        gr.Button("Check TDS").click(_safe(lambda f, p, q: acct.tds_check(S, f or "", p, q or "")),
                                     [tds_reg, tds_payer, tds_q], tds_out)
    with gr.Accordion("TDS customers deducted: match Form 26AS", open=False):
        with gr.Row():
            as26 = gr.File(label="Form 26AS or AIS TDS export (CSV)", type="filepath")
            as26_fy = gr.Textbox(label="Financial year (e.g. 2026-27)")
            as26_ask = gr.Checkbox(label="Draft a note to each customer whose TDS is missing (waits on Approvals)",
                                   value=False)
        as26_out = gr.JSON(label="TDS credit by customer")
        gr.Button("Match 26AS").click(_safe(lambda f, y, a: acct.tds_credit_match(S, f, y or "", a) if f
                                            else {"error": "add the 26AS file"}), [as26, as26_fy, as26_ask], as26_out)
    with gr.Accordion("MSME suppliers: pay within 15 or 45 days", open=False):
        with gr.Row():
            ms_sup = gr.File(label="Supplier register (CSV: supplier, category, activity, udyam, agreed days)",
                             type="filepath")
            ms_day = gr.Textbox(label="As of (dd/mm/yyyy, blank: today)")
        ms_out = gr.JSON(label="Last day to pay each bill, what's late, and what to pay first (check with your CA)")
        gr.Button("Check MSME bills").click(_safe(lambda f, d: acct.msme_check(S, f or "", d or "")),
                                            [ms_sup, ms_day], ms_out)
    with gr.Accordion("Cash forecast: the next 13 weeks", open=False):
        with gr.Row():
            cf_open = gr.Textbox(label="Cash in the bank now (₹)")
            cf_floor = gr.Textbox(label="Keep at least (₹, blank: 0)")
            cf_weeks = gr.Number(label="Weeks", value=13, precision=0)
        cf_rep = gr.Textbox(label="Repeats, one a line (e.g. Salaries, -2,50,000, day 1 or Rent, -60000, every 30 days)",
                            lines=3)
        cf_out = gr.JSON(label="Week by week, from open invoices (at each customer's usual delay) and bills")
        gr.Button("Forecast cash").click(_safe(lambda o, f, w, r: acct.cash_forecast(S, o or "0", f or "", w or 13, r or "")),
                                         [cf_open, cf_floor, cf_weeks, cf_rep], cf_out)
    with gr.Accordion("Expenses", open=False):
        with gr.Row():
            emp, day, amt = gr.Textbox(label="Who"), gr.Textbox(label="Date (dd/mm/yyyy)"), gr.Textbox(label="Amount")
        cat, desc = gr.Textbox(label="Category (blank to guess)"), gr.Textbox(label="What for")
        rec = gr.File(label="Receipt", type="filepath")
        eo = gr.JSON(label="Claim")
        gr.Button("Submit claim").click(_safe(lambda *a: acct.submit_expense(S, *a)), [emp, day, amt, cat, desc, rec], eo)
    with gr.Accordion("Reports", open=False):
        name = gr.Dropdown(list(acct.REPORTS), value="profit and loss", label="Report")
        with gr.Row():
            a, b = gr.Textbox(label="From (blank: 1 April)"), gr.Textbox(label="To (blank: today)")
        ro = gr.JSON(label="Report")
        gr.Button("Run").click(_safe(lambda n, x, y: acct.report(S, n, x, y)), [name, a, b], ro)
    with gr.Accordion("Month-end close", open=False):
        month = gr.Textbox(label="Month (YYYY-MM)")
        askit = gr.Checkbox(label="Put suggested accruals and depreciation on the Approvals tab", value=False)
        co = gr.JSON(label="Checklist")
        gr.Button("Run the checklist").click(_safe(lambda mo, q: acct.month_close(S, mo, q)), [month, askit], co)
    with gr.Accordion("Connected apps (Tally, Zoho Books, QuickBooks, Xero, Odoo, ERPNext, Business Central)",
                      open=False):
        cs = gr.JSON(label="Which apps have their settings (Space secrets)")
        gr.Button("Check").click(_safe(lambda: acct.connectors_status()), None, cs)
        with gr.Row():
            app_name = gr.Dropdown(["tally", "zoho_books", "quickbooks", "xero", "odoo", "erpnext",
                                    "business_central", "webhook"], value="tally", label="App")
            vno = gr.Textbox(label="Booked voucher #")
        po = gr.JSON(label="Push request (waits on Approvals)")
        gr.Button("Ask to send it to the app").click(_safe(lambda a, v: acct.push_to_app(S, a, v)), [app_name, vno], po)
    with gr.Accordion("Approved steps", open=False):
        gr.Markdown("Approved bookings, month locks and app pushes are done once, every minute. "
                    "Approved reminders are listed for you to send; Office never sends them.")
        ro2 = gr.JSON(label="What was done")
        gr.Button("Do approved steps now").click(_safe(lambda: acct.carry_out(S)), None, ro2)
        gr.Markdown("Pushing an entry into an app always waits on the Approvals tab first.")

CSS = """
@media (max-width: 640px) { .gradio-container { padding: 6px !important; } .tab-nav button { font-size: 13px; } }
"""

with gr.Blocks(title="Office") as demo:
    gr.Markdown("# Office\nEverything in one place. Nothing runs, sends or goes live until you say yes here, "
                "in your own words.")
    with gr.Tab("Models at work"):
        now = gr.Markdown(space.models_now(S))
        with gr.Row():
            plan_btn = gr.Button("Find work for the models")
            run_btn = gr.Button("Run one job now", variant="primary")
            kimi_btn = gr.Button(f"Re-run with {space.hard_name()}")
            nim_btn = gr.Button("Check NIM's models")
        m_msg = gr.Markdown()
        crew_line = gr.Markdown(space.crew_status(S))
        act = gr.Dataframe(headers=["When", "Worker", "Model", "Job", "Status", "What it's doing"],
                           value=space.activity_rows(S), interactive=False, label="Live log")
        jobs_tbl = gr.Dataframe(headers=["#", "Kind", "Job", "Status", "Model", "What it wrote"],
                                value=space.job_rows(S), interactive=False, label="Jobs", wrap=True)
        verdict_tbl = gr.Dataframe(headers=["Repo", "PR", "Verdict", "Parts reviewed", "Why"],
                                   value=space.verdict_rows(S), interactive=False, wrap=True,
                                   label="PR verdicts from the crew's reviewers (they inform your merge; nothing merges on them)")
        m_outs = [now, act, jobs_tbl, m_msg]
        plan_btn.click(lambda: (space.models_now(S), space.activity_rows(S), space.job_rows(S),
                                space.plan_jobs(S, check_pages=True)), None, m_outs)
        run_btn.click(run_one, None, m_outs)
        kimi_btn.click(lambda: (space.models_now(S), space.activity_rows(S), space.job_rows(S),
                                space.rerun_hard(S)), None, m_outs)
        nim_btn.click(lambda: (space.models_now(S), space.activity_rows(S), space.job_rows(S),
                               space.nim_models(S)), None, m_outs)
        gr.Timer(60).tick(models_tick, None, m_outs)
        gr.Timer(15).tick(lambda: (space.crew_status(S), space.activity_rows(S), space.verdict_rows(S)), None,
                          [crew_line, act, verdict_tbl])
    with gr.Tab("Approvals"):
        approvals_tab()
    with gr.Tab("WhatsApp agent"):
        wa = gr.JSON(value=space.whatsapp_summary(S), label="Today")
        gr.Button("Refresh").click(lambda: space.whatsapp_summary(S), None, wa)
        gr.Markdown("Each reply the agent drafts waits on the Approvals tab.")
        with gr.Accordion("Orders on WhatsApp: your catalogue", open=False):
            gr.Markdown("Orders are priced from this list, never by the model. Columns: sku, name, price "
                        "(₹ before GST), gst, hsn, stock (blank for no limit), aliases (other names, split by |). "
                        "Each order waits on the Approvals tab, then becomes a sales invoice.")
            cat_file = gr.File(label="Catalogue (CSV)", type="filepath")
            cat_out = gr.JSON(label="What was found")
            gr.Button("Keep this catalogue").click(_safe(
                lambda f: __import__("office_os.agency.orders", fromlist=["orders"]).save_catalog(
                    S, open(f, encoding="utf-8", errors="replace").read()) if f else {"error": "add a file"}),
                cat_file, cat_out)
            try_txt = gr.Textbox(label="Try an order, like: 2 black leggings M, 1 navy bra S")
            try_out = gr.JSON(label="How it would be priced (nothing is booked or sent)")
            gr.Button("Price it").click(_safe(
                lambda t: __import__("office_os.agency.orders", fromlist=["orders"]).try_order(S, t)),
                try_txt, try_out)
    with gr.Tab("Accounting"):
        with gr.Row():
            bank = gr.File(label="Bank statement (CSV or Excel, as the bank exports it)", type="filepath")
            books = gr.File(label="Books export (CSV)", type="filepath")
        ask = gr.Checkbox(label="Put suggested journal entries on the Approvals tab", value=False)
        recon_out = gr.JSON(label="Reconciliation")
        gr.Button("Reconcile", variant="primary").click(
            lambda b, k, a: space.reconcile_files(S, b, k, a) if b and k else {"error": "add both files"},
            [bank, books, ask], recon_out)
        inv = gr.File(label="Invoices (CSV) for GST checks", type="filepath")
        gst_out = gr.JSON(label="GST checks")
        gr.Button("Check GST").click(lambda f: space.gst_file(f) if f else {"error": "add a file"}, inv, gst_out)
        with gr.Row():
            open_items = gr.File(label="Open invoices (party, invoice, due date, amount, paid)", type="filepath")
            ledger = gr.File(label="Ledger (account, type, debit, credit)", type="filepath")
        remind = gr.Checkbox(label="Draft payment reminders on the Approvals tab", value=False)
        aging_out = gr.JSON(label="Who owes what, by days late")
        gr.Button("Age receivables").click(
            lambda f, r: space.aging_file(S, f, r) if f else {"error": "add a file"}, [open_items, remind], aging_out)
        rep_out = gr.JSON(label="Trial balance and profit and loss")
        gr.Button("Make reports").click(lambda f: space.reports_file(f) if f else {"error": "add a file"},
                                        ledger, rep_out)
        accounting_more()
    with gr.Tab("Agent pipelines"):
        gr.HTML(f'<iframe src="/gradio_api/file={EDITOR}/index.html" style="width:100%;height:560px;border:0"></iframe>')
        spec = gr.Code(label="Paste the editor's JSON to check it", language="json")
        gr.Button("Check pipeline").click(space.check_pipeline, spec, gr.Markdown())
        runs = gr.Dataframe(headers=["#", "Pipeline", "Status", "Brain calls", "Note"],
                            value=space.run_rows(S), interactive=False)
        gr.Button("Refresh").click(lambda: space.run_rows(S), None, runs)
        with gr.Accordion("Start a pipeline on a schedule or a webhook", open=False):
            t_name = gr.Textbox(label="Name")
            t_sched = gr.Textbox(label='Schedule, like "daily 09:00", "weekdays 18:30" or "every 2h" (IST)')
            t_hook = gr.Checkbox(label="A webhook instead (you get a token, shown once)", value=False)
            t_msg = gr.Markdown()
            trig = gr.Dataframe(headers=["#", "Name", "Kind", "When", "Next", "Pipeline", "Runs", "On"],
                                value=space.trigger_rows(S), interactive=False)
            gr.Button("Add trigger for the pipeline above").click(
                lambda n, sp, sc, h: (space.add_trigger(S, n, sp, "" if h else sc, h), space.trigger_rows(S)),
                [t_name, spec, t_sched, t_hook], [t_msg, trig])
            hook_token, hook_body = gr.Textbox(visible=False), gr.Textbox(visible=False)
            hook_out = gr.JSON(visible=False)
            gr.Button("Call trigger", visible=False).click(lambda tok, b: space.call_trigger(S, tok, b),
                                                         [hook_token, hook_body], hook_out, api_name="run_trigger")
    with gr.Tab("Sales and store"):
        gr.Markdown("Leads from your website, WhatsApp and Instagram in one list. Every reply, follow-up, "
                    "quote and listing change waits on the Approvals tab.")
        leads_tbl = gr.Dataframe(headers=space.LEAD_COLUMNS, value=space.lead_rows(S), interactive=False)
        sales_json = gr.JSON(value=space.sales_text(S), label="Pipeline")
        due_msg = gr.Markdown()
        with gr.Row():
            gr.Button("Refresh").click(lambda: (space.lead_rows(S), space.sales_text(S)), None, [leads_tbl, sales_json])
            gr.Button("Queue due follow-ups").click(lambda: space.sales_due(S), None, due_msg)
        gr.Markdown("**Marketplace listings**: compare your master catalogue with a marketplace export.")
        with gr.Row():
            master = gr.File(label="Master catalogue (CSV)", type="filepath")
            market_file = gr.File(label="Marketplace export (CSV)", type="filepath")
            market = gr.Radio(["shopify", "myntra", "meesho"], value="myntra", label="Marketplace")
        list_ask = gr.Checkbox(label="Put the fixes on the Approvals tab", value=False)
        list_out = gr.JSON(label="What doesn't match")
        gr.Button("Compare").click(
            lambda a, b, m, k: space.listings_files(S, a, b, m, k) if a and b else {"error": "add both files"},
            [master, market_file, market, list_ask], list_out)
        with gr.Row():
            inv = gr.File(label="Inventory (CSV)", type="filepath")
            sold = gr.File(label="Last 30 days of sales (CSV: sku, qty)", type="filepath")
        stock_out = gr.JSON(label="Running low")
        gr.Button("Check stock").click(lambda a, b: space.stock_files(a, b) if a and b else {"error": "add both files"},
                                       [inv, sold], stock_out)
    with gr.Tab("n8n upkeep"):
        gr.Markdown("Your n8n's health, failing workflows explained in plain words, and backups. "
                    "Switching off, retrying, restoring and upgrading wait on the Approvals tab.")
        n8n_out = gr.JSON(value=space.n8n_summary(S), label="Last check")
        with gr.Row():
            gr.Button("Check and back up now", variant="primary").click(
                lambda: space.n8n_check_now(S), None, n8n_out)
            gr.Button("Refresh").click(lambda: space.n8n_summary(S), None, n8n_out)
        gr.Markdown("**Move from Zapier or Make**: upload a Make blueprint or a Zapier export.")
        mig = gr.File(label="Make blueprint or Zapier export (JSON)", type="filepath")
        mig_ask = gr.Checkbox(label="Put each import on the Approvals tab", value=False)
        mig_out = gr.JSON(label="n8n workflows and what still needs a person")
        gr.Button("Convert").click(lambda f, a: space.migrate_file(S, f, a) if f else {"error": "add a file"},
                                   [mig, mig_ask], mig_out)
    with gr.Tab("Browser"):
        gr.Markdown("What the browser tool did, newest first. It never types passwords and asks "
                    "before paying, sending or deleting.")
        br = gr.Dataframe(headers=["When", "Action", "Where", "Result"], value=space.browser_rows(S),
                          interactive=False)
        gr.Button("Refresh").click(lambda: space.browser_rows(S), None, br)
    jobs = gr.JSON(visible=False)
    gr.Button("Run due jobs", visible=False).click(run_jobs, None, jobs, api_name="run_jobs")

if __name__ == "__main__":
    demo.launch(allowed_paths=[EDITOR], pwa=True, css=CSS, prevent_thread_lock=True, ssr_mode=False)
    # Dost's chat page and API on the same server, at /dost; the owner's own while the Space is private
    space_dost.start(demo.app, S, after=lambda reason: SYNC.push(reason))
    # The Office app at /app/, under the same rule
    from office_os import space_app
    space_app.start(demo.app, S, after=lambda reason: SYNC.push(reason))
    demo.block_thread()
