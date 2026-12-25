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
    SYNC.push("timer")
    return (*refresh(show_all), SYNC.status())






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
        m_outs = [now, act, jobs_tbl, m_msg]
        plan_btn.click(lambda: (space.models_now(S), space.activity_rows(S), space.job_rows(S),
                                space.plan_jobs(S, check_pages=True)), None, m_outs)
        run_btn.click(run_one, None, m_outs)
        kimi_btn.click(lambda: (space.models_now(S), space.activity_rows(S), space.job_rows(S),
                                space.rerun_hard(S)), None, m_outs)
        nim_btn.click(lambda: (space.models_now(S), space.activity_rows(S), space.job_rows(S),
                               space.nim_models(S)), None, m_outs)
        gr.Timer(60).tick(models_tick, None, m_outs)
        gr.Timer(15).tick(lambda: (space.crew_status(S), space.activity_rows(S)), None, [crew_line, act])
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
