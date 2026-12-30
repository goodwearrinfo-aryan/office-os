import json

import pytest

from office_os.agency import checks, migrate, n8n
from office_os.agency.brain import ScriptedBrain

from test_agency_n8n import FakeN8n, client

MAKE = {
    "name": "New Shopify order to sheet and Slack",
    "flow": [
        {"id": 1, "module": "shopify:watchOrders", "parameters": {"limit": 10}, "mapper": {}},
        {"id": 2, "module": "openai-gpt-3:CreateCompletion",
         "mapper": {"prompt": "Write a thank-you note for {{1.customer.first_name}}"}},
        {"id": 3, "module": "builtin:BasicRouter", "routes": [
            {"flow": [{"id": 4, "module": "google-sheets:addRow",
                       "mapper": {"values": {"0": "{{1.order_number}}", "1": "{{2.choices[].text}}"}},
                       "filter": {"name": "Paid only", "conditions": [[
                           {"a": "{{1.financial_status}}", "o": "text:equal", "b": "paid"}]]}}]},
            {"flow": [{"id": 5, "module": "slack:CreateMessage",
                       "mapper": {"text": "New order {{1.order_number}} {{formatDate(now; 'DD')}}"}}]},
            {"flow": [{"id": 6, "module": "acme-crm:doSomething", "mapper": {"x": 1}}]},
        ]},
    ],
}

ZAPIER = {"zaps": [{
    "id": 42, "title": "Form lead to Gmail",
    "nodes": {
        "101": {"id": 101, "parent_id": None, "type_of": "read", "selected_api": "WebHookAPI",
                "action": "hook", "params": {}},
        "102": {"id": 102, "parent_id": 101, "type_of": "filter", "selected_api": "FilterAPI",
                "action": "filter", "params": {"filter_criteria": [[
                    {"key": "{{101__budget}}", "match": "number_greater_than", "value": "5000"}]]}},
        "103": {"id": 103, "parent_id": 102, "type_of": "write", "selected_api": "GmailV2API",
                "action": "message", "params": {"to": "{{101__email}}", "subject": "Thanks {{101__name}}"}},
        "104": {"id": 104, "parent_id": 103, "type_of": "write", "selected_api": "WebHookAPI",
                "action": "post", "params": {"url": "https://example.in/hook", "method": "post"}},
    }}]}


def node(wf, name):
    return next(n for n in wf["nodes"] if n["name"] == name)


def targets(wf, src, output=0):
    return [c["node"] for c in wf["connections"][src]["main"][output]]


def test_make_blueprint_becomes_n8n_workflow():
    [(wf, rep)] = migrate.convert(MAKE)
    names = [n["name"] for n in wf["nodes"]]
    assert names == ["Shopify Trigger", "NIM brain", "Paid only", "Google Sheets", "Slack",
                     "Needs a person: acme-crm"]
    assert wf["active"] is False and wf["settings"] == {"executionOrder": "v1"}
    assert targets(wf, "Shopify Trigger") == ["NIM brain"]
    assert targets(wf, "NIM brain") == ["Paid only", "Slack", "Needs a person: acme-crm"]  # router branches
    assert targets(wf, "Paid only") == ["Google Sheets"]
    cond = node(wf, "Paid only")["parameters"]["conditions"]["conditions"][0]
    assert cond["leftValue"] == "={{ $('Shopify Trigger').item.json.financial_status }}"
    assert cond["operator"]["operation"] == "equals" and cond["rightValue"] == "paid"
    assert rep["manual"] == [{"step": "6", "app": "acme-crm", "action": "doSomething"}]
    assert "Google Sheets" in rep["credentials"] and "Shopify Trigger" in rep["credentials"]
    assert rep["moved"] == "5 of 6 steps moved, 2 fully"


def test_references_point_at_the_right_node():
    [(wf, rep)] = migrate.convert(MAKE)
    sheet = node(wf, "Google Sheets")
    note = sheet["notes"]
    assert "{{ $('Shopify Trigger').item.json.order_number }}" in note
    assert "{{ $('NIM brain').item.json.choices.text }}" in note
    assert "{{formatDate(now; 'DD')}}" in rep["expressions_to_check"]


def test_ai_steps_moved_to_nim():
    [(wf, rep)] = migrate.convert(MAKE)
    ai = node(wf, "NIM brain")
    assert ai["type"] == "n8n-nodes-base.httpRequest"
    assert ai["parameters"]["url"] == "https://integrate.api.nvidia.com/v1/chat/completions"
    body = json.loads(ai["parameters"]["jsonBody"][1:])
    assert body["messages"][0]["content"] == \
        "Write a thank-you note for {{ $('Shopify Trigger').item.json.customer.first_name }}"
    assert rep["ai_steps_moved"] == 1 and any("NVIDIA NIM" in c for c in rep["credentials"])
    assert "openai" not in json.dumps(ai["parameters"]).lower()


def test_zapier_export_becomes_n8n_workflow():
    [(wf, rep)] = migrate.convert(ZAPIER)
    assert wf["name"] == "Form lead to Gmail"
    assert [n["type"] for n in wf["nodes"]] == ["n8n-nodes-base.webhook", "n8n-nodes-base.if",
                                               "n8n-nodes-base.gmail", "n8n-nodes-base.httpRequest"]
    flt = wf["nodes"][1]
    cond = flt["parameters"]["conditions"]["conditions"][0]
    assert cond["leftValue"] == "={{ $('Webhook').item.json.budget }}"
    assert cond["operator"] == {"type": "number", "operation": "gt"}
    assert targets(wf, "Webhook") == [flt["name"]] and targets(wf, flt["name"]) == ["Gmail"]
    assert "{{ $('Webhook').item.json.email }}" in node(wf, "Gmail")["notes"]
    assert rep["source"] == "zapier" and "Gmail" in rep["credentials"]


def test_zapier_outgoing_webhook_is_http_request():
    [(wf, _)] = migrate.convert(ZAPIER)
    last = wf["nodes"][-1]
    assert last["type"] == "n8n-nodes-base.httpRequest"
    assert last["parameters"]["url"] == "https://example.in/hook" and last["parameters"]["method"] == "POST"


def test_unknown_input_is_refused():
    with pytest.raises(migrate.MigrateError):
        migrate.convert({"hello": 1})
    with pytest.raises(migrate.MigrateError):
        migrate.convert({"name": "x", "flow": []})


def test_brain_suggestions_are_notes_only():
    [(wf, rep)] = migrate.convert(MAKE)
    brain = ScriptedBrain([{"node": "HTTP Request", "how": "Call Acme's REST API with your key."}])
    migrate.suggest(brain, wf, rep)
    manual = node(wf, "Needs a person: acme-crm")
    assert manual["type"] == "n8n-nodes-base.noOp"  # the type never comes from the brain
    assert manual["notes"].startswith("Suggested: HTTP Request.")
    assert brain.calls[0]["tier"] == "hard"


def test_import_waits_for_yes(office):
    [(wf, rep)] = migrate.convert(ZAPIER)
    c = migrate.ask_import(office, wf, rep)
    assert c["status"] == "pending" and "switched off" in c["summary"]
    fake = FakeN8n()
    with pytest.raises(checks.CheckError):
        n8n.carry_out(office, client(fake), c["id"])
    assert "7" not in fake.workflows
    checks.decide(office, c["id"], True, "yes import it", "aryan")
    n8n.carry_out(office, client(fake), c["id"])
    assert fake.workflows["7"]["name"] == "Form lead to Gmail" and fake.workflows["7"]["active"] is False
