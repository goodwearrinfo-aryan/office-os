"""The Tools page, which brings the old dashboard into the Office app."""
import json

from tests import app_screen_kit as kit

D = {"tools": [
    {"id": "models", "name": "Models at work", "line": "6 of 12 working", "columns": ["Worker", "Doing"],
     "rows": [["GLM Flash #1", "Writing <b>code</b>"], ["Nemotron #1", None]]},
    {"id": "releases", "name": "Releases", "line": "Nothing waits", "columns": ["Piece", "State"], "rows": []},
    {"id": "browser", "name": "Browser log", "line": "", "columns": ["When", "Action"], "rows": [["9:00 AM", 0]]}],
    "dashboard": True}


@kit.needs("tools")
def test_the_tools_page_lists_each_tool_once(tmp_path):
    kit.run("tools", f"const D = {json.dumps(D)};" + """
      const t = sound(S(D, {open: null}));
      check(has(t, "col").length === 1, "one div.col");
      check(text(t).includes("Tools"), "the heading");
      check(act(t, "tool").map(b => b[1].ref).join() === "models,releases,browser", "one button per tool, in order");
      check(text(act(t, "tool", "models")[0]).includes("6 of 12 working"), "its line");
      check(!find(t, n => n[0] === "table").length, "no table until a tool is open");
      const none = sound(S({tools: []}, {open: null}));
      check(text(none).includes("No tools yet."), "says so when there are none");
    """, tmp_path)


@kit.needs("tools")
def test_an_open_tool_shows_its_table_and_a_way_back(tmp_path):
    kit.run("tools", f"const D = {json.dumps(D)};" + """
      const t = sound(S(D, {open: "models"}));
      check(act(t, "close").length === 1 && text(act(t, "close")[0]).includes("All tools"), "a way back");
      check(!act(t, "tool").length, "the list is gone");
      check(find(t, n => n[0] === "h1").map(text).join() === "Models at work", "its name is the heading");
      check(find(t, n => n[0] === "th").map(text).join() === "Worker,Doing", "the columns");
      check(find(t, n => n[0] === "tr").length === 3, "a heading row and two rows");
      check(text(t).includes("<b>code</b>"), "text stays as written");
      check(has(t, "tablebox").length === 1, "the table sits in div.tablebox, so it can scroll on a phone");
      const empty = sound(S(D, {open: "releases"}));
      check(text(empty).includes("Nothing here yet.") && !find(empty, n => n[0] === "table").length, "an empty tool says so");
      check(find(sound(S(D, {open: "browser"})), n => n[0] === "td").map(text).join() === "9:00 AM,0", "a zero is shown");
      check(act(sound(S(D, {open: "gone"})), "tool").length === 3, "an unknown tool shows the list");
    """, tmp_path)
