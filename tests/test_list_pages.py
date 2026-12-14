"""The Sources and Tools pages, run in jsdom under Node against the real data
file: every row and every opened row checked against the data, the filters,
the type buttons, and links between the two pages. Also the home page, which
sends its section addresses on to these pages.

Needs Node and jsdom, like tests/test_card.py, and is skipped without them.
"""

from __future__ import annotations

import json
import os
import subprocess

import pytest

from app.config import ROOT
from tests.test_card import JSDOM, NODE

pytestmark = pytest.mark.skipif(not (NODE and JSDOM), reason="needs Node and jsdom")

HARNESS = ROOT / "tests" / "pages_harness.js"
DATA = json.loads((ROOT / "static" / "data" / "guide-data.json").read_text(encoding="utf-8"))
POINTS = {p["name"]: p for p in DATA["entry_points"]}
STORIES = {s["id"]: s for s in DATA["stories"]}
TOOLS = {t["name"]: t for t in DATA["tools"]}
KIND_LABELS = {
    "system": "Database or search system",
    "agency website": "Agency website",
    "records request": "Records request",
    "press office": "Press office",
    "meetings": "Meetings",
    "court": "Court records",
    "unidentifiable": "Not identified",
}
TOOL_TYPES = {
    "ai connector": "AI connector",
    "service": "Service",
    "open-source code": "Open-source code",
}
PARTS = {
    "ai connector": "ai-connector",
    "service": "service",
    "open-source code": "open-source-code",
}


def shown_name(name: str) -> str:
    return name.split(":", 1)[1].strip() if name.lower().startswith("unidentifiable:") else name


SHOWN = {shown_name(name): point for name, point in POINTS.items()}


@pytest.fixture(scope="module")
def pages() -> dict:
    env = {**os.environ, "ROOT": str(ROOT), "JSDOM_REQUIRE": JSDOM}
    done = subprocess.run(
        [NODE, str(HARNESS)], capture_output=True, text=True, env=env, timeout=180
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


def tools_of(point: dict) -> set[str]:
    return set(point["tools_named"]) | set(point["tools_class"])


# ---- Sources -----------------------------------------------------------------


def test_sources_list_every_entry_point_once(pages):
    rows = pages["sources"]["rows"]
    assert pages["sources"]["count"] == f"Showing {len(POINTS)} of {len(POINTS)} sources"
    assert sorted(r["name"] for r in rows) == sorted(SHOWN)
    assert len({r["id"] for r in rows}) == len(rows)


def test_each_source_row_shows_its_type_route_and_counts(pages):
    for row in pages["sources"]["rows"]:
        point = SHOWN[row["name"]]
        level = "other local government" if point["level"] == "other local" else point["level"]
        assert row["type"] == f"{KIND_LABELS[point['kind']]}, {level}", row
        assert row["stories"] == str(len(point["stories"])), row
        assert row["tools"] == str(len(tools_of(point))), row
        assert row["where"].strip(), row


def test_sources_go_from_most_used_to_least_with_unidentified_last(pages):
    rows = pages["sources"]["rows"]
    unnamed = [i for i, r in enumerate(rows) if r["type"].startswith("Not identified")]
    assert unnamed == list(range(len(rows) - len(unnamed), len(rows)))
    assert len(unnamed) == sum(p["kind"] == "unidentifiable" for p in DATA["entry_points"])
    for part in (rows[: len(rows) - len(unnamed)], rows[len(rows) - len(unnamed) :]):
        counts = [int(r["stories"]) for r in part]
        assert counts == sorted(counts, reverse=True)
    assert pages["sources"]["tiesInOrder"]
    # The two most used identified sources, as the data has them today.
    assert int(rows[0]["stories"]) == max(
        len(p["stories"]) for p in DATA["entry_points"] if p["kind"] != "unidentifiable"
    )


def test_source_type_filter_has_every_kind_and_filters_the_rows(pages):
    options = pages["sources"]["kindOptions"]
    assert options[0] == ["", "Any type"]
    assert dict(options[1:]) == KIND_LABELS
    assert options[-1] == ["unidentifiable", "Not identified"]
    for kind, shown in pages["sources"]["byKind"].items():
        n = sum(p["kind"] == kind for p in DATA["entry_points"])
        assert shown["count"] == f"Showing {n} of {len(POINTS)} sources"
        assert all(t.startswith(KIND_LABELS[kind] + ",") for t in shown["types"])


def test_source_search_reaches_the_stories_and_combines_with_the_type(pages):
    found = pages["sources"]["search"]
    assert found["count"] == f"Showing {len(found['names'])} of {len(POINTS)} sources"
    assert "California Legislative Information" in found["names"]
    for name in found["names"]:
        point = SHOWN[name]
        text = " ".join(STORIES[i]["headline"] for i in point["stories"]).replace("\xa0", " ")
        assert "hot dog" in text.lower(), name
    assert pages["sources"]["searchAndKind"] == [
        n for n in found["names"] if SHOWN[n]["kind"] == "press office"
    ]


def test_source_search_reaches_what_each_tool_leaves_out(pages):
    searches = pages["sources"]["limitSearch"]
    assert len(searches) == sum(len(p.get("tool_limits") or []) for p in DATA["entry_points"])
    # An opened source shows what a tool leaves out only beside a tool it lists.
    listed = [s for s in searches if s["tool"] in tools_of(POINTS[s["source"]])]
    assert listed
    for search in listed:
        assert shown_name(search["source"]) in search["found"], search


def test_source_search_reaches_how_each_story_got_its_records(pages):
    searches = pages["sources"]["obtainedSearch"]
    assert {s["raw"] for s in searches} >= {"told to reporter", "archive visit"}
    for search in searches:
        expected = {
            shown_name(point["name"])
            for point in DATA["entry_points"]
            for story_id in point["stories"]
            for use in STORIES[story_id]["uses"]
            if use["entry_point"] == point["name"]
            for record in use["sources"]
            if isinstance(record, dict) and record.get("obtained") == search["raw"]
        }
        assert expected, search["raw"]
        assert expected <= set(search["found"]), search["words"]


@pytest.mark.parametrize("page", ["sources", "tools"])
def test_search_treats_straight_and_curly_apostrophes_as_one(pages, page):
    found = pages["apostrophes"][page]
    # A row that writes the word with a straight apostrophe and a row that
    # writes it with a right quote: the query finds both, typed with the
    # straight apostrophe, the left quote or the right quote.
    for quote, names in found["added"].items():
        assert sorted(names) == ["Added curly", "Added straight"], quote
    # A word the real data writes with a right quote finds the same rows
    # whichever quote the query uses.
    real = found["real"]
    assert set(real) == {"'", "\u2018", "\u2019"}
    assert real["\u2019"]
    assert real["'"] == real["\u2018"] == real["\u2019"]


def test_filters_announce_the_count_and_leave_focus_on_the_control(pages):
    assert pages["sources"]["afterTyping"] == {"focused": True, "role": "status"}
    assert all(b["focused"] for b in pages["tools"]["byType"])
    assert pages["tools"]["priceFocused"] is True
    assert pages["tools"]["countRole"] == "status"


@pytest.mark.parametrize("page", ["sources", "tools"])
def test_every_cell_holds_its_column_name_for_a_narrow_screen(pages, page):
    assert pages[page]["labelErrors"] == []


@pytest.mark.parametrize(("page", "key"), [("sources", "entry_points"), ("tools", "tools")])
def test_a_name_like_another_rows_opened_row_keeps_every_id_unique(pages, page, key):
    assert pages["detailNames"][page] == {"rows": len(DATA[key]) + 1, "duplicates": []}


def test_every_source_name_is_a_button_that_opens_the_row_under_it(pages):
    for toggle in pages["sources"]["toggles"]:
        assert toggle == {
            "tag": "BUTTON",
            "type": "button",
            "expanded": "false",
            "controls": True,
            "hidden": True,
        }
    assert pages["sources"]["firstOpen"] == ["true", False]
    assert pages["sources"]["firstClosed"] == ["false", True]


def test_an_opened_source_shows_its_stories_needs_and_records(pages):
    rows = {r["id"]: r for r in pages["sources"]["rows"]}
    for detail in pages["sources"]["details"]:
        point = SHOWN[rows[detail["id"]]["name"]]
        assert detail["headings"][0] == "Stories that used it"
        assert [s["headline"] for s in detail["stories"]] == [
            STORIES[i]["headline"] or STORIES[i]["title"] for i in point["stories"]
        ]
        for shown, story_id in zip(detail["stories"], point["stories"], strict=True):
            uses = [u for u in STORIES[story_id]["uses"] if u["entry_point"] == point["name"]]
            assert shown["needs"] == [n for u in uses for n in u["needs"]], point["name"]
            # Each record line is the record's name, then how the story got it.
            records = [s["source"] for u in uses for s in u["sources"] if s["source"]]
            for record, line in zip(records, shown["records"], strict=True):
                assert line.startswith(f"Record: {record}"), (record, line)


def test_an_opened_source_lists_the_tools_that_name_it_then_its_kind(pages):
    rows = {r["id"]: r for r in pages["sources"]["rows"]}
    with_tools = 0
    for detail in pages["sources"]["details"]:
        point = SHOWN[rows[detail["id"]]["name"]]
        named = set(point["tools_named"])
        same_kind = set(point["tools_class"]) - named
        if point["kind"] == "unidentifiable":
            assert detail["named"] is None and detail["sameKind"] is None and detail["none"] is None
            continue
        if not named and not same_kind:
            assert detail["none"] == (
                f"None of the {len(DATA['tools'])} tools in my list says it covers this."
            )
            continue
        with_tools += 1
        assert {name for name, _ in detail["named"] or []} == named
        assert {name for name, _ in detail["sameKind"] or []} == same_kind
        for _, href in [*(detail["named"] or []), *(detail["sameKind"] or [])]:
            assert href.startswith("/tools#tool-"), href
    assert with_tools == sum(1 for p in DATA["entry_points"] if tools_of(p))


def test_a_link_to_a_source_row_opens_it(pages):
    assert pages["sourceHash"] == {"expanded": "true", "focused": True, "open": True}


# ---- Tools -------------------------------------------------------------------


def test_tools_list_every_tool_and_names_open_details_instead_of_leaving(pages):
    tools = pages["tools"]
    assert tools["count"] == f"Showing {len(TOOLS)} of {len(TOOLS)} tools"
    assert sorted(r["name"] for r in tools["rows"]) == sorted(TOOLS)
    assert all(r["linksInName"] == 0 for r in tools["rows"])
    assert {r["type"] for r in tools["rows"]} == set(TOOL_TYPES.values())


def test_type_buttons_filter_the_table_one_type_at_a_time(pages):
    tools = pages["tools"]
    assert tools["pressedAtStart"] == ["false", "false", "false", "true"]
    by_type = tools["byType"]
    assert [b["kind"] for b in by_type] == ["ai connector", "service", "open-source code", ""]
    for i, b in enumerate(by_type):
        assert b["pressed"] == ["true" if j == i else "false" for j in range(4)]
        if b["kind"]:
            n = sum(t["kind"] == b["kind"] for t in DATA["tools"])
            assert b["count"] == f"Showing {n} of {len(TOOLS)} tools"
            assert b["types"] == [TOOL_TYPES[b["kind"]]]
        else:
            assert b["count"] == f"Showing {len(TOOLS)} of {len(TOOLS)} tools"
    n = sum(t["kind"] == "service" and t["price_category"] == "free" for t in DATA["tools"])
    assert len(tools["serviceFree"]) == n
    assert set(map(tuple, tools["serviceFree"])) == {("Service", "Free")}
    assert tools["afterAll"] == f"Showing {len(TOOLS)} of {len(TOOLS)} tools"


def test_each_type_sits_beside_its_first_step_and_its_part_of_how_to_start(pages):
    for t in pages["tools"]["types"]:
        assert t["kind"] == t["button"]
        assert [href for _, href in t["links"]] == [f"/start#{PARTS[t['kind']]}"]


def test_an_opened_tool_shows_its_sources_first_step_and_website(pages):
    rows = {r["id"]: r for r in pages["tools"]["rows"]}
    for detail in pages["tools"]["details"]:
        tool = TOOLS[rows[detail["id"]]["name"]]
        named = {
            shown_name(p["name"]) for p in DATA["entry_points"] if tool["name"] in p["tools_named"]
        }
        same_kind = {
            shown_name(p["name"])
            for p in DATA["entry_points"]
            if tool["name"] in p["tools_class"] and tool["name"] not in p["tools_named"]
        }
        assert {n for n, _ in detail["named"] or []} == named, tool["name"]
        assert {n for n, _ in detail["sameKind"] or []} == same_kind, tool["name"]
        if not named and not same_kind:
            assert detail["none"] == (
                "No source in this guide is named by it or belongs to a group it says it covers."
            )
        for _, href in [*(detail["named"] or []), *(detail["sameKind"] or [])]:
            assert href.startswith("/sources#source-"), href
        assert [href for _, href in detail["start"]] == [f"/start#{PARTS[tool['kind']]}"]
        # The link is the data's address as the browser writes it, such as
        # with a slash after a bare host name.
        url, target, rel = detail["official"]
        assert url.rstrip("/") == tool["url"].rstrip("/"), tool["name"]
        assert (target, rel) == ("_blank", "noopener noreferrer")


def test_a_link_to_a_tool_row_opens_it(pages):
    assert pages["toolHash"] == {"expanded": "true", "focused": True}


def test_links_between_the_two_pages_open_the_row_they_name(pages):
    links = pages["crossLinks"]
    assert links["wrong"] == []
    claims = sum(len(tools_of(p)) for p in DATA["entry_points"] if p["kind"] != "unidentifiable")
    assert links["toTools"] == claims
    assert links["toSources"] == sum(len(tools_of(p)) for p in DATA["entry_points"])
    assert len(links["followed"]) == 2
    for followed in links["followed"]:
        assert followed["opened"] == [followed["words"]], followed


def test_home_page_section_addresses_lead_to_the_list_pages(pages):
    # Each entry is where the page went and whether it replaced the address.
    assert pages["moved"] == {
        "load": {
            "#stories": [["/sources", True]],
            "#tools": [["/tools", True]],
            "#ask": [],
            "": [],
        },
        "inPage": {"#ask": [], "#tools": [["/tools", True]], "#stories": [["/sources", True]]},
    }


def test_card_labels_name_the_same_types_as_the_tools_page(pages):
    labels = pages["tools"]["kindLabels"]
    assert [x["kind"] for x in labels] == ["ai connector", "open-source code", "service"]
    for x in labels:
        assert x["card"].lower() == x["table"].lower(), x


def test_no_id_is_used_twice_with_every_row_open(pages):
    assert pages["sources"]["duplicateIds"] == []
    assert pages["tools"]["duplicateIds"] == []


def test_a_link_to_a_row_the_filters_hide_clears_them_and_opens_it(pages):
    assert pages["toolHidden"] == {
        "shown": True,
        "expanded": "true",
        "count": f"Showing {len(TOOLS)} of {len(TOOLS)} tools",
        "search": "",
        "pressed": ["false", "false", "false", "true"],
    }
    assert pages["sourceHidden"] == {"shown": True, "expanded": "true", "kind": ""}


def test_names_that_make_the_same_id_get_the_first_free_number(pages):
    assert pages["ids"]["list"] == ["tool-x", "tool-x-2", "tool-x-2-2", "tool-"]
    assert pages["ids"]["byName"] == [["X", "tool-x-2"], ["X 2", "tool-x-2-2"], ["!!", "tool-"]]
