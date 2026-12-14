"""The Method and Dataset pages, the home page's line on what the guide draws
on, and the footer.

Every number in the Method page's figures and text is counted again here from
static/data/guide-data.json, apart from app/figures.py, and checked against
the page. The counts that only the data repository holds (the award steps
before the stories, the row counts of its files, the example story's rows)
are checked against that repository when it sits beside this one, or at
LOCAL_NEWS_SOURCE_DATA; those tests are skipped without it.

The Dataset page's list of stories and the switches on the Method page's
figures run in jsdom under Node, like tests/test_list_pages.py, and are
skipped without Node and jsdom.
"""

from __future__ import annotations

import csv
import html
import json
import os
import re
import subprocess
from collections import Counter
from pathlib import Path

import pytest

from app.config import ROOT
from app.figures import README_COUNTS
from app.main import STATIC
from tests.test_card import JSDOM, NODE

DATA = json.loads((STATIC / "data" / "guide-data.json").read_text(encoding="utf-8"))
POINTS = {p["name"]: p for p in DATA["entry_points"]}
STORIES = sorted(DATA["stories"], key=lambda s: s["id"])
TOOLS = DATA["tools"]
AUTHOR_TOOL = "OpenCivicQuery"
DATA_REPO = Path(os.environ.get("LOCAL_NEWS_SOURCE_DATA", ROOT.parent / "local-news-source-data"))
HAS_REPO = (DATA_REPO / "README.md").is_file()
needs_repo = pytest.mark.skipif(not HAS_REPO, reason="needs the data repository beside this one")
needs_jsdom = pytest.mark.skipif(not (NODE and JSDOM), reason="needs Node and jsdom")
STYLE = (STATIC / "style.css").read_text(encoding="utf-8")


# ---- Counting, apart from app/figures.py -------------------------------------


def kind(name: str) -> str:
    return POINTS[name]["kind"]


def all_tools_of(point: dict) -> set[str]:
    """Every tool that says it covers a source, the one I built included."""
    return set(point["tools_named"]) | set(point["tools_class"])


def tools_of(point: dict) -> set[str]:
    """The tools other people built that say they cover a source."""
    return all_tools_of(point) - {AUTHOR_TOOL}


def pct(part: int, whole: int) -> int:
    """A share in whole percent, with a half rounded up, as the copy writes it."""
    return int(100 * part / whole + 0.5)


USES = [(s["id"], u["entry_point"]) for s in STORIES for u in s["uses"]]
RECORDS = [r for s in STORIES for u in s["uses"] for r in u["sources"]]
SOURCES_BY_KIND = Counter(p["kind"] for p in POINTS.values())
USES_BY_KIND = Counter(kind(n) for _, n in USES)
ASK = ("press office", "records request")
REACH = Counter(len(set(p["stories"])) for p in POINTS.values())
OUTSIDE_TOOLS = sum(t["name"] != AUTHOR_TOOL for t in TOOLS)
COVERED = {n for n, p in POINTS.items() if tools_of(p)}


def split() -> Counter:
    tally = Counter()
    for story in STORIES:
        flags = [u["entry_point"] in COVERED for u in story["uses"]]
        tally["every" if flags and all(flags) else "some" if any(flags) else "none"] += 1
    return tally


def covered_of(k: str, by: str) -> tuple[int, int]:
    if by == "sources":
        names = [n for n in POINTS if kind(n) == k]
    else:
        names = [n for _, n in USES if kind(n) == k]
    return sum(n in COVERED for n in names), len(names)


# ---- The pages ----------------------------------------------------------------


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
    pages = {path: client.get(path).text for path in ("/", "/method", "/dataset", "/sources")}
    pages["folder"] = str(tmp_path_factory.mktemp("pages"))
    return pages


def words(page: str) -> str:
    """The words a reader sees, on one line."""
    text = re.sub(r"<(script|style)\b.*?</\1>", "", page, flags=re.S)
    text = re.sub(r"<head>.*?</head>", "", text, flags=re.S)
    text = html.unescape(re.sub(r"<[^>]+>", " ", text))
    text = re.sub(r"\s+", " ", text)
    # A tag between a word and its punctuation leaves a space before it.
    return re.sub(r" ([.,;:)])", r"\1", text)


def figure(page: str, fid: str) -> str:
    return page.split(f'<figure class="fig" id="{fid}">', 1)[1].split("</figure>", 1)[0]


def table_rows(part: str) -> list[list[str]]:
    """The rows of the table under a figure: the row's name, then each cell
    without its narrow-screen column name."""
    table = part.split('<details class="fig-table">', 1)[1]
    rows = []
    for name, cells in re.findall(
        r'<tr class="row[^"]*"><th scope="row">(.*?)</th>(.*?)</tr>', table
    ):
        values = re.findall(
            r'<td data-label="[^"]*"><span class="cell-label">[^<]*</span>(.*?)</td>', cells
        )
        rows.append([html.unescape(name), *map(html.unescape, values)])
    return rows


def of(part: int, whole: int) -> str:
    return f"{part:,} of {whole:,}"


# ---- Method: the text -------------------------------------------------------------


def test_method_text_states_the_stories_records_and_sources_as_the_data_counts_them(site):
    text = words(site["/method"])
    n, records = len(STORIES), len(RECORDS)
    per_story = [sum(len(u["sources"]) for u in s["uses"]) for s in STORIES]
    fake_curbs = next(s for s in STORIES if s["headline"].startswith("Fake Red Curbs"))
    for sentence in (
        f"After I read them, {n} of them used government records. "
        f"The other {README_COUNTS['read'] - n} have none.",
        f"The {n} stories have {records} government records in all. Each story has between "
        f"{min(per_story)} and {max(per_story)}, and {sum(c <= 5 for c in per_story)} stories "
        "have 5 or fewer.",
        f"Confusion in San Francisco” has {sum(len(u['sources']) for u in fake_curbs['uses'])} "
        "government records.",
        f"The {records} records come from {len(POINTS)} sources, with {len(USES)} uses.",
        f"stories used {SOURCES_BY_KIND['agency website']} different agency websites "
        f"{USES_BY_KIND['agency website']} times in all.",
    ):
        assert sentence in text, sentence
    assert f"4. The {n} stories use {records} government records" in text
    assert (
        "I recorded a record when the story links to it, names it, or describes it clearly "
        "enough to identify it."
    ) in text
    assert f"5. The {records} records come from {len(POINTS)} sources" in text


def test_method_step_2_states_the_order_of_the_place_labels(site):
    step = words(site["/method"].split('id="step-2"', 1)[1].split("</section>", 1)[0])
    assert (
        "I checked each entry in this order. If the title has a place name, I used that place "
        "and labeled the entry “sure”. If the title has no place name, I looked at the outlet. "
        "If the outlet is the local outlet of one city, I used that city and labeled the entry "
        "“sure”. If the outlet covers a metro area, I used the city in its name and labeled the "
        "entry “suspected”. The result: "
    ) in step
    assert "or the outlet is" not in step


def test_method_and_dataset_headings_sit_one_step_above_the_text(site):
    # Each h2 on these two pages is a whole sentence, so it is smaller than on
    # How to start, which keeps the larger size.
    assert '<main class="wrap start method">' in site["/method"]
    assert '<main class="wrap start dataset">' in site["/dataset"]
    rule = STYLE.split(".start.method .part > h2, .start.dataset .part > h2 {", 1)[1]
    rule = rule.split("}", 1)[0]
    assert "clamp(1.25rem, 1.1rem + 0.6vw, 1.375rem)/1.3" in rule
    assert ".start h2 { margin: 0 0 14px; font: 800 clamp(26px, 3.4vw, 34px)/1.12" in STYLE


def test_method_text_states_the_two_findings_on_sources_as_the_data_counts_them(site):
    text = words(site["/method"])
    n = len(STORIES)
    ask = sum(USES_BY_KIND[k] for k in ASK)
    ask_stories = len({sid for sid, name in USES if kind(name) in ASK})
    single = REACH[1]
    single_uses = sum(1 for _, name in USES if len(set(POINTS[name]["stories"])) == 1)
    # The most-used source a reporter can go to: the not-identified bucket is
    # left out.
    top = max(len(set(p["stories"])) for p in POINTS.values() if p["kind"] != "unidentifiable")
    for sentence in (
        "First finding: in a third of the uses, the source is one where a reporter has to ask "
        "someone or file a request.",
        f"Of the {len(USES)} uses, {ask} ({pct(ask, len(USES))}%) are uses of a press office or a "
        f"records request channel. Of the {n} stories, {ask_stories} ({pct(ask_stories, n)}%) "
        "used at least one source of these two types.",
        f"Of the {len(POINTS)} sources, {single} ({pct(single, len(POINTS))}%) appear in only "
        f"one story. Together they make up {pct(single_uses, len(USES))}% of all uses.",
        f"Even the most-used identified sources appear in only {top} stories.",
    ):
        assert sentence in text, sentence
    assert "each appear in 7." in text
    assert len(POINTS["San Francisco Board of Supervisors meetings"]["stories"]) == 7
    assert len(POINTS["California Legislative Information"]["stories"]) == 7


def test_method_step_5_table_counts_each_type_from_the_data(site):
    table = (
        site["/method"]
        .split('<table class="prose-table kinds-table">', 1)[1]
        .split("</table>", 1)[0]
    )
    rows = re.findall(
        r'<tr(?: data-kind="([^"]*)"| class="total")><th scope="row">([^<]+)</th>(.*?)</tr>', table
    )
    found = {}
    for k, name, cells in rows:
        numbers = re.findall(
            r'<td class="num"[^>]*><span class="cell-label">[^<]*</span>([\d,]+)</td>', cells
        )
        found[k or "total"] = (name, *map(int, numbers))
    assert found.pop("total") == ("Total", len(POINTS), len(USES))
    assert {k: v[1:] for k, v in found.items()} == {
        k: (SOURCES_BY_KIND[k], USES_BY_KIND[k]) for k in SOURCES_BY_KIND
    }
    # From most uses to fewest, as the copy orders them.
    assert [v[2] for v in found.values()] == sorted((v[2] for v in found.values()), reverse=True)


def test_method_text_states_the_tools_as_the_data_counts_them(site):
    text = words(site["/method"])
    kinds = Counter(t["kind"] for t in TOOLS)
    free = sum(t["price_category"] == "free" for t in TOOLS)
    ai = sum(t["ai_interface"] in ("mcp", "both") for t in TOOLS)
    for sentence in (
        f"6. The list has {len(TOOLS)} tools: {free} are free, and {ai} offer an AI connector",
        f"AI connector ({kinds['ai connector']} tools), Service ({kinds['service']}) and "
        f"Open-source code ({kinds['open-source code']}).",
        f"Finding: {free} tools ({pct(free, len(TOOLS))}%) are free for reporters.",
        f"And {ai} ({pct(ai, len(TOOLS))}%) offer an AI connector,",
    ):
        assert sentence in text, sentence


def test_method_text_states_what_tools_say_they_cover_as_the_data_counts_it(site):
    text = words(site["/method"])
    n, sources, uses = len(STORIES), len(POINTS), len(USES)
    cov = len(COVERED)
    cov_uses = sum(name in COVERED for _, name in USES)
    c = {k: covered_of(k, "sources") for k in SOURCES_BY_KIND}
    # The copy says that no tool covers these three types.
    for k in ("records request", "press office", "unidentifiable"):
        assert c[k][0] == 0, k
    every = split()
    sfmta = POINTS["San Francisco Municipal Transportation Agency press office"]
    court = POINTS["U.S. District Court for the Northern District of California"]
    for sentence in (
        f"cluster in court records, meetings and databases: {cov} of the {sources} sources, and "
        f"none of the {c['press office'][1]} press offices",
        f"I built OpenCivicQuery, one of the {len(TOOLS)}. I wrote its pages, so the counts in "
        f"this step leave it out and cover the {OUTSIDE_TOOLS} tools other people built.",
        f"Finding: of the {sources} sources, {cov} ({pct(cov, sources)}%) have at least one tool "
        f"that says it covers them. By uses, that is {cov_uses} of {uses} "
        f"({pct(cov_uses, uses)}%).",
        f"The types differ a lot: {of(*c['court'])} courts, {of(*c['meetings'])} meeting "
        f"sources, {of(*c['system'])} databases and {of(*c['agency website'])} agency websites. "
        f"No tool says it covers any of the {c['records request'][1]} records request channels, "
        f"any of the {c['press office'][1]} press offices or any of the "
        f"{c['unidentifiable'][1]} sources the stories don’t identify.",
        f"By story: in only {every['every']} of the {n} stories, every use has a tool that says "
        f"it covers it. In {every['none']}, no use does.",
        "These counts are an upper limit.",
    ):
        assert sentence in text, sentence
    # The two examples, with each story and tool count taken from the data.
    spelled = dict(enumerate(("No", "One", "Two", "Three", "Four", "Five", "Six", "Seven"), 0))
    assert not tools_of(sfmta)
    assert (
        f"Two examples. {spelled[len(set(sfmta['stories']))]} stories used the San Francisco "
        "Municipal Transportation Agency (SFMTA) press office, and no tool mentions it. "
        f"{spelled[len(set(court['stories']))]} stories used the U.S. District Court for the "
        f"Northern District of California, and {len(tools_of(court))} tools say they cover it."
    ) in text


def test_method_page_gives_no_count_for_the_tool_i_built(site):
    # Step 7 counts only the tools other people built. Nothing on the page
    # gives a count with OpenCivicQuery or compares with and without it.
    page = site["/method"]
    step = words(page.split('id="step-7"', 1)[1].split("</section>", 1)[0])
    assert step.count("OpenCivicQuery") == 1
    # The rule sentence in step 7 is the only place on the page that names it,
    # in the text a reader sees and in the HTML behind it.
    assert words(page).count("OpenCivicQuery") == 1
    assert page.count("OpenCivicQuery") == 1
    with_it = {n for n, p in POINTS.items() if all_tools_of(p)}
    with_uses = sum(name in with_it for _, name in USES)
    assert with_it != COVERED
    for leftover in (
        "Without OpenCivicQuery",
        "With OpenCivicQuery",
        "without OpenCivicQuery",
        "only tool",
        "drop from",
        f"{len(with_it)} of the {len(POINTS)} sources",
        f"{with_uses} of {len(USES)}",
        'data-variant="with',
        "-with",
        "-without",
    ):
        assert leftover not in page, leftover


def test_method_limits_state_the_records_and_uses_as_the_data_counts_them(site):
    text = words(site["/method"])
    obtained = Counter(r["obtained"] for r in RECORDS)
    # One claims row can name several things the tool leaves out; the copy
    # counts rows, so count each tool and source pair once.
    limits = len(
        {(name, lim["tool"]) for name, p in POINTS.items() for lim in p.get("tool_limits") or []}
    )
    assert f"{limits} state what the tool leaves out." in text
    assert (
        f"Of {len(RECORDS)} records, {obtained['not stated']} don’t say, and only "
        f"{obtained['records request']} say outright that they came from a records request."
    ) in text
    assert (
        f"And for {USES_BY_KIND['unidentifiable']} uses, the story doesn’t say where the "
        "information came from."
    ) in text


def test_method_page_ends_with_a_link_to_the_dataset_page(site):
    step = site["/method"].split('id="step-9"', 1)[1].split("</section>", 1)[0]
    assert '<a href="/dataset">Go to the Dataset page</a>' in step
    assert "[Link" not in site["/method"]


# ---- Method: the figures --------------------------------------------------------


FIGURES = ("figure-3", "figure-5-1", "figure-5-2", "figure-6", "figure-7-1", "figure-7-2")


def test_figures_survive_an_empty_list_written_as_null():
    from app.figures import count, method_values

    data = json.loads(json.dumps(DATA))
    data["entry_points"][0].update(tools_named=None, tools_class=None, stories=None)
    data["stories"][0]["uses"][0]["sources"] = None
    n = count(data)
    assert n["sources"] == len(POINTS) and n["records"] < len(RECORDS)
    assert all(value.startswith("<figure") for value in method_values(data).values())


def test_method_page_has_each_figure_once_after_the_text_it_shows(site):
    page = site["/method"]
    found = re.findall(
        r'<figure class="fig" id="([^"]+)"><figcaption class="fig-title">([^<]+)', page
    )
    assert [fid for fid, _ in found] == list(FIGURES)
    for fid, title in found:
        assert html.unescape(title).startswith(f"Figure {fid.removeprefix('figure-')}: ")
    for fid, step in zip(FIGURES, (3, 5, 5, 6, 7, 7), strict=True):
        section = page.split(f'id="step-{step}"', 1)[1].split("</section>", 1)[0]
        assert f'id="{fid}"' in section, fid


def test_every_figure_hides_its_marks_and_gives_its_numbers_as_text(site):
    for fid in FIGURES:
        part = figure(site["/method"], fid)
        for svg in re.findall(r"<svg\b[^>]*>", part):
            if 'class="bar"' in svg or 'class="columns"' in svg:
                assert 'aria-hidden="true"' in svg and 'focusable="false"' in svg, fid
        if fid == "figure-3":
            # Each step is a list item that says its count in words.
            assert '<ol class="funnel">' in part and "<details" not in part
        else:
            assert part.count('<details class="fig-table"><summary>See the numbers as a table') == 1
            assert table_rows(part), fid


def test_figure_3_narrows_from_the_readme_counts_to_the_stories_in_the_data(site):
    part = figure(site["/method"], "figure-3")
    steps = [*README_COUNTS.values(), len(STORIES)]
    assert [
        int(x.replace(",", "")) for x in re.findall(r'<span class="funnel-n">([\d,]+)</span>', part)
    ] == steps
    widths = [float(x) for x in re.findall(r'<svg width="([\d.]+)%"', part)]
    assert widths == pytest.approx([100 * s / steps[0] for s in steps], abs=0.001)
    assert part.count('<p class="funnel-removed">Removed: ') == len(steps) - 1
    assert f"Figure 3: From {steps[0]} award entries to {steps[-1]} stories" in part


def test_figure_5_1_counts_uses_by_how_a_reporter_gets_them(site):
    part = figure(site["/method"], "figure-5-1")
    routes = (
        ("Look it up on the web or in data", ("agency website", "system", "court", "meetings")),
        ("Ask someone or file a request", ASK),
        ("Not identified", ("unidentifiable",)),
    )
    labels = dict(
        re.findall(r'<tr data-kind="([^"]+)"><th scope="row">([^<]+)</th>', site["/method"])
    )
    expected, bar = [], []
    for route, kinds in routes:
        expected.append([route, str(sum(USES_BY_KIND[k] for k in kinds))])
        ordered = sorted(kinds, key=lambda k: -USES_BY_KIND[k])
        if len(kinds) > 1:
            expected += [[labels[k], str(USES_BY_KIND[k])] for k in ordered]
        bar += [USES_BY_KIND[k] for k in ordered]
    assert table_rows(part) == [*expected, ["Total", str(len(USES))]]
    widths = [
        float(x)
        for x in re.findall(r'<rect class="mark [^"]+" x="[^"]+" y="0" width="([\d.]+)%"', part)
    ]
    assert widths == pytest.approx([100 * v / len(USES) for v in bar], abs=0.001)
    ask = sum(USES_BY_KIND[k] for k in ASK)
    stories = len({sid for sid, name in USES if kind(name) in ASK})
    # The caption uses the same words as the finding in the text.
    assert (
        f"Figure 5-1: In {ask} of {len(USES)} uses, the source is one where a reporter has to "
        "ask someone or file a request</figcaption>"
    ) in part
    assert (
        "in a third of the uses, the source is one where a reporter has to ask someone or file "
        "a request"
    ) in words(site["/method"])
    finding = (
        f"{ask} ({pct(ask, len(USES))}%) are uses of a press office or a records request channel."
    )
    assert finding in words(site["/method"])
    assert f'<span class="stat-n">{stories} of {len(STORIES)} stories</span>' in part


def test_figure_5_2_counts_sources_by_how_many_stories_used_them(site):
    part = figure(site["/method"], "figure-5-2")
    top = max(REACH)
    counts = [REACH.get(i, 0) for i in range(1, top + 1)]
    assert table_rows(part) == [
        *[[str(i), str(c)] for i, c in enumerate(counts, start=1)],
        ["Total", str(len(POINTS))],
    ]
    assert [
        int(x) for x in re.findall(r'<text class="col-value"[^>]*>(\d+)</text>', part)
    ] == counts
    assert f"Figure 5-2: {REACH[1]} of the {len(POINTS)} sources appear in only one story" in part


def test_figure_6_counts_tools_by_type_and_price(site):
    part = figure(site["/method"], "figure-6")
    prices = ("free", "free tier plus paid", "paid", "price not public")
    by = Counter((t["kind"], t["price_category"]) for t in TOOLS)
    assert {t["price_category"] for t in TOOLS} <= set(prices)
    names = (
        ("ai connector", "AI connector"),
        ("service", "Service"),
        ("open-source code", "Open-source code"),
    )
    rows = [
        [label, *[str(by[(k, p)]) for p in prices], str(sum(by[(k, p)] for p in prices))]
        for k, label in names
    ]
    totals = [str(sum(by[(k, p)] for k, _ in names)) for p in prices]
    assert table_rows(part) == [*rows, ["Total", *totals, str(len(TOOLS))]]
    assert re.findall(r'<span class="hbar-value">([^<]+)</span>', part) == [
        f"{r[-1]} tools" for r in rows
    ]
    ai = sum(t["ai_interface"] in ("mcp", "both") for t in TOOLS)
    assert f'<span class="stat-n">{ai} of {len(TOOLS)} tools</span>' in part
    assert (
        f"Figure 6: {totals[0]} of {len(TOOLS)} tools are free, and {ai} offer an AI connector"
        in part
    )


def test_figure_7_1_counts_what_tools_say_they_cover_in_each_version(site):
    part = figure(site["/method"], "figure-7-1")
    order = (
        "court",
        "meetings",
        "system",
        "agency website",
        "records request",
        "press office",
        "unidentifiable",
    )
    labels = dict(
        re.findall(r'<tr data-kind="([^"]+)"><th scope="row">([^<]+)</th>', site["/method"])
    )
    versions = ("sources", "uses")
    rows = [[labels[k], *[of(*covered_of(k, by)) for by in versions]] for k in order]
    total = ["Total"]
    for by in versions:
        pairs = [covered_of(k, by) for k in order]
        total.append(of(sum(a for a, _ in pairs), sum(b for _, b in pairs)))
    assert table_rows(part) == [*rows, total]
    assert re.findall(r'<th scope="col">([^<]+)</th>', part) == ["Type", "Sources", "Uses"]
    for by in versions:
        variant = part.split(f'data-variant="{by}"', 1)[1].split("</ul>", 1)[0]
        values = re.findall(r'<span class="hbar-value">([^<]+)</span>', variant)
        pairs = [covered_of(k, by) for k in order]
        pairs.append((sum(a for a, _ in pairs), sum(b for _, b in pairs)))
        assert values == [f"{of(a, b)} {by}" for a, b in pairs], by
    # A reader who sees only the figure learns which tools it counts.
    assert (
        f"Figure 7-1: By type of source, what the {OUTSIDE_TOOLS} tools other "
        "people built say they cover</figcaption>"
    ) in part
    assert f"One of the {OUTSIDE_TOOLS} tools says it covers it" in part


def test_figure_7_1_bars_fit_the_track_and_show_each_share(site):
    part = figure(site["/method"], "figure-7-1")
    for by in ("sources", "uses"):
        variant = part.split(f'data-variant="{by}"', 1)[1].split("</ul>", 1)[0]
        rows = re.findall(r'<li class="hbar-row">(.*?)</li>', variant)
        assert rows, by
        totals = []
        for row in rows:
            yes, total = map(int, re.search(r"([\d,]+) of ([\d,]+)", row).groups())
            widths = dict.fromkeys(("c-blue", "c-pale"), 0.0)
            for fill, width in re.findall(
                r'<rect class="mark (c-blue|c-pale)" x="[^"]+" y="0" width="([\d.]+)%"', row
            ):
                widths[fill] += float(width)
            whole = widths["c-blue"] + widths["c-pale"]
            # No bar is wider than the track.
            assert whole <= 100.001, (by, row)
            assert widths["c-blue"] / whole == pytest.approx(yes / total, abs=0.0001), (by, row)
            totals.append((total, whole))
        # The longest row in each version fills the track, and the rest scale to it.
        top = max(t for t, _ in totals)
        for total, whole in totals:
            assert whole == pytest.approx(100 * total / top, abs=0.001), by


def test_figure_7_2_counts_stories_by_how_many_uses_a_tool_covers(site):
    part = figure(site["/method"], "figure-7-2")
    tally = split()
    assert table_rows(part) == [
        ["Every use", str(tally["every"])],
        ["Some uses", str(tally["some"])],
        ["No use", str(tally["none"])],
        ["Total", str(len(STORIES))],
    ]
    assert part.count('<span class="sq c-blue">') == tally["every"]
    assert part.count('<span class="sq c-blue-light">') == tally["some"]
    assert part.count('<span class="sq c-pale">') == tally["none"]
    assert "fig-controls" not in part and "data-variant" not in part
    assert (
        f"Figure 7-2: Only {tally['every']} of {len(STORIES)} stories have every use on a source "
        f"that one of the {OUTSIDE_TOOLS} tools other people built says it covers</figcaption>"
    ) in part


def test_figure_7_2_caption_counts_from_the_data():
    from app.figures import count, figure_7_2

    n = count(DATA)
    stories = n["stories"]
    n["split"] = {"every": 1, "some": stories - 1, "none": 0}
    n["outside_tools"] = 12
    part = figure_7_2(n)
    assert (
        f"Figure 7-2: Only 1 of {stories} stories has every use on a source that one of the 12 "
        "tools other people built says it covers</figcaption>"
    ) in part


def test_figure_switch_is_a_labelled_radio_group_with_one_version_shown(site):
    part = figure(site["/method"], "figure-7-1")
    # Hidden until the script runs; without it the first version shows.
    assert '<div class="fig-controls" hidden>' in part
    variants = re.findall(r'<div class="fig-variant" data-variant="([^"]+)"( hidden)?>', part)
    assert variants == [("sources", ""), ("uses", " hidden")]
    for radio in re.findall(r"<input [^>]*>", part):
        rid = re.search(r'id="([^"]+)"', radio).group(1)
        assert 'type="radio"' in radio and f'<label for="{rid}">' in part, radio
    assert part.count("<fieldset") == part.count("<legend>") == 1
    # No other figure has a switch.
    assert site["/method"].count('<div class="fig-controls"') == 1
    # A keyboard user sees which choice has focus.
    assert ".fig-toggle input:focus-visible + label" in STYLE


# ---- Method and the data repository -------------------------------------------------


def repo_readme() -> str:
    return (DATA_REPO / "README.md").read_text(encoding="utf-8")


def repo_rows(path: str) -> list[dict[str, str]]:
    with (DATA_REPO / path).open(encoding="utf-8", newline="") as f:
        return list(csv.DictReader(f, delimiter="\t"))


@needs_repo
def test_readme_counts_match_the_data_repository_readme():
    readme = repo_readme()
    c = README_COUNTS
    assert set(c) == {"entries", "stories", "read"}
    entries = repo_rows("awards/entries.tsv")
    assert sum(row["place"] == "San Francisco" for row in entries) == c["entries"]
    assert f"The {c['entries']} entries give {c['stories']} stories" in readme
    assert len(repo_rows("inventory/stories.tsv")) == c["read"]


@needs_repo
def test_method_award_numbers_match_the_data_repository():
    readme = repo_readme()
    text = words_of_method()
    programs = repo_rows("awards/programs.tsv")
    entries = repo_rows("awards/entries.tsv")
    places = Counter(row["place_status"] for row in entries)
    in_sample = sum(row["in_sample"] == "yes" for row in programs)
    assert f"The list has {len(programs)} award contests." in text
    assert f"Journalism organizations run {in_sample} of the award contests." in text
    assert f"That gave me {len(entries):,} award entries." in text
    assert (
        f"The result: {places['sure']:,} sure, {places['suspected']:,} suspected and "
        f"{places['none']:,} with no place."
    ) in text
    assert f"{len(TOOLS)} tools." in readme
    assert len(repo_rows("tools/tools.tsv")) == len(TOOLS)


@needs_repo
def test_method_claim_counts_match_the_data_repository():
    claims = repo_rows("tools/claims.tsv")
    text = words_of_method()
    with_limit = sum(bool(row["leaves_out"].strip()) for row in claims)
    assert (
        f"Of the {len(claims)} rows in the tool claims table, {with_limit} state what the tool "
        "leaves out."
    ) in text
    # The guide holds the named and class claims; the rest are unclear.
    named_or_class = sum(row["claim"] in ("named", "class") for row in claims)
    assert named_or_class == sum(len(all_tools_of(p)) for p in POINTS.values())


def words_of_method() -> str:
    from starlette.testclient import TestClient

    from app.main import create_app
    from tests.conftest import FakeClient

    return words(TestClient(create_app(client=FakeClient())).get("/method").text)


# ---- Dataset ----------------------------------------------------------------------


GITHUB = "https://github.com/jdzhrch/local-news-source-data"


def test_dataset_page_leads_with_a_button_to_the_data(site):
    page = site["/dataset"]
    first = page.split('<section class="part lead" id="about">', 1)[1].split("</section>", 1)[0]
    assert (
        f'<a class="button" href="{GITHUB}" target="_blank" rel="noopener noreferrer">'
        "Get the data on GitHub</a>"
    ) in first
    assert "a.button {" in STYLE


def test_dataset_page_lists_the_stories_that_used_government_records(site):
    page = site["/dataset"]
    text = words(page)
    assert f"The {len(STORIES)} stories that used government records" in text
    assert (
        f"The other {README_COUNTS['read'] - len(STORIES)} stories, which used no government "
        "records, are also in inventory/stories.tsv."
    ) in text
    assert '<input type="search" id="story-search"' in page
    assert '<p id="story-count" class="count" role="status"></p>' in page
    assert '<tbody id="story-rows"></tbody>' in page


def files_table(page: str) -> dict[str, str]:
    """Each row of the Dataset page's files table: its file and its Rows cell,
    both from the same row."""
    table = page.split('<table class="prose-table files-table">', 1)[1].split("</table>", 1)[0]
    rows = {}
    for row in re.findall(r"<tr>(.*?)</tr>", table, flags=re.S)[1:]:
        file = re.search(r"<code>([a-z/.-]+)</code>", row).group(1)
        count = re.search(
            r'<td class="num"[^>]*><span class="cell-label">Rows</span>([^<]+)</td>', row
        )
        rows[file] = html.unescape(count.group(1))
    return rows


def test_dataset_files_table_counts_what_the_guide_data_also_holds(site):
    rows = files_table(site["/dataset"])
    assert len(rows) == 8
    assert rows["inventory/government-sources.tsv"] == f"{len(RECORDS)}"
    assert rows["inventory/entry-points.tsv"] == f"{len(POINTS)}"
    assert rows["tools/tools.tsv"] == f"{len(TOOLS)}"
    assert rows["inventory/stories.tsv"] == f"{README_COUNTS['read']}"
    assert rows["inventory/uses.tsv"].endswith(f" ({len(USES)} of them are uses of the sources)")


@needs_repo
def test_dataset_files_table_counts_the_rows_of_each_file(site):
    for file, rows in files_table(site["/dataset"]).items():
        assert int(rows.split(" ", 1)[0].replace(",", "")) == len(repo_rows(file)), file


@needs_repo
def test_dataset_example_story_matches_the_data_repository(site):
    text = words(site["/dataset"])
    uses = [row for row in repo_rows("inventory/uses.tsv") if row["story_id"] == "1"]
    government = [row for row in uses if row["entry_point"]]
    records = [
        row for row in repo_rows("inventory/government-sources.tsv") if row["story_id"] == "1"
    ]
    assert (len(uses), len(government), len(records)) == (9, 3, 6)
    assert "This story has 9 rows in inventory/uses.tsv. Three of them are uses of sources." in text
    assert "This story has 6 government records in inventory/government-sources.tsv." in text
    point = next(
        r
        for r in repo_rows("inventory/entry-points.tsv")
        if r["entry_point"] == "California Legislative Information"
    )
    assert (point["kind"], point["layer"]) == ("system", "1")
    claims = [
        r
        for r in repo_rows("tools/claims.tsv")
        if r["entry_point"] == "California Legislative Information"
    ]
    tally = Counter(r["claim"] for r in claims)
    assert (len(claims), tally["named"], tally["class"], tally["unclear"]) == (9, 1, 7, 1)
    assert "9 tools have a row for this site. OpenCivicQuery names it. Seven tools say" in text
    for tool, claim in (
        ("OpenCivicQuery", "named"),
        ("OpenStates.org", "class"),
        ("CalMatters Digital Democracy API", "unclear"),
    ):
        assert {"tool": tool, "claim": claim}.items() <= next(
            r for r in claims if r["tool"] == tool
        ).items()
    others = {r["entry_point"] for r in government} - {"California Legislative Information"}
    assert not [r for r in repo_rows("tools/claims.tsv") if r["entry_point"] in others]


# ---- Home page and footer -----------------------------------------------------------


def test_home_page_says_what_the_guide_draws_on_from_the_data(site):
    home = site["/"]
    scope = DATA["scope"]
    assert (
        f'<p class="basis">The guide draws on {scope["stories"]} award-winning stories, '
        f"{scope['entry_points']} sources and {scope['tools']} tools. Read "
        '<a href="/method">how I made it</a>, or <a href="/dataset">get the data</a>.</p>'
    ) in home
    assert (scope["stories"], scope["entry_points"], scope["tools"]) == (
        len(STORIES),
        len(POINTS),
        len(TOOLS),
    )
    # The line sits under the question and goes with the examples once a
    # question is asked.
    ask = home.split('<section id="ask"', 1)[1].split("</section>", 1)[0]
    assert ask.index('class="try"') < ask.index('class="basis"') < ask.index('id="result"')
    assert "#ask.asked > .basis" in STYLE


def test_footer_says_how_to_add_to_the_data(site):
    footer = html.unescape(site["/"].split("<footer", 1)[1].split("</footer>", 1)[0])
    assert (
        "<p>A tool’s coverage is the tool’s own claim. I did not check those claims.</p>" in footer
    )
    assert (
        "Made by Rongcheng Zhang. To add to the data or update it, go to "
        f'<a href="{GITHUB}/issues" target="_blank" rel="noopener noreferrer">the data '
        "repository’s Issues page</a> and click New issue. You need a free GitHub account."
    ) in footer


# ---- In a browser: the switches and the list of stories ------------------------------

STORY_QUERIES = (
    "housing",
    "police",
    "KQED",
    "Mission Local",
    "red curbs",
    "Greater Bay Area Journalism",
    "zzzz",
)


def searchable(text: str) -> str:
    return text.lower().replace("‘", "'").replace("’", "'")


def award_line(award: dict) -> str:
    category = award["category"] + (f" ({award['division']})" if award["division"] else "")
    placement = award["placement"][:1].upper() + award["placement"][1:]
    return ", ".join(
        x for x in (f"{award['program']} {award['year']}".strip(), category, placement) if x
    )


@pytest.fixture(scope="module")
def browser(site) -> dict:
    folder = Path(site["folder"])
    (folder / "method.html").write_text(site["/method"], encoding="utf-8")
    (folder / "dataset.html").write_text(site["/dataset"], encoding="utf-8")
    env = {
        **os.environ,
        "ROOT": str(ROOT),
        "JSDOM_REQUIRE": JSDOM or "",
        "METHOD_HTML": str(folder / "method.html"),
        "DATASET_HTML": str(folder / "dataset.html"),
        "STORY_QUERIES": "|".join(STORY_QUERIES),
    }
    harness = ROOT / "tests" / "method_dataset_harness.js"
    done = subprocess.run(
        [NODE, str(harness)], capture_output=True, text=True, env=env, timeout=120
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


@needs_jsdom
def test_figure_switch_shows_the_version_picked(browser):
    method = browser["method"]
    # The figures come with the page; the Method page loads no data file.
    assert method["fetches"] == 0
    figures = method["figures"]
    assert set(figures) == {"figure-7-1"}
    one = figures["figure-7-1"]
    assert one["controlsHidden"] is False
    assert [g["legend"] for g in one["groups"]] == ["Count by"]
    assert [
        [(o["type"], o["label"], o["checked"]) for o in g["options"]] for g in one["groups"]
    ] == [[("radio", "Number of sources", True), ("radio", "Number of uses", False)]]
    assert one["atStart"] == ["sources"]
    assert one["picks"] == {"sources": ["sources"], "uses": ["uses"]}


@needs_jsdom
def test_story_list_has_every_story_with_its_awards_place_and_sources(browser):
    shown = browser["dataset"]
    assert shown["fetches"] == 1
    # The name comes first, as on Sources and Tools.
    assert shown["head"] == [
        "Story",
        "Outlet",
        "Awards",
        "About San Francisco",
        "Sources used",
        "Summary",
    ]
    assert shown["count"] == f"Showing {len(STORIES)} of {len(STORIES)} stories"
    assert shown["labelErrors"] == []
    assert [row["id"] for row in shown["rows"]] == [f"story-{s['id']}" for s in STORIES]
    for row, story in zip(shown["rows"], STORIES, strict=True):
        assert row["first"] == "TH", story["id"]
        assert row["headline"] == story["headline"], story["id"]
        assert (row["href"], row["target"], row["rel"]) == (
            story["url"],
            "_blank",
            "noopener noreferrer",
        )
        assert row["outlet"] == story["outlet"]
        assert row["awards"] == [award_line(a) for a in story["awards"]], story["id"]
        assert row["about"] == {"yes": "Yes", "partly": "Partly"}[story["about_city"]]
        assert row["sources"] == str(len(story["uses"]))
        assert row["summary"] == story["note"]
    assert (
        sum(len(row["awards"]) > 1 for row in shown["rows"])
        == sum(len(s["awards"]) > 1 for s in STORIES)
        > 0
    )


@needs_jsdom
def test_story_search_covers_headline_outlet_and_summary(browser):
    shown = browser["dataset"]
    for query, found in shown["searches"].items():
        q = searchable(query)
        expected = [
            f"story-{s['id']}"
            for s in STORIES
            if q in searchable(" ".join((s["headline"], s["outlet"], s["note"])))
        ]
        assert found["ids"] == expected, query
        assert found["count"] == f"Showing {len(expected)} of {len(STORIES)} stories"
    assert shown["searches"]["KQED"]["ids"] and shown["searches"]["zzzz"]["ids"] == []
    # Award names are in the list but outside the search.
    assert shown["searches"]["Greater Bay Area Journalism"]["ids"] == []
    assert shown["afterTyping"] == {"focused": True, "role": "status"}
    assert shown["cleared"] == f"Showing {len(STORIES)} of {len(STORIES)} stories"


@needs_jsdom
def test_story_search_treats_straight_and_curly_apostrophes_as_one(browser):
    for quote, ids in browser["dataset"]["apostrophes"].items():
        assert ids == ["story-9001", "story-9002"], quote
