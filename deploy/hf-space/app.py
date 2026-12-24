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
    """Called by the keep-awake workflow: run due jobs, then save. Returns counts only."""
    from office_os.agency import approvers
    out = approvers.run_due(S, approvers.channels_from_env(S))
    SYNC.push("jobs")
    return {"waiting": out["waiting"], "notified": len(out["notified"]), "channels": out["channels"]}


def tick(show_all):
    SYNC.push("timer")
    return (*refresh(show_all), SYNC.status())






CSS = """
@media (max-width: 640px) { .gradio-container { padding: 6px !important; } .tab-nav button { font-size: 13px; } }
"""

with gr.Blocks(title="Office") as demo:
    gr.Markdown("# Office\nEverything in one place. Nothing runs, sends or goes live until you say yes here, "
                "in your own words.")
    with gr.Tab("Approvals"):
        approvals_tab()
    with gr.Tab("WhatsApp agent"):
        wa = gr.JSON(value=space.whatsapp_summary(S), label="Today")
        gr.Button("Refresh").click(lambda: space.whatsapp_summary(S), None, wa)
        gr.Markdown("Each reply the agent drafts waits on the Approvals tab.")
    with gr.Tab("Accounting"):
        with gr.Row():
            bank = gr.File(label="Bank statement (CSV)", type="filepath")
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
    with gr.Tab("Agent pipelines"):
        gr.HTML(f'<iframe src="/gradio_api/file={EDITOR}/index.html" style="width:100%;height:560px;border:0"></iframe>')
        spec = gr.Code(label="Paste the editor's JSON to check it", language="json")
        gr.Button("Check pipeline").click(space.check_pipeline, spec, gr.Markdown())
        runs = gr.Dataframe(headers=["#", "Pipeline", "Status", "Brain calls", "Note"],
                            value=space.run_rows(S), interactive=False)
        gr.Button("Refresh").click(lambda: space.run_rows(S), None, runs)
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
    demo.launch(allowed_paths=[EDITOR], pwa=True, css=CSS)
