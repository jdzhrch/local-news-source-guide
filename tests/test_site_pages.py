"""Every page of the site: the masthead's four sections, the first person
singular, and the rules every page's copy and links follow. The Method and
Dataset pages have their own tests in tests/test_method_dataset.py."""

from __future__ import annotations

import html
import json
import re
from html.parser import HTMLParser
from itertools import pairwise

import pytest

from app.main import SECTIONS, SECURITY_HEADERS, STATIC

DATA = json.loads((STATIC / "data" / "guide-data.json").read_text(encoding="utf-8"))
SCRIPT = (STATIC / "app.js").read_text(encoding="utf-8")
SITE = ("/", "/sources", "/tools", "/method", "/dataset", "/start", "/start/opencivicquery")
# The section each page belongs to, and how its masthead link is marked:
# "page" on the section itself, "true" on a page inside it.
CURRENT = {
    "/": None,
    "/sources": ("/sources", "page"),
    "/tools": ("/tools", "page"),
    "/method": ("/method", "page"),
    "/dataset": ("/dataset", "page"),
    "/start": ("/tools", "true"),
    "/start/opencivicquery": ("/tools", "true"),
}
SCRIPTED = {"/", "/sources", "/tools", "/method", "/dataset"}
FIRST_PERSON_PLURAL = re.compile(r"\b(we|our|ours|us|ourselves)\b", re.IGNORECASE)


class Page(HTMLParser):
    def __init__(self) -> None:
        super().__init__()
        self.tags: list[tuple[str, dict[str, str]]] = []

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, {k: v or "" for k, v in attrs}))


def tags(text: str) -> list[tuple[str, dict[str, str]]]:
    page = Page()
    page.feed(text)
    return page.tags


def copy_of(text: str) -> str:
    """The words a reader sees, without code blocks and markup."""
    text = re.sub(r"<(pre|code|script|style)\b.*?</\1>", "", text, flags=re.S)
    text = re.sub(r"<head>.*?</head>", "", text, flags=re.S)
    return html.unescape(re.sub(r"<[^>]+>", " ", text))


@pytest.fixture(scope="module")
def site(tmp_path_factory) -> dict[str, str]:
    from dataclasses import replace

    from starlette.testclient import TestClient

    from app.config import Settings
    from app.main import create_app
    from tests.conftest import FakeClient

    folder = tmp_path_factory.mktemp("prompts")
    (folder / "instructions.md").write_text("Test instructions.\n", encoding="utf-8")
    (folder / "knowledge.md").write_text("Test knowledge.\n", encoding="utf-8")
    settings = replace(
        Settings(),
        instructions_path=folder / "instructions.md",
        knowledge_path=folder / "knowledge.md",
    )
    client = TestClient(create_app(settings, client=FakeClient()))
    pages = {}
    for path in SITE:
        response = client.get(path)
        assert response.status_code == 200, path
        for name, value in SECURITY_HEADERS.items():
            assert response.headers[name.lower()] == value, path
        assert response.headers["cache-control"] == "no-cache", path
        pages[path] = response.text
    pages["client"] = client
    return pages


@pytest.mark.parametrize("path", SITE)
def test_every_page_is_complete_and_has_no_tokens_left(site, path):
    assert "{{" not in site[path]
    assert site[path].count("<footer") == 1


@pytest.mark.parametrize("path", SITE)
def test_masthead_has_the_site_name_and_four_sections(site, path):
    header = site[path].split("<header", 1)[1].split("</header>", 1)[0]
    assert '<a href="/" class="home">' in header
    nav = header.split('<nav class="tabs" aria-label="Sections">', 1)[1].split("</nav>", 1)[0]
    found = re.findall(r'<a href="([^"]+)" class="tab"(?: aria-current="(\w+)")?>([^<]+)</a>', nav)
    assert [(href, label) for href, _, label in found] == list(SECTIONS)
    assert [label for _, _, label in found] == ["Sources", "Tools", "Method", "Dataset"]
    marked = [(href, mark) for href, mark, _ in found if mark]
    assert marked == ([CURRENT[path]] if CURRENT[path] else [])


def test_only_the_home_page_uses_the_site_name_as_its_heading(site):
    for path in SITE:
        header = site[path].split("<header", 1)[1].split("</header>", 1)[0]
        assert ('<h1 class="site-name">' in header) == (path == "/"), path


def test_home_page_holds_only_the_question(site):
    home = site["/"]
    assert '<form id="ask-form"' in home and '<div id="result"' in home
    for gone in ('id="stories"', 'id="tools"', 'id="story-list"', 'id="tool-rows"', "#stories"):
        assert gone not in home, gone
    assert home.count('class="panel"') == 1
    # One line under the question says what the guide draws on.
    assert home.count('<p class="basis">') == 1
    assert "So far" not in home


@pytest.mark.parametrize(
    ("path", "title"), [("/method", "How I made this guide"), ("/dataset", "Dataset")]
)
def test_method_and_dataset_have_their_title_and_their_full_text(site, path, title):
    main = site[path].split("<main", 1)[1].split("</main>", 1)[0]
    assert f'<h1 class="page-title">{title}</h1>' in main
    assert f"<title>{title} · " in site[path]
    assert "I am still writing this page." not in site[path]
    assert main.count("<h2") >= 5


@pytest.mark.parametrize("path", SITE)
def test_only_pages_with_tables_or_the_question_load_the_script(site, path):
    assert ("<script" in site[path]) == (path in SCRIPTED)


@pytest.mark.parametrize("path", SITE)
def test_copy_speaks_in_the_first_person_singular(site, path):
    found = FIRST_PERSON_PLURAL.findall(copy_of(site[path]))
    assert found == [], path


def test_script_messages_speak_in_the_first_person_singular():
    strings = re.findall(r'"(?:[^"\\\n]|\\.)*"|`(?:[^`\\]|\\.)*`', SCRIPT)
    found = [s for s in strings if FIRST_PERSON_PLURAL.search(s)]
    assert found == []
    assert "None of the ${guide.data.tools.size} tools in my list says it covers this." in SCRIPT


def test_footer_and_closing_note_use_i(site):
    footer = html.unescape(site["/"].split("<footer", 1)[1].split("</footer>", 1)[0])
    assert "I did not check those claims." in footer
    assert "To add to the data or update it, go to" in footer
    closing = html.unescape(site["/start"].split('<p class="closing">', 1)[1].split("</p>", 1)[0])
    assert closing == "The steps in each example follow that tool’s own guide."


@pytest.mark.parametrize("path", SITE)
def test_page_has_no_dashes_inline_styles_or_inline_scripts(site, path):
    text = site[path]
    assert "—" not in text and "–" not in text
    assert "<style" not in text.lower()
    assert not re.search(r"\sstyle=", text)
    assert not re.search(r"\son[a-z]+=", text)
    for tag in re.findall(r"<script[^>]*>", text):
        assert "src=" in tag, tag
    assert "javascript:" not in text.lower()


def test_script_text_has_no_dashes():
    strings = re.findall(r'"(?:[^"\\\n]|\\.)*"|`(?:[^`\\]|\\.)*`', SCRIPT)
    assert not [s for s in strings if "—" in s or "–" in s]


@pytest.mark.parametrize("path", SITE)
def test_page_copy_uses_curly_apostrophes(site, path):
    assert "'" not in copy_of(site[path])


@pytest.mark.parametrize("path", SITE)
def test_headings_never_skip_a_level(site, path):
    levels = [int(tag[1]) for tag, _ in tags(site[path]) if re.fullmatch(r"h[1-6]", tag)]
    assert levels[0] == 1 and levels.count(1) == 1, levels
    for before, after in pairwise(levels):
        assert after <= before + 1, levels


@pytest.mark.parametrize("path", SITE)
def test_every_local_link_on_the_page_reaches_a_page_or_file(site, path):
    client = site["client"]
    for tag, attrs in tags(site[path]):
        href = attrs.get("href", "") if tag in ("a", "link") else ""
        if not href or href.startswith("http"):
            continue
        target, _, anchor = href.partition("#")
        target = target.split("?", 1)[0]
        if target.startswith("/static/"):
            assert (STATIC / target.removeprefix("/static/")).is_file(), href
        elif target:
            assert target in site, href
            if anchor:
                assert f'id="{anchor}"' in site[target], href
        elif anchor:
            assert f'id="{anchor}"' in site[path], href
    assert client.get("/static/style.css").status_code == 200


@pytest.mark.parametrize("path", SITE)
def test_outside_links_open_in_a_new_tab(site, path):
    for tag, attrs in tags(site[path]):
        if tag == "a" and attrs.get("href", "").startswith("http"):
            assert attrs.get("target") == "_blank", attrs["href"]
            assert attrs.get("rel") == "noopener noreferrer", attrs["href"]


def test_tools_page_counts_each_type_from_the_data(site):
    page = site["/tools"]
    counts = {
        "ai connector": sum(t["kind"] == "ai connector" for t in DATA["tools"]),
        "service": sum(t["kind"] == "service" for t in DATA["tools"]),
        "open-source code": sum(t["kind"] == "open-source code" for t in DATA["tools"]),
        "": len(DATA["tools"]),
    }
    buttons = re.findall(
        r'<button type="button" class="type-button(?: all)?" data-kind="([^"]*)" '
        r'aria-pressed="(\w+)">[^<]+<span class="type-n">(\d+) tools</span></button>',
        page,
    )
    assert {kind: int(n) for kind, _, n in buttons} == counts
    assert [pressed for _, pressed, _ in buttons] == ["false", "false", "false", "true"]
    intro = copy_of(page.split('class="types-intro">', 1)[1].split("</p>", 1)[0])
    assert intro.startswith(f"The {len(DATA['tools'])} tools are of three types")


def test_tools_page_states_a_first_step_for_each_type(site):
    steps = re.findall(
        r'<p class="first-step">(First step: [^<]+)<a href="([^"]+)">', site["/tools"]
    )
    assert [href for _, href in steps] == [
        "/start#ai-connector",
        "/start#service",
        "/start#open-source-code",
    ]
    assert all(text.rstrip().endswith(".") for text, _ in steps)


@pytest.mark.parametrize(
    ("path", "count"), [("/sources", "source-count"), ("/tools", "tool-count")]
)
def test_the_count_above_each_table_is_a_status_a_screen_reader_announces(site, path, count):
    assert f'<p id="{count}" class="count" role="status"></p>' in site[path]


def test_each_source_name_and_tool_name_is_used_once_in_the_data():
    # The pages find a source or a tool by its name, so a second one of the
    # same name would send links and coverage to the wrong row.
    for key in ("entry_points", "tools"):
        names = [item["name"] for item in DATA[key]]
        assert sorted({name for name in names if names.count(name) > 1}) == [], key


def test_tools_column_for_ai_connectors_and_apis_names_both(site):
    assert '<th scope="col">AI connector or API</th>' in site["/tools"]
    assert 'cell("AI connector or API", null,' in SCRIPT
    labels = SCRIPT.split("const AI_LABELS = {", 1)[1].split("};", 1)[0]
    for line in (
        'mcp: "AI connector",',
        'api: "API",',
        'both: "AI connector and API",',
        'none: "No",',
        '"not stated": "Not stated",',
    ):
        assert line in labels, line
    # The Tools page says what an AI connector is before the column uses it.
    tools = site["/tools"]
    assert tools.index("An AI connector is an add-on") < tools.index("AI connector or API</th>")
