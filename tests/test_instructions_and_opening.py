"""The real instructions file and the page's opening guidance agree."""

from __future__ import annotations

import html
import json
import re

from app.config import ROOT
from app.main import STATIC

INSTRUCTIONS = (ROOT / "prompts" / "instructions.md").read_text(encoding="utf-8")

INTRO = (
    "Tell me what you cover or what your story is about. I’ll show which government "
    "sources award-winning San Francisco stories used, and where to get each one."
)
PLACEHOLDER = "Your beat, your story, or the record you need"
# The page's one fixed note: the first footer line.
FOOTER = (
    "The AI model’s match can be wrong. "
    "A tool’s coverage is the tool’s own claim. I did not check those claims."
)
OLD_FOOTER = "we did not test the tools"


def example_questions() -> list[str]:
    section = INSTRUCTIONS.split("## Example questions", 1)[1].split("\n## ", 1)[0]
    return [line[2:] for line in section.splitlines() if line.startswith("- ")]


def test_instructions_have_no_placeholders_left():
    assert "_URL" not in INSTRUCTIONS
    assert "placeholder" not in INSTRUCTIONS.lower()
    assert "Full lists:" not in INSTRUCTIONS


def test_footer_has_the_fixed_note_then_the_four_line_block(make_client):
    client = make_client()
    footers = set()
    pages = ("/", "/sources", "/tools", "/method", "/dataset", "/start", "/start/opencivicquery")
    for path in pages:
        page = client.get(path).text
        footer = html.unescape(page.split("<footer", 1)[1].split("</footer>", 1)[0])
        assert footer.count("<p") == 1
        assert FOOTER in footer
        assert footer.count("<li") == 4
        assert 'https://github.com/jdzhrch/local-news-source-data"' in footer
        assert 'https://github.com/jdzhrch/local-news-source-guide"' in footer
        assert 'https://github.com/jdzhrch/local-news-source-data/issues"' in footer
        assert "This site does not store it." in footer
        assert "every story, source and tool in this guide is in" in footer
        assert OLD_FOOTER not in html.unescape(page).lower()
        footers.add(footer)
    # Every page carries the same footer.
    assert len(footers) == 1


def test_page_has_no_other_explanatory_notes(make_client):
    page = html.unescape(make_client().get("/").text)
    body = page.split("<footer", 1)[0]
    # The footer is the only place for these; nothing above it repeats them.
    for gone in (
        "Anthropic",
        "privacy",
        "own statement",
        "own claim",
        "did not test",
        "did not check",
        "does not store",
        "Open a story",
        "tools-method",
    ):
        assert gone not in body, gone


def test_reading_says_only_how_the_question_was_read():
    rule = next(line for line in INSTRUCTIONS.splitlines() if line.startswith("- `reading`:"))
    assert "says only how you read the question" in rule
    assert "I read this as tools for court records." in rule
    assert "does not hold the fact itself" not in INSTRUCTIONS
    assert "it adds this in no other case" in INSTRUCTIONS
    # In the examples, only a request to rate a tool gets the rating clause.
    section = INSTRUCTIONS.split("## Example matches", 1)[1]
    lines = [line for line in section.splitlines() if line.strip()]
    for question, match in zip(lines[::2], lines[1::2], strict=True):
        assert question.startswith("Reporter: ")
        reading = json.loads(match)["reading"]
        asks_rating = " good" in question or " best" in question
        assert ("does not rate tools" in reading) == asks_rating, question
        assert "own claim" not in reading and "own statement" not in reading


def test_page_opens_with_the_approved_guidance(make_client):
    page = html.unescape(make_client().get("/").text)
    assert INTRO in page
    assert f'placeholder="{PLACEHOLDER}"' in page
    questions = example_questions()
    assert len(questions) == 4
    buttons = re.findall(
        r'<button type="button" class="example" data-question="([^"]*)">([^<]*)</button>', page
    )
    # Each example shows a short label and carries exactly one of the
    # instructions' examples, in order, so a click sends the question as written.
    assert [question for question, _ in buttons] == questions
    assert all(0 < len(label) < 30 for _, label in buttons)
    assert "What are you covering?" in page
    assert "What do you cover?" not in page


def test_instructions_story_count_matches_the_data():
    scope = json.loads((STATIC / "data" / "guide-data.json").read_text(encoding="utf-8"))["scope"]
    counts = re.findall(r"Section 2 lists (\d+) stories", INSTRUCTIONS)
    counts += re.findall(r"nearly all (\d+) stories", INSTRUCTIONS)
    counts += re.findall(r"\bNone of the (\d+)\b", INSTRUCTIONS)
    assert len(counts) == 3
    assert set(counts) == {str(scope["stories"])}


def test_instructions_ask_for_matching_only():
    # The page builds the answer, so the instructions carry no reply shapes.
    for gone in ("[[follow-ups]]", "[[stories", "## Shape of a reply", "Markdown renders"):
        assert gone not in INSTRUCTIONS
    assert "outside San Francisco" in INSTRUCTIONS


def test_example_matches_use_known_numbers_and_names():
    data = json.loads((STATIC / "data" / "guide-data.json").read_text(encoding="utf-8"))
    ids = {s["id"] for s in data["stories"]}
    points = {p["name"] for p in data["entry_points"]}
    tools = {t["name"] for t in data["tools"]}
    section = INSTRUCTIONS.split("## Example matches", 1)[1]
    examples = [json.loads(line) for line in section.splitlines() if line.startswith("{")]
    assert {e["kind"] for e in examples} >= {"subject", "record", "tool", "nothing"}
    for example in examples:
        assert set(example["stories"]) <= ids
        assert set(example["entry_points"]) <= points
        assert example["tool"] == "" or example["tool"] in tools


def test_page_script_has_no_regex_lookbehind():
    # Safari before 16.4 cannot parse a lookbehind, and one parse error stops
    # the whole page script.
    script = (ROOT / "static" / "app.js").read_text(encoding="utf-8")
    assert "(?<=" not in script
    assert "(?<!" not in script


def test_scope_reads_as_san_francisco_so_far_with_tools_not_city_bound(make_client):
    page = html.unescape(make_client().get("/").text)
    assert "San Francisco is the first city in the guide. More cities are coming." in page
    assert "The" in page and "tools are not limited to San Francisco." in page
    assert "So far: " in page
    for gone in ("San Francisco only", "for now", "stories only"):
        assert gone not in page, gone
    assert "stories only" not in INSTRUCTIONS
