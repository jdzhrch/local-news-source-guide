"""The How to start page and the OpenCivicQuery session page: served safely,
numbers from the data, one part per tool type, walkthrough intact."""

from __future__ import annotations

import html
import json
import re
from html.parser import HTMLParser
from itertools import pairwise

import pytest

from app import main
from app.config import ROOT
from app.main import SECURITY_HEADERS, STATIC
from scripts import copy_walkthrough

DATA = json.loads((STATIC / "data" / "guide-data.json").read_text(encoding="utf-8"))
SESSION = "/start/opencivicquery"
PAGES = ("/start", SESSION)
# One part per type in the Tools list, in the order the page shows them.
PARTS = {
    "ai-connector": "AI connector",
    "service": "Service",
    "open-source-code": "Open-source code",
}
# Every number written into the How to start page's own text: dates, the
# examples' figures, file numbers, "Way 1" and "Way 2". The counts come from
# the data and are added to these.
FIXED_NUMBERS = {1, 2, 10, 12, 13, 500, 2026, 78701, 261104, 1040721507408}


class Page(HTMLParser):
    """Collects tags with their attributes, in order."""

    def __init__(self) -> None:
        super().__init__()
        self.tags: list[tuple[str, dict[str, str]]] = []

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, {k: v or "" for k, v in attrs}))

    def all(self, tag: str) -> list[dict[str, str]]:
        return [attrs for name, attrs in self.tags if name == tag]


def parse(text: str) -> Page:
    page = Page()
    page.feed(text)
    return page


def plain(text: str) -> str:
    text = html.unescape(re.sub(r"<[^>]+>", "", text))
    return re.sub(r"\s+", " ", text)


def body(text: str) -> str:
    """The page between the masthead and the footer."""
    return text.split("<main", 1)[1].split("</main>", 1)[0]


def part(text: str, part_id: str) -> str:
    return text.split(f'<section id="{part_id}"', 1)[1].split("</section>", 1)[0]


def expected_counts(data: dict) -> dict[str, int]:
    tools = data["tools"]
    services = [t for t in tools if t["kind"] == "service"]
    return {
        "all": len(tools),
        "connector": sum(t["kind"] == "ai connector" for t in tools),
        "service": len(services),
        "api": sum(t["ai_interface"] in ("api", "both") for t in services),
    }


def assert_numbers(start: str, session: str, n: dict[str, int]) -> None:
    text = plain(body(start))
    assert f"The Tools list has {n['all']} tools of three types." in text
    assert f"{n['api']} of the {n['service']} services also offer an API," in text
    assert f"It is one of the {n['connector']} connectors in the list." in text
    # No other number on the page, so no count is written in by hand.
    numbers = {int(x) for x in re.findall(r"\b\d+\b", text)}
    assert numbers == FIXED_NUMBERS | set(n.values())
    intro = plain(session.split('class="intro">', 1)[1].split("</p>", 1)[0])
    assert intro == (
        "OpenCivicQuery was built by the author of this guide. "
        f"It is one of the {n['connector']} connectors in the list. "
        "The session below is real and ran on Dec. 12, 2026."
    )


@pytest.fixture
def start(make_client):
    response = make_client().get("/start")
    assert response.status_code == 200
    return response


@pytest.fixture
def session(make_client):
    response = make_client().get(SESSION)
    assert response.status_code == 200
    return response


@pytest.mark.parametrize("path", PAGES)
def test_pages_are_served_with_the_security_headers(make_client, path):
    response = make_client().get(path)
    assert response.status_code == 200
    for name, value in SECURITY_HEADERS.items():
        assert response.headers[name.lower()] == value
    assert response.headers["cache-control"] == "no-cache"
    assert "{{" not in response.text


def test_numbers_on_the_pages_follow_the_data(start, session):
    assert_numbers(start.text, session.text, expected_counts(DATA))


def test_numbers_change_when_the_tool_list_changes(make_client, monkeypatch):
    data = json.loads(json.dumps(DATA))
    data["tools"] = data["tools"][:-7] + [
        {"name": "Extra", "kind": "service", "ai_interface": "api"},
        {"name": "Extra 2", "kind": "ai connector", "ai_interface": "mcp"},
    ]
    monkeypatch.setattr(main, "guide_data", lambda: data)
    client = make_client()
    assert_numbers(client.get("/start").text, client.get(SESSION).text, expected_counts(data))
    assert expected_counts(data) != expected_counts(DATA)


def test_parts_match_the_types_in_the_tools_list(start, client):
    home = client.get("/").text
    select = home.split('<select id="tool-kind">', 1)[1].split("</select>", 1)[0]
    types = re.findall(r'<option value="[^"]+">([^<]+)</option>', select)
    assert sorted(types) == sorted(PARTS.values())
    order = [start.text.index(f'<section id="{part_id}"') for part_id in PARTS]
    assert order == sorted(order)
    for part_id, label in PARTS.items():
        assert re.search(rf'<h2 id="{part_id}-title">{re.escape(label)}</h2>', start.text)


def test_table_has_one_row_per_type_and_no_counts(start):
    table = start.text.split('<table class="start-types">', 1)[1].split("</table>", 1)[0]
    head = re.findall(r'<th scope="col">([^<]+)</th>', table)
    assert head == ["Type", "What it is", "Do you need to code?", "What you need"]
    rows = re.findall(r"<tr>(.*?)</tr>", table.split("<tbody>", 1)[1], flags=re.S)
    assert len(rows) == 3
    for row, (part_id, label) in zip(rows, PARTS.items(), strict=True):
        assert f'<a href="#{part_id}">{label}</a>' in row
        assert row.count("<td ") == 3
    assert not re.search(r"\d", plain(table))


def test_each_part_has_the_same_shape(start):
    steps = {
        "ai-connector": ["Steps for any connector that runs on the web"],
        "service": ["Way 1: use the website", "Way 2: get records as rows of data, through an API"],
        "open-source-code": ["Steps for any open-source tool"],
    }
    examples = {
        "ai-connector": ["OpenCivicQuery in Claude"],
        "service": ["Census Reporter", "Shovels"],
        "open-source-code": ["the congress package for R"],
    }
    for part_id in PARTS:
        text = part(start.text, part_id)
        assert text.count('<p class="before-title">Before you start:</p>') == 1
        labels = re.findall(r'<span class="need-label">([^<]+)</span>', text)
        assert labels == ["Code:", "Account:", "Install:"]
        assert re.findall(r"<h3>([^<]+)</h3>", text) == steps[part_id]
        boxes = re.findall(r'<div class="example">(.*?)</div>', text, flags=re.S)
        assert [re.search(r"<h4>Example: ([^<]+)</h4>", b).group(1) for b in boxes] == (
            examples[part_id]
        )
        for box in boxes:
            assert box.strip().startswith("<h4>")
            assert '<ol class="steps">' in box
            # The last line of each example is its official guide.
            assert re.search(r'<p class="guide-link">Official guides?: [^\n]*</p>\s*$', box)
        # The general steps come before the example, and each way before its own.
        marks = [(text.index(f"<h3>{h}</h3>"), "steps") for h in steps[part_id]]
        marks += [(m.start(), "example") for m in re.finditer(r'<div class="example">', text)]
        assert [kind for _, kind in sorted(marks)] == ["steps", "example"] * len(steps[part_id])
        assert text.index('class="before-title"') < min(marks)[0]


def test_connector_part_links_to_the_session_and_holds_no_walkthrough(start):
    text = part(start.text, "ai-connector")
    assert f'<a href="{SESSION}">One real session with OpenCivicQuery</a>' in text
    assert "See the whole session, with five questions and a screenshot of every step:" in text
    assert "<img" not in start.text
    assert "OpenCivicQuery walkthrough" not in start.text


def test_connector_example_ends_with_the_install_instructions(start):
    box = (
        part(start.text, "ai-connector").split('<div class="example">', 1)[1].split("</div>", 1)[0]
    )
    lines = re.findall(r'<p class="guide-link">(.*?)</p>', box)
    assert lines[-1] == (
        'Official guide: <a href="https://github.com/jdzhrch/Open-Civic-Query#install" '
        'target="_blank" rel="noopener noreferrer">OpenCivicQuery’s install instructions</a>'
    )
    assert lines[0].startswith("See the whole session,")


def test_session_page_has_its_title_back_link_and_disclosure_in_order(session):
    text = body(session.text)
    assert "<title>One real session with OpenCivicQuery · " in session.text
    title = text.index('<h1 class="page-title">One real session with OpenCivicQuery</h1>')
    back = text.index('<a href="/start#ai-connector">Back to How to start using a tool</a>')
    intro = text.index('class="intro"')
    walkthrough = text.index('<div class="walkthrough">')
    assert title < back < intro < walkthrough


def test_every_image_is_in_the_repo_with_its_size_alt_and_lazy_loading(session, client):
    images = parse(session.text).all("img")
    assert len(images) == len(re.findall(r"!\[", copy_walkthrough.MARKDOWN_OUT.read_text()))
    for img in images:
        assert img["src"].startswith("/static/walkthrough/")
        path = STATIC / img["src"].removeprefix("/static/")
        assert path.is_file(), img["src"]
        width, height = copy_walkthrough.image_size(path.read_bytes())
        assert (img["width"], img["height"]) == (str(width), str(height))
        assert img["loading"] == "lazy"
        assert img["alt"].strip()
        assert client.get(img["src"]).status_code == 200


@pytest.mark.parametrize("path", PAGES)
def test_every_local_link_on_the_page_reaches_a_page_or_file(make_client, path):
    client = make_client()
    pages = {p: client.get(p).text for p in ("/", *PAGES)}
    for a in parse(pages[path]).all("a"):
        href = a["href"]
        if href.startswith("/static/"):
            assert (STATIC / href.removeprefix("/static/")).is_file(), href
            assert client.get(href).status_code == 200
        elif href.startswith("/"):
            target, _, anchor = href.partition("#")
            assert target in pages, href
            if anchor:
                assert f'id="{anchor}"' in pages[target], href
        elif href.startswith("#"):
            assert f'id="{href[1:]}"' in pages[path], href


def test_screenshot_folder_holds_only_what_the_walkthrough_uses():
    text = copy_walkthrough.MARKDOWN_OUT.read_text(encoding="utf-8")
    used = set(copy_walkthrough.referenced_images(text))
    held = {p.name for p in copy_walkthrough.IMAGES_OUT.iterdir() if not p.name.startswith(".")}
    assert held == used


def test_walkthrough_html_matches_the_copied_markdown(session):
    text = copy_walkthrough.MARKDOWN_OUT.read_text(encoding="utf-8")
    sizes = {
        name: copy_walkthrough.image_size((copy_walkthrough.IMAGES_OUT / name).read_bytes())
        for name in copy_walkthrough.referenced_images(text)
    }
    fragment = copy_walkthrough.render(text, sizes)
    assert copy_walkthrough.HTML_OUT.read_text(encoding="utf-8") == fragment
    assert fragment.rstrip("\n") in session.text
    # The walkthrough's title sits under the page's own title.
    title = session.text.index('<h1 class="page-title">')
    assert session.text.index("<h2>OpenCivicQuery walkthrough") > title


@pytest.mark.parametrize("path", PAGES)
def test_headings_never_skip_a_level(make_client, path):
    levels = [
        int(tag[1])
        for tag, _ in parse(make_client().get(path).text).tags
        if re.fullmatch(r"h[1-6]", tag)
    ]
    assert levels[0] == 1 and levels.count(1) == 1
    for before, after in pairwise(levels):
        assert after <= before + 1, levels
    if path == SESSION:
        assert levels == [1, 2] + [3] * (len(levels) - 2)


@pytest.mark.parametrize("path", ["/", *PAGES])
def test_page_has_no_dashes_inline_styles_or_inline_scripts(make_client, path):
    text = make_client().get(path).text
    assert "—" not in text and "–" not in text
    assert "<style" not in text.lower()
    assert not re.search(r"\sstyle=", text)
    assert not re.search(r"\son[a-z]+=", text)
    for tag in re.findall(r"<script[^>]*>", text):
        assert "src=" in tag, tag
    assert "javascript:" not in text.lower()


def test_the_old_api_command_does_not_come_back(start):
    for gone in ("curl", "X-API-Key"):
        assert gone not in start.text, gone


def test_each_command_sits_in_its_own_block_under_its_step(start):
    text = body(start.text)
    commands = [html.unescape(c) for c in re.findall(r"<pre><code>([^<]+)</code></pre>", text)]
    assert commands == [
        "https://opencivicquery-1040721507408.us-west1.run.app/mcp",
        "Where does San Francisco's proposed ordinance on evictions due to nuisance "
        "(file 261104) stand at the Board of Supervisors, and who sponsored it?",
        '=SHOVELS_PERMITS_BY_GEO("78701")',
        "install.packages('congress')",
        "Sys.setenv(CONGRESS_KEY='yourkey')",
        "library(congress)",
        "cong_nomination(limit = 10)",
    ]
    # Every block sits inside a numbered step.
    steps = re.findall(r'<ol class="steps">(.*?)</ol>', text, flags=re.S)
    assert text.count("<pre>") == sum(s.count("<pre>") for s in steps)


@pytest.mark.parametrize("path", PAGES)
def test_page_copy_uses_curly_apostrophes(make_client, path):
    text = make_client().get(path).text
    text = re.sub(r"<(pre|code)>.*?</\1>", "", text, flags=re.S)
    text = re.sub(r"<[^>]+>", "", text)
    assert "'" not in html.unescape(text)


@pytest.mark.parametrize("path", PAGES)
def test_nav_leads_back_to_the_home_sections(make_client, path):
    client = make_client()
    page = client.get(path).text
    home = client.get("/").text
    script = (STATIC / "app.js").read_text(encoding="utf-8")
    tabs = re.search(r"showTab\(id\) \{\s*const target = \[([^\]]+)\]", script).group(1)
    nav = page.split('<nav class="tabs"', 1)[1].split("</nav>", 1)[0]
    links = dict(re.findall(r'<a href="([^"]+)"[^>]*>([^<]+)</a>', nav))
    assert links == {"/#stories": "Stories", "/#tools": "Tools", "/start": "How to start"}
    current = "page" if path == "/start" else "true"
    assert f'<a href="/start" class="tab" aria-current="{current}">How to start</a>' in nav
    for href in ("/#stories", "/#tools"):
        section = href.removeprefix("/#")
        assert f'<section id="{section}"' in home
        assert f'"{section}"' in tabs
    assert '<a href="/" class="tab home">' in page
    assert '<a href="/start" class="tab">How to start</a>' in home


def test_home_links_to_start_once_near_the_tools_table(client):
    home = client.get("/").text
    tools = home.split('<section id="tools"', 1)[1].split("</section>", 1)[0]
    assert tools.count('<a href="/start">How to start using a tool</a>') == 1


def test_parts_have_ids_the_result_card_links_to(start):
    script = (STATIC / "app.js").read_text(encoding="utf-8")
    for part_id in PARTS:
        assert f'<section id="{part_id}"' in start.text
        assert f'"{part_id}"' in script


@pytest.mark.parametrize("path", PAGES)
def test_outside_links_open_like_the_home_page_tool_links(make_client, path):
    for a in parse(make_client().get(path).text).all("a"):
        if a["href"].startswith("http"):
            assert a.get("target") == "_blank", a["href"]
            assert a.get("rel") == "noopener noreferrer", a["href"]


@pytest.mark.parametrize("path", PAGES)
def test_page_is_complete_without_a_script(make_client, path):
    assert "<script" not in make_client().get(path).text


def test_start_page_reads_in_order(start):
    order = [start.text.index(f'<section id="{part_id}"') for part_id in PARTS]
    assert start.text.index("start-types") < order[0]
    assert start.text.index('class="closing"') > order[-1]


def test_server_refuses_to_start_without_the_walkthrough(make_client, monkeypatch, tmp_path):
    monkeypatch.setattr(main, "WALKTHROUGH", tmp_path / "missing.html")
    with pytest.raises(FileNotFoundError, match="copy_walkthrough"):
        make_client()


def test_root_has_no_local_paths():
    for path in (ROOT / "templates").glob("*.html"):
        assert "/Users/" not in path.read_text(encoding="utf-8"), path
