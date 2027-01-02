"""Acceptance test, written before the screen. It is skipped until the file exists; the screen must pass it as it is."""
import app_screen_kit as kit

pytestmark = kit.needs("results")
DATA = r"""
const rows = [{ref: "job:4", type: "Code", title: "Bank <b>match</b>", by: "Nemotron #2", when: "3:12 PM", link: "https://github.com/example/repo/pull/9"},
              {ref: "doc:a.csv", type: "Table", title: "Courier prices", by: "Dost", when: "Monday", link: ""}];
"""


def test_the_list(tmp_path):
    kit.run("results", DATA + r"""
const t = sound(S({rows, open: null}, {}));
check(find(t, n => n[0] === "h1").map(text)[0] === "Results", "title");
check(act(t, "open").map(n => n[1].ref).join() === "job:4,doc:a.csv", "one button per result, in the given order");
check(text(act(t, "open")[0]).includes("Bank <b>match</b>") && text(act(t, "open")[0]).includes("Code by Nemotron #2, 3:12 PM"), "line");
check(!has(t, "sheet").length, "nothing open");
check(text(sound(S({rows: [], open: null}, {}))).includes("Nothing is finished yet. Results show up here as Office works."), "empty");
""", tmp_path)


def test_an_open_table(tmp_path):
    kit.run("results", DATA + r"""
const t = sound(S({rows, open: {...rows[1], head: ["name", "price"], rows: [["A", "40"], ["B", "55.5"]], text: ""}}, {}));
const s = has(t, "sheet")[0];
check(s[1].role === "dialog" && s[1].label === "Courier prices", "a labelled dialog");
check(find(s, n => n[0] === "th").map(text).join() === "name,price", "head");
check(find(s, n => n[0] === "td").map(text).join() === "A,40,B,55.5", "cells");
check(find(s, n => n[0] === "td" && n[1].class === "n").map(text).join() === "40,55.5", "numbers line up on the right");
check(has(s, "scroll").length === 1, "a wide table scrolls in its own box");
check(act(s, "close").length === 1 && act(s, "copy", "doc:a.csv").length === 1 && act(s, "change", "doc:a.csv").length === 1, "buttons");
""", tmp_path)


def test_an_open_page(tmp_path):
    kit.run("results", DATA + r"""
const md = "# Week\nAll <i>fine</i>.\n\n## Next\n- One\n- Two\n\nLast line.";
const s = has(sound(S({rows, open: {...rows[0], type: "Page", head: [], rows: [], text: md}}, {})), "sheet")[0];
check(find(s, n => n[0] === "h3").map(text).join() === "Week,Next", "headings");
check(find(s, n => n[0] === "li").map(text).join() === "One,Two", "list");
check(find(s, n => n[0] === "p").map(text).join("|").includes("All <i>fine</i>.|Last line."), "paragraphs");
check(!text(s).includes("#") && !text(s).includes("- One"), "marks are gone");
const link = find(s, n => n[0] === "a")[0];
check(link[1].href === "https://github.com/example/repo/pull/9" && text(link) === "Open on GitHub", "link");
""", tmp_path)
