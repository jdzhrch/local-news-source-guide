"""The result card, run in jsdom under Node against the real data file.

Needs Node and jsdom. Set JSDOM_PATH to a jsdom folder when jsdom is not
installed where Node finds it; the tests are skipped when either is missing.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess

import pytest

from app.config import ROOT

NODE = shutil.which("node")


def jsdom_path() -> str | None:
    path = os.environ.get("JSDOM_PATH")
    if path:
        return path if os.path.isdir(path) else None
    if not NODE:
        return None
    found = subprocess.run(
        [NODE, "-e", "process.stdout.write(require.resolve('jsdom'))"],
        capture_output=True,
        text=True,
    )
    return "jsdom" if found.returncode == 0 else None


JSDOM = jsdom_path()
pytestmark = pytest.mark.skipif(not (NODE and JSDOM), reason="needs Node and jsdom")

HARNESS = ROOT / "tests" / "card_harness.js"


@pytest.fixture(scope="module")
def page() -> dict:
    env = {**os.environ, "ROOT": str(ROOT), "JSDOM_REQUIRE": JSDOM}
    done = subprocess.run(
        [NODE, str(HARNESS)], capture_output=True, text=True, env=env, timeout=120
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def test_downgraded_match_says_nothing_matched(page):
    text = page["downgraded"]["text"]
    assert "I read this as a question about CivicBand." in text
    assert "Nothing in this guide matched that." in text
    assert page["downgraded"]["examples"] == 4
    assert all(q and q.endswith("?") for q in page["downgraded"]["questions"])


def test_tools_for_a_kind_say_how_many_places_they_cover_and_show_limits(page):
    assert page["kindSummary"] == (
        "11 tools in our list say they cover 10 of the 12 places to get this; "
        "no tool covers the other 2."
    )
    recap = [r for r in page["kindRows"] if r.startswith("RECAP")]
    assert recap and "its own pages say it leaves out" in recap[0]


def test_tools_for_a_kind_with_one_place_name_it_as_the_one_place(page):
    cases = page["kindCases"]
    summary, tools = cases["oneMany"]
    assert summary == f"{tools} tools in our list say they cover the 1 place to get this."
    assert cases["oneSingle"] == "1 tool in our list says it covers the 1 place to get this."
    assert cases["oneBare"] == "No tool in our list says it covers the 1 place to get this."


def test_tools_for_a_kind_with_two_or_no_places_keep_their_wording(page):
    cases = page["kindCases"]
    summary, tools = cases["two"]
    assert summary == f"{tools} tools in our list say they cover all 2 places to get this."
    assert cases["zero"] == "No tool in our list says it covers any of the 0 places to get this."


def test_an_unidentified_source_always_goes_last(page):
    for key in ("two", "transport"):
        kinds = [row["kind"] for row in page[key]]
        unnamed = [i for i, k in enumerate(kinds) if "Not identified" in k]
        assert unnamed == list(range(len(kinds) - len(unnamed), len(kinds)))
    assert any("Not identified" in row["kind"] for row in page["two"])


def test_within_a_count_sources_with_tools_come_first(page):
    rows = [r for r in page["transport"] if "Not identified" not in r["kind"]]
    for a, b in zip(rows, rows[1:], strict=False):
        if a["uses"] == b["uses"]:
            assert a["tools"] or not b["tools"], (a, b)
    # The transportation card's first five used to include a press office
    # with no tool while sources with tools waited behind "Show all".
    first_five = page["transport"][:5]
    assert all(r["tools"] for r in first_five if "1 of 5 stories" in r["uses"])
    assert "press office" not in first_five[-1]["name"]


def test_tool_tags_open_in_place_and_list_every_tool_once(page):
    assert page["recPlus"].startswith("+")
    assert len(page["toolsLine"]) == page["recToolCount"]
    assert len(set(page["toolsLine"])) == len(page["toolsLine"])
    assert "convene open-source code, free" in page["toolsLine"]


def test_matrix_dots_match_the_count_of_stories_per_source(page):
    for row in page["transport"]:
        used = sum(row["dots"])
        assert len(row["dots"]) == 5
        assert f"Used by {used} of 5 stories" in row["uses"], row
    m = page["matrix"]
    assert m["letters"] == ["A", "B", "C", "D", "E"]
    assert m["letterLabel"].startswith("A: Fake Red Curbs Cause Confusion in San Francisco, KQED")
    assert [k[0] for k in m["key"]] == m["letters"]
    assert m["rowsShown"] == 5


def test_focusing_a_letter_names_its_story_and_marks_its_column(page):
    m = page["matrix"]
    assert len(m["readout"]) == 1 and m["readout"][0].startswith("C ")
    assert m["readout"][0][1:].strip() in m["keyLit"][0][1:]
    assert m["lit"] == 5
    assert m["cleared"] == 0
    assert m["pressed"] == "true"
    assert m["pinnedLit"] == m["rowsAll"] == 10
    assert m["unpinned"] == ["false", 0]
    assert page["eightLetters"] == 8


def test_one_story_and_many_stories_draw_no_matrix(page):
    assert page["one"] == {"letters": 0, "uses": 0}
    assert page["many"]["letters"] == 0
    assert page["many"]["uses"][0].endswith("of 12 stories")


def test_tool_card_counts_read_as_stories_that_used_the_place(page):
    assert page["toolRows"][0].endswith("7 stories used it")


def test_kinds_named_like_built_in_properties_do_not_crash(page):
    assert page["lookup"] == [None, 1]
    assert "No story or source in the guide fits that." in page["oddKind"]
    assert "Weird" in page["weirdRow"]


def test_stories_tab_counts_questions_answered(page):
    assert page["storyCount"].endswith("questions answered")


def test_card_headings_and_off_task_message_carry_no_explanations(page):
    assert set(page["headings"]) >= {"Sources", "Tools"}
    assert not any("first" in h for h in page["headings"])
    assert page["offTask"] == (
        "The guide cannot help with that. Ask about a beat, a story or a kind of record."
    )


def test_tools_tab_renders_every_tool_with_its_type(page):
    assert page["toolCount"].startswith("Showing ")
    assert page["toolTypes"] == ["AI connector", "Open-source code", "Service"]


def test_card_labels_name_the_same_types_as_the_tools_tab(page):
    labels = page["kindLabels"]
    assert [x["kind"] for x in labels] == ["ai connector", "open-source code", "service"]
    for x in labels:
        assert x["card"].lower() == x["table"].lower(), x


DATA = json.loads((ROOT / "static" / "data" / "guide-data.json").read_text(encoding="utf-8"))


def shown_name(name: str) -> str:
    return name.split(":", 1)[1].strip() if name.lower().startswith("unidentifiable:") else name


@pytest.mark.parametrize("key", ["1,42,77,109,221", "78,407,1,72,88,112,219,340"])
def test_every_dot_letter_and_key_line_matches_the_data(page, key):
    ids = [int(i) for i in key.split(",")]
    stories = {s["id"]: s for s in DATA["stories"]}
    used = [{u["entry_point"] for u in stories[i]["uses"]} for i in ids]
    names = {shown_name(n) for u in used for n in u}
    grid = page["grids"][key]
    letters = "ABCDEFGH"[: len(ids)]
    headline = [stories[i]["headline"] or stories[i]["title"] for i in ids]
    # Column i is story ids[i]: its letter, its label, its readout, its key line.
    for i, (letter, label) in enumerate(grid["letters"]):
        assert letter == letters[i]
        assert label == f"{letter}: {headline[i]}, {stories[ids[i]]['outlet']}"
        assert grid["readouts"][i].startswith(f"{letter} {headline[i]} ")
        assert grid["key"][i].startswith(f"{letter} {headline[i]} ")
    # Every source the stories used has one row, and each dot says whether
    # that column's story used that source.
    assert sorted(r["name"] for r in grid["rows"]) == sorted(names)
    for row in grid["rows"]:
        expected = [int(any(shown_name(n) == row["name"] for n in u)) for u in used]
        assert row["dots"] == expected, row["name"]


def test_several_ways_to_get_a_source_show_one_line_each(page):
    ways = page["ways"]
    assert len(ways) == 3
    assert ways[0].startswith("Find it online at leginfo.legislature.ca.gov")
    assert ways[1].startswith("Also available through an official bulk download")
    assert ways[2].startswith("Open States API (bills, votes; free key)")


def test_a_single_story_shows_at_once(page):
    assert page["oneStory"]["buttons"] == 0
    shown = page["oneStory"]["shown"]
    assert shown[0].startswith("Fake Red Curbs Cause Confusion in San Francisco")


def test_results_that_list_tools_link_once_to_the_how_to_start_page(page):
    links = page["startLinks"]
    for key in ("subject", "oneStory", "many", "record", "kind"):
        assert links[key] == ["/start"], key
    assert links["kindNone"] == []
    assert links["nothing"] == []
    assert links["connector"] == ["/start#ai-connector"]
    assert links["code"] == ["/start#open-source-code"]
    assert links["service"] == ["/start#service"]


def test_every_tool_card_links_to_the_part_for_its_type(page):
    parts = {
        "ai connector": "ai-connector",
        "service": "service",
        "open-source code": "open-source-code",
    }
    cards = page["toolStartLinks"]
    assert len(cards) == len(DATA["tools"])
    for tool in cards:
        assert tool["links"] == [f"/start#{parts[tool['kind']]}"], tool
    # Every service goes to the one Service part, whatever its API column says.
    interfaces = {t["ai"] for t in cards if t["kind"] == "service"}
    assert {"api", "both", "none", "not stated"} <= interfaces
