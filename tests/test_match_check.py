"""The server keeps only story numbers and names the page's data knows."""

from __future__ import annotations

import json

import pytest

from app.config import Settings
from app.match import MAX_READING_CHARS, Catalog, check_match, clean_text, name_key, read_json

DATA = Settings().data_path
CATALOG = Catalog.load(DATA)
RAW = json.loads(DATA.read_text(encoding="utf-8"))
POINT = RAW["entry_points"][1]["name"]
TOOL = RAW["tools"][0]["name"]


def match(**fields):
    base = {"kind": "subject", "reading": "r", "stories": [], "entry_points": [], "tool": ""}
    return check_match({**base, **fields}, CATALOG)


def test_catalog_holds_every_story_point_and_tool():
    assert len(CATALOG.stories) == RAW["scope"]["stories"]
    assert len(CATALOG.entry_points) == RAW["scope"]["entry_points"]
    assert len(CATALOG.tools) == RAW["scope"]["tools"]


def test_unknown_story_numbers_are_dropped_and_the_rest_sorted_once():
    out, dropped = match(stories=[42, 1, 99999, 1, -3, True, "1", 1.0])
    assert out["stories"] == [1, 42]
    assert dropped == 5  # 99999, -3, True, "1", 1.0; the repeated 1 is not a drop


def test_a_subject_with_no_known_story_becomes_nothing():
    out, dropped = match(stories=[99999])
    assert out["kind"] == "nothing" and out["stories"] == [] and dropped == 1


def test_names_match_without_case_or_outer_space_and_come_back_as_written():
    out, dropped = match(kind="record", entry_points=[f"  {POINT.upper()} ", POINT, "Made up"])
    assert out["entry_points"] == [POINT]
    assert dropped == 1


@pytest.mark.parametrize("kind", ["record", "tools_for_kind"])
def test_point_kinds_with_no_known_point_become_nothing(kind):
    out, _ = match(kind=kind, entry_points=["Made up"])
    assert out["kind"] == "nothing"


def test_tool_is_checked_and_returned_as_written():
    out, _ = match(kind="tool", tool=TOOL.lower())
    assert out["tool"] == TOOL
    out, dropped = match(kind="tool", tool="Made Up Tool")
    assert out["kind"] == "nothing" and out["tool"] == "" and dropped == 1


def test_fields_of_other_kinds_are_cleared():
    out, _ = match(kind="tool", tool=TOOL, stories=[1], entry_points=[POINT])
    assert out["stories"] == [] and out["entry_points"] == []
    out, _ = match(kind="too_broad", stories=[1], entry_points=[POINT], tool=TOOL)
    assert (out["stories"], out["entry_points"], out["tool"]) == ([], [], "")


@pytest.mark.parametrize("kind", ["Subject", " TOOL ", "weird", None, 3])
def test_kind_is_read_loosely_and_unknown_kinds_become_nothing(kind):
    out, _ = check_match({"kind": kind, "tool": TOOL, "stories": [1]}, CATALOG)
    expected = {"Subject": "subject", " TOOL ": "tool"}.get(kind, "nothing")
    assert out["kind"] == expected


def test_missing_or_wrong_typed_fields_do_not_crash():
    out, _ = check_match({"kind": "subject", "stories": "1, 42", "reading": 7}, CATALOG)
    assert out == {
        "kind": "nothing",
        "reading": "",
        "stories": [],
        "entry_points": [],
        "tool": "",
        "downgraded": True,
    }


def test_reading_is_one_plain_line_cut_at_a_word():
    assert clean_text("  two\nlines\tand   spaces ") == "two lines and spaces"
    long = "word " * 200
    cut = clean_text(long)
    assert len(cut) <= MAX_READING_CHARS + 1 and cut.endswith("…") and "  " not in cut


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ('{"kind": "tool"}', {"kind": "tool"}),
        ('```json\n{"kind": "tool"}\n```', {"kind": "tool"}),
        ("[1]", None),
        ("nothing here", None),
        ("{" * 100000 + "}" * 100000, None),
    ],
)
def test_read_json_takes_the_object_or_nothing(text, expected):
    assert read_json(text) == expected


def test_names_forgive_curly_quotes_and_inner_space_runs_only():
    assert name_key("  Mayor\u2019s  Office\n of \u201cX\u201d ") == 'mayor\'s office of "x"'
    apostrophe = next(n for n in CATALOG.entry_points.values() if "'" in n or "\u2019" in n)
    swap = ("'", "\u2019") if "'" in apostrophe else ("\u2019", "'")
    curly = apostrophe.replace(*swap)
    out, dropped = match(kind="record", entry_points=[curly.replace(" ", "   ", 1)])
    assert out["entry_points"] == [apostrophe] and dropped == 0
    # No fuzzy matching: a missing word or a typo is still unknown.
    out, _ = match(kind="record", entry_points=[POINT[:-1]])
    assert out["kind"] == "nothing"


@pytest.mark.parametrize(
    ("fields", "downgraded"),
    [
        ({"kind": "tool", "tool": "Made Up Tool"}, True),
        ({"kind": "subject", "stories": [99999]}, True),
        ({"kind": "record", "entry_points": ["Made up"]}, True),
        ({"kind": "weird"}, True),
        ({"kind": "nothing"}, False),
        ({"kind": "too_broad"}, False),
        ({"kind": "subject", "stories": [1, 99999]}, False),
    ],
)
def test_a_match_the_server_empties_is_marked_downgraded(fields, downgraded):
    out, _ = match(**fields)
    assert out["downgraded"] is downgraded
    if downgraded:
        assert out["kind"] == "nothing"
