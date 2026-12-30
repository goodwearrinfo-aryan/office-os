"""How each piece compares with what the agencies sell, feature by feature.

`THEIRS` lists what each agency says it offers on its own public pages (read
Dec 24 2026; sources below). `OURS` lists what Office's piece does, and for
each feature the test that proves it. A piece is **ahead** only when:

  * every feature the agencies list is covered by ours (no gaps), and
  * ours has at least one feature theirs don't list, and
  * every test named as evidence ran and passed.

Price isn't scored: theirs are quoted per project, ours costs nothing but the
model calls. The owner's rule is to deploy a piece only once it is ahead.
"""
from __future__ import annotations

from typing import Any, Dict, Iterable, List

SOURCES = {
    "Satva Solutions": "https://satvasolutions.com/n8n-workflow-automation-services",
    "InfyOm Technologies": "https://infyom.com/services/n8n-workflow-automation-services",
    "RisonAI Tech": "https://clutch.co/profile/rison-ai-tech",
    "AI Garage": "owner's pilot plan notes, Dec 17 2026 (site not re-read)",
    "n8n human-in-the-loop": "https://docs.n8n.io/advanced-ai/human-in-the-loop-tools",
}

# feature key -> (plain words, who offers it)
THEIRS: Dict[str, Dict[str, tuple]] = {
    "dashboard": {
        "approve_tool_calls": ("a person approves or declines an AI action before it runs", "n8n human-in-the-loop"),
        "approve_in_chat_apps": ("approvals in Slack, Telegram and other chat apps", "n8n human-in-the-loop"),
        "approve_by_email": ("approvals by email", "n8n human-in-the-loop"),
    },
    "whatsapp": {
        "business_api_bot": ("WhatsApp Business API chatbot", "RisonAI Tech"),
        "ask_before_action": ("asks a person before each action", "AI Garage"),
        "knowledge_answers": ("answers from the business's own information (RAG)", "RisonAI Tech"),
        "human_handoff": ("hands the chat to a person", "InfyOm Technologies"),
        "crm_sync": ("syncs chats and leads to a CRM", "RisonAI Tech"),
        "voice_agents": ("voice agents for bookings and reservations", "InfyOm Technologies"),
        "templates_outside_window": ("sends approved templates outside the 24-hour window", "RisonAI Tech"),
    },
    "accounting": {
        "bank_reconciliation": ("bank reconciliation", "Satva Solutions"),
        "accounting_integrations": ("QuickBooks, Xero, Zoho Books and other accounting apps", "Satva Solutions"),
        "erp_integrations": ("SAP, NetSuite, Sage, Odoo, Dynamics 365", "Satva Solutions"),
        "invoice_processing": ("invoice capture and processing", "Satva Solutions"),
        "ap_ar": ("payables and receivables automation", "Satva Solutions"),
        "financial_close": ("month-end close", "Satva Solutions"),
        "expense_management": ("expense management", "Satva Solutions"),
        "reporting": ("financial reports", "Satva Solutions"),
    },
    "pipelines": {
        "agent_workflows": ("LLM agent workflows", "RisonAI Tech"),
        "approval_checkpoints": ("approval checkpoints inside workflows", "RisonAI Tech"),
        "multi_agent": ("multi-agent systems", "RisonAI Tech"),
        "app_integrations": ("300+ app integrations through n8n", "InfyOm Technologies"),
        "visual_editor": ("a visual workflow editor (n8n)", "InfyOm Technologies"),
        "self_hosting_upkeep": ("self-hosted setup, monitoring, backups and upkeep", "InfyOm Technologies"),
    },
    "n8n": {
        "setup_own_server": ("secure n8n set up on the client's own server", "InfyOm Technologies"),
        "hosting_for_you": ("they host and run n8n for the client", "Satva Solutions"),
        "monitoring": ("monitoring so workflows keep running", "InfyOm Technologies"),
        "backups": ("backups of the instance", "InfyOm Technologies"),
        "updates": ("scheduled maintenance and regular updates", "Satva Solutions"),
        "error_retry": ("error handling with retries", "Satva Solutions"),
        "support": ("ongoing troubleshooting", "Satva Solutions"),
        "audits": ("n8n audits and improvement plans", "InfyOm Technologies"),
        "security_setup": ("security and access setup", "Satva Solutions"),
        "change_tracking": ("tracks changes to workflows for audit", "Satva Solutions"),
        "documentation": ("documentation and best practices", "Satva Solutions"),
        "migration": ("moves workflows from Zapier or Make to n8n", "InfyOm Technologies"),
    },
    # Read Dec 24 2026. Neither page describes these in detail, so this comparison is thin.
    "sales": {
        "lead_generation": ("lead generation workflows", "InfyOm Technologies"),
        "enquiry_capture": ("customers submit enquiries through an AI website", "RisonAI Tech"),
        "crm": ("custom CRM systems and CRM integration", "RisonAI Tech"),
        "lead_routing": ("lead routing in chatbot workflows", "InfyOm Technologies"),
        "appointment_booking": ("books and reschedules appointments (by voice)", "InfyOm Technologies"),
    },
    "d2c": {
        "ecommerce_automation": ("AI automation for e-commerce", "InfyOm Technologies"),
        "shopify_automation": ("Shopify AI automation (no detail on the page)", "InfyOm Technologies"),
    },
}

# feature key -> (plain words, test that proves it). Keys shared with THEIRS cover theirs.
OURS: Dict[str, Dict[str, tuple]] = {
    "dashboard": {
        "approve_tool_calls": ("every check approved or declined on one page, with the person's own words",
                               "test_dashboard_decides_check_with_words"),
        "deploy_gate": ("a release can't go live until it's verified, ahead and approved",
                        "test_release_gate_order"),
        "single_use_yes": ("an approved check runs once, and an old yes expires",
                           "test_check_runs_once_and_expires"),
        "approve_in_chat_apps": ("approve from Telegram, Slack or WhatsApp, only from allow-listed people",
                                 "test_telegram_and_slack_approvals"),
        "approve_by_email": ("approve by replying to the email; spoofed mail is refused",
                             "test_email_approval_needs_proof"),
        "same_words_everywhere": ("one answer format everywhere: yes 12 and your words",
                                  "test_decision_words_everywhere"),
    },
    "whatsapp": {
        "business_api_bot": ("WhatsApp Cloud API webhook and sender", "test_cloud_sender_body"),
        "ask_before_action": ("every reply waits for a person's yes", "test_reply_waits_for_yes"),
        "knowledge_answers": ("answers only from the business's own notes", "test_prompt_uses_notes"),
        "human_handoff": ("media and unclear chats go to a person", "test_media_goes_to_person"),
        "approve_from_whatsapp": ("the owner approves by replying YES 12 on WhatsApp", "test_owner_yes_on_whatsapp"),
        "safe_auto_intents": ("the owner can let named low-risk intents go out alone", "test_auto_intent_policy"),
        "opt_out": ("STOP opts a number out for good", "test_stop_opts_out"),
        "orders_to_invoice": ("orders taken on WhatsApp, priced from the owner's catalogue (never by the model), "
                              "booked as a GST invoice after a yes, then confirmed to the customer",
                              "test_whatsapp_order_priced_from_catalog_then_booked"),
        "window_rule": ("refuses free text outside the 24-hour window", "test_window_refused"),
        "signed_webhooks": ("drops unsigned webhooks and Meta's retries", "test_signature_and_dedupe"),
        "crm_sync": ("logs contacts and replies to HubSpot, any webhook (n8n, Zapier) or a file, with a yes",
                     "test_crm_sync_after_send"),
        "voice_agents": ("answers live phone calls (Twilio), talks with the caller, takes bookings that "
                         "a person confirms, and passes hard questions to you", "test_phone_call_takes_a_booking_and_asks_a_person"),
        "voice_notes": ("understands customers' WhatsApp voice notes", "test_voice_note_understood_and_booking_waits"),
        "voice_replies": ("answers a voice note with a voice note, in the approved words", "test_voice_reply_speaks_the_approved_words"),
        "bookings_with_yes": ("takes bookings from chat or voice notes; each waits for a yes, and the "
                              "confirmation only goes once it's booked", "test_voice_note_understood_and_booking_waits"),
        "templates_outside_window": ("offers an approved template once the 24-hour window has closed",
                                     "test_template_after_window"),
    },
    "accounting": {
        "bank_reconciliation": ("four-pass matching: reference, amount, split payouts, leftovers",
                                "test_reconcile_four_passes"),
        "gst_checks": ("GSTIN check digit, CGST/SGST vs IGST, rates, totals, duplicates",
                       "test_gst_invoice_checks"),
        "journal_with_yes": ("suggested journal entries wait for a yes, then export as CSV",
                             "test_journal_needs_yes"),
        "accounting_integrations": ("Tally (XML), Zoho Books, QuickBooks and Xero: read invoices and bills, "
                                    "push approved journals", "test_tally_voucher_xml"),
        "erp_integrations": ("Odoo, ERPNext and Business Central built in; SAP, NetSuite, Sage and others "
                             "through an n8n, Zapier or Make webhook", "test_erp_webhook_bridge"),
        "invoice_processing": ("invoice and bill capture from PDF, text or photo (NIM vision); code re-checks "
                               "every figure the model reads", "test_invoice_capture_checks_the_model"),
        "ap_ar": ("receivables and payables aging, bank receipts matched to invoices and bills, pay plan",
                  "test_ap_ar_aging_and_receipts"),
        "financial_close": ("month-end checklist with accruals and depreciation, then the month locks after a yes",
                            "test_month_close_locks_after_yes"),
        "expense_management": ("expense claims checked against a policy (limits, receipts, age, duplicates)",
                               "test_expense_policy_rules"),
        "reporting": ("trial balance, P&L, balance sheet, cash flow and a monthly GST summary",
                      "test_reports_balance"),
        "ewaybill_prep": ("e-way bill upload file from a sales invoice, checked: the ₹50,000 limit, GSTINs, PINs, "
                          "HSN, distance, vehicle number, 180-day limit and how long it lasts; never sent for you",
                          "test_ewaybill_json_and_checks"),
        "einvoice_prep": ("e-invoice JSON (schema 1.1) for the IRP, checked for what the portal refuses: "
                          "number format, GSTINs, PINs, HSN, totals, the 30-day limit; never sent for you",
                          "test_einvoice_json_and_checks"),
        "gstr1_prep": ("GSTR-1 draft for the offline tool: B2B, B2CL, B2CS, HSN and document series, "
                       "with GSTIN, rate, IGST-vs-CGST and missing-number checks; never filed for you",
                       "test_gstr1_draft_and_checks"),
        "itc_match_2b": ("GSTR-2B match before GSTR-3B: credit safe, at risk or blocked, bill by bill, "
                         "with supplier follow-ups drafted for a yes", "test_gstr2b_itc_match"),
        "bank_statement_import": ("reads bank statements as Indian banks export them (header rows above the "
                                  "table, any column names, Dr/Cr flags, CSV, TSV or Excel), checks the running "
                                  "balance for missing lines and reads UPI and NEFT payers",
                                  "test_a_missing_line_shows_up_as_a_balance_break"),
        "msme_payments": ("bills to micro and small suppliers against the MSMED Act's 15 or 45 day limit: "
                          "the last day to pay, what's late, what to pay first, and which expenses move to the "
                          "year they're paid", "test_late_and_soon_bills_from_micro_and_small_suppliers"),
        "cash_forecast": ("a 13-week cash forecast from open invoices and bills, each invoice placed by how "
                          "late that customer usually pays, with repeats like salary and rent, the lowest week "
                          "and the first week under the floor you set", "test_the_forecast_waits_for_slow_payers"),
        "tds_credit_26as": ("TDS customers kept back matched to Form 26AS, customer by customer: missing "
                            "credit, credit gaps and income 26AS shows but the books don't, with a drafted note "
                            "for a yes", "test_each_customer_is_matched_and_the_gaps_are_named"),
        "tds_check": ("TDS on each bill under the Income-tax Act 2025 (contractors, commission, rent, "
                      "professional and technical fees, goods): limits with catch-up, no-PAN rate, short "
                      "deductions, monthly deposits and the quarter's return lines",
                      "test_crossing_the_yearly_contract_limit_brings_a_catch_up"),
        "gstr3b_worksheet": ("GSTR-3B worksheet from the GSTR-1 sales and the GSTR-2B credit, with credit set "
                             "off in the legal order and the cash to pay; never filed for you",
                             "test_gstr3b_worksheet_and_set_off"),
        "capture_without_model": ("invoice capture still works with no model or key, by rules",
                                  "test_invoice_capture_without_model"),
        "pushes_need_yes": ("nothing goes into Tally, Zoho or an ERP without an approved check, and only once",
                            "test_push_needs_approved_check"),
        "reminders_as_drafts": ("payment reminders are drafted for a yes, never sent on their own",
                                "test_reminders_are_drafts"),
        "expense_needs_yes": ("each claim and each reimbursement waits for a yes", "test_expense_needs_yes"),
        "approved_steps_done_once": ("once approved, bookings, month locks and app pushes are done once, "
                                     "on their own; reminders still wait for the owner to send",
                                     "test_runner_does_approved_steps_once"),
        "one_month_lock": ("a closed month is closed everywhere: the ledger, books.py and every export",
                           "test_one_lock_for_books_and_ledger"),
    },
    "pipelines": {
        "crew_builds": ("free NIM workers write code on a branch, run the whole test suite without secrets, and "
                        "open a draft PR only when it passes, handing partial work to the next worker",
                        "test_a_passing_build_opens_a_draft_pr_and_never_merges"),
        "agent_workflows": ("JSON pipelines of brain, tool and branch steps", "test_lead_pipeline_runs"),
        "approval_checkpoints": ("runs pause at an approval and resume after", "test_pipeline_pauses_and_resumes"),
        "writes_need_yes": ("a tool that writes can't run without an approval before it",
                            "test_write_tool_needs_approval"),
        "call_budget": ("each run has a brain-call budget", "test_pipeline_budget"),
        "triggers": ("start a pipeline on a schedule (\"weekdays 18:30\") or by a secret webhook; a missed time "
                     "runs once, and every run still stops at its approvals", "test_scheduled_pipeline_starts_once_and_stops_at_its_approval"),
        "parallel_workers": ("many free models work at once: an orchestrator hands each job to a fast or hard "
                             "worker by difficulty, under NVIDIA's rate limit, and gives a stuck job to another",
                             "test_many_workers_share_the_queue_and_no_job_runs_twice"),
        "multi_agent": ("teams of agents with their own roles, then a lead weighs them", "test_team_of_agents"),
        "app_integrations": ("reach thousands of apps through n8n, Zapier or Make webhooks, allow-listed",
                             "test_webhook_tool_allow_list"),
        "visual_editor": ("a visual editor: drag steps, draw arrows, export the pipeline",
                          "test_visual_editor_round_trip"),
        "self_hosting_upkeep": ("self-hosting with setup checks, upgrades with rollback and backups built in",
                                "test_upkeep_built_in"),
    },
    "n8n": {
        "setup_own_server": ("writes a compose file with Postgres, a pinned version and a fresh key",
                             "test_setup_writes_a_safe_instance"),
        "monitoring": ("health check, failures per workflow, and active workflows that stopped succeeding",
                       "test_monitoring_finds_stale_active_workflows"),
        "backups": ("every workflow saved as JSON with a manifest, oldest rotated out",
                    "test_backup_rotation_keeps_newest"),
        "updates": ("spots a newer n8n, backs up, then changes the pinned version after a yes",
                    "test_upgrade_waits_for_yes_and_backs_up_first"),
        "error_retry": ("retries the last failed run once the owner says yes", "test_error_retry_after_yes"),
        "support": ("each failure explained in plain words by the NIM brain, on a budget",
                    "test_check_groups_failures_and_explains"),
        "audits": ("reviews the compose file and .env and folds in n8n's own audit",
                   "test_security_review_finds_weak_settings"),
        "security_setup": ("new instances get a localhost-only port, HTTPS cookies and an encryption key",
                           "test_setup_writes_a_safe_instance"),
        "change_tracking": ("what changed between two backups: added, removed, renamed, switched, nodes",
                            "test_backup_and_change_tracking"),
        "documentation": ("a plain runbook of each workflow, what starts it and the logins it uses",
                          "test_inventory_lists_triggers_and_logins"),
        "migration": ("Make blueprints and Zapier exports become n8n workflows, branches and filters too",
                      "test_make_blueprint_becomes_n8n_workflow"),
        "zapier_too": ("Zapier filters become IF nodes and its field references carry over",
                       "test_zapier_export_becomes_n8n_workflow"),
        "references_rewritten": ("field references point at the right n8n node; ones it can't are listed",
                                 "test_references_point_at_the_right_node"),
        "ai_steps_to_nim": ("OpenAI-style steps are moved onto the NIM brain", "test_ai_steps_moved_to_nim"),
        "changes_need_yes": ("switching off, retrying, restoring, importing and upgrading each wait for a yes",
                             "test_changes_need_yes"),
        "restore_with_yes": ("puts a workflow back from a backup after a yes", "test_restore_needs_yes"),
        "import_with_yes": ("imports a moved workflow, switched off, after a yes", "test_import_waits_for_yes"),
        "keeps_going_without_brain": ("a model outage or the daily cap never stops the check",
                                      "test_brain_failure_does_not_stop_the_check"),
    },
    "sales": {
        "lead_generation": ("website, WhatsApp and Instagram leads in one list, one person one lead",
                            "test_capture_merges_channels_into_one_lead"),
        "enquiry_capture": ("website form enquiries captured with their UTM and referral code",
                            "test_capture_merges_channels_into_one_lead"),
        "crm": ("a lead list with stages, and duplicate contacts found and merged after a yes",
                "test_crm_dedupe_proposes_merges"),
        "lead_routing": ("hot, warm or cold from rules plus the NIM model, rules alone if it's down",
                         "test_lead_scoring_rules_and_brain"),
        "appointment_booking": ("free slots from busy times and working hours; booking waits (text, not voice)",
                                "test_meeting_slots_skip_busy_and_weekends"),
        "instant_reply": ("a first reply drafted the moment a lead arrives", "test_instant_first_reply_waits_for_yes"),
        "followups_stop": ("follow-ups stop the moment the lead answers", "test_followups_stop_when_lead_answers"),
        "opt_out_respected": ("opted-out, won and lost leads get nothing", "test_opt_out_and_closed_leads_get_nothing"),
        "gst_quotes": ("quotes with CGST and SGST or IGST and Indian number grouping",
                       "test_quote_gst_split_and_send_waits"),
        "call_summaries": ("call notes with next steps and a follow-up date", "test_call_summary_by_hard_model"),
        "quote_nudge": ("one nudge when a quote goes quiet", "test_quiet_quote_gets_one_nudge"),
        "referrals": ("referral codes with leads and win rate", "test_referral_report_counts_wins"),
    },
    "d2c": {
        "ecommerce_automation": ("COD checks, cart reminders, stock cover, courier choice, reorders",
                                 "test_cod_confirmation_and_no_asks_to_cancel"),
        "shopify_automation": ("reads Shopify order, checkout and inventory data as Shopify sends it",
                               "test_abandoned_cart_needs_consent_and_skips_buyers"),
        "marketplace_sync": ("Shopify, Myntra and Meesho listings checked against one master",
                             "test_listing_sync_finds_mismatches"),
        "low_stock": ("days of cover and reorder amounts from recent sales", "test_low_stock_days_of_cover"),
        "price_watch": ("competitor prices that undercut yours", "test_competitor_undercut_flagged"),
        "product_copy": ("copy checked against each marketplace's limits and banned claims, retried",
                         "test_product_copy_checked_and_retried"),
        "courier_choice": ("cheapest courier for the pincode with volumetric weight and COD fees",
                           "test_cheapest_courier_with_volumetric_weight"),
        "rto_risk": ("return-to-origin risk with reasons and what to do", "test_rto_risk_levels"),
        "reorders": ("reorder reminders to opted-in customers and bought-together pairs",
                     "test_reorder_reminders_and_bought_together"),
    },
}


def score(piece: str, passed: Iterable[str]) -> Dict[str, Any]:
    if piece not in THEIRS:
        raise ValueError(f"no comparison for {piece!r}")
    passed = set(passed)
    theirs, ours = THEIRS[piece], OURS[piece]
    gaps = [{"feature": k, "what": v[0], "who": v[1]} for k, v in theirs.items() if k not in ours]
    extras = [{"feature": k, "what": v[0]} for k, v in ours.items() if k not in theirs]
    unproven = [{"feature": k, "test": v[1]} for k, v in ours.items() if v[1] not in passed]
    ahead = not gaps and bool(extras) and not unproven
    if ahead:
        verdict = f"ahead: covers all {len(theirs)} of theirs and adds {len(extras)}"
    else:
        bits = []
        if gaps:
            bits.append(f"{len(gaps)} of their features missing")
        if unproven:
            bits.append(f"{len(unproven)} of ours not proven by a passing test")
        if not extras:
            bits.append("nothing extra over theirs")
        verdict = "not ahead yet: " + ", ".join(bits)
    return {"piece": piece, "ahead": ahead, "verdict": verdict,
            "covered": [k for k in theirs if k in ours], "gaps": gaps, "extras": extras,
            "unproven": unproven, "sources": SOURCES}


def evidence_tests(piece: str) -> List[str]:
    return [v[1] for v in OURS[piece].values()]
