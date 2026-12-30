import pytest
from office_os.agency.dash_extras import search, shortcuts, glossary, export_csv

def test_search_basic(office):
    jobs = [
        {"title": "Invoice creation", "description": "Create invoice for client"},
        {"title": "Save draft", "description": "Save a draft of the report"},
    ]
    checks = [
        {"title": "Approval check", "details": "Approve the invoice"},
    ]
    docs = [
        {"title": "Meeting notes", "body": "Notes from the meeting"},
        {"title": "Invoice summary", "body": "Summary of invoices"},
    ]
    result = search("invoice", jobs, checks, docs)
    titles = {item["title"] for item in result}
    assert "Invoice creation" in titles
    assert "Invoice summary" in titles
    assert any("invoice" in item["details"].lower() for item in result)

def test_search_no_match(office):
    jobs = [{"title": "Job A", "description": "desc"}]
    checks = [{"title": "Check 1", "details": "details"}]
    docs = [{"title": "Doc 1", "body": "body"}]
    result = search("xyz", jobs, checks, docs)
    assert result == []

def test_search_empty_query(office):
    jobs = [{"title": "Job 1", "description": "desc"}]
    checks = [{"title": "Check 1", "details": "details"}]
    docs = [{"title": "Doc 1", "body": "body"}]
    result = search("", jobs, checks, docs)
    assert len(result) == len(jobs) + len(checks) + len(docs)

def test_shortcuts(office):
    shortcuts_list = shortcuts()
    assert isinstance(shortcuts_list, list)
    assert len(shortcuts_list) == 5
    assert ("Ctrl+N", "New job") in shortcuts_list
    assert ("Ctrl+S", "Save draft") in shortcuts_list

def test_glossary(office):
    glossary_dict = glossary()
    expected_keys = {"job", "approval", "note", "status", "priority"}
    assert set(glossary_dict.keys()) == expected_keys
    assert glossary_dict["job"] == "A task or assignment to be completed."

def test_export_csv(office):
    rows = [[1, 2], [3, 4]]
    headers = ["a", "b"]
    csv_text = export_csv(rows, headers)
    expected = "a,b\n1,2\n3,4"
    assert csv_text == expected
