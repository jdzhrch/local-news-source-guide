"""The figures on the Method page, made once when the server starts.

Every number in a figure is counted here from static/data/guide-data.json,
except the steps that come before the guide's stories, which the data file
does not hold. Those sit in README_COUNTS below, the one place for them, and
tests/test_method_dataset.py checks them against the data repository's
README.

Each figure is plain HTML with SVG marks. Widths are SVG percentages and
heights are fixed pixels, so nothing needs a style attribute or a script, and
the page's Content-Security-Policy holds. The marks are hidden from screen
readers. Every number they show is also text: in a label, a legend or the
table under each figure.
"""

from __future__ import annotations

import html
from collections import Counter
from typing import Any

# The tool the author of this guide also built. The Method page gives the
# coverage numbers with it and without it.
AUTHOR_TOOL = "OpenCivicQuery"

# Steps of "How the data was made" in the data repository's README that the
# guide data file does not hold: San Francisco's award entries, the stories
# they make, the stories left after the form screen, those about the city,
# and those whose full text was read (the rows of inventory/stories.tsv).
README_COUNTS = {
    "entries": 457,
    "stories": 421,
    "screened": 215,
    "about_city": 100,
    "read": 83,
}

KIND_LABELS = {
    "system": "Database or search system",
    "agency website": "Agency website",
    "records request": "Records request",
    "press office": "Press office",
    "meetings": "Meetings",
    "court": "Court records",
    "unidentifiable": "Not identified",
}
# Figure 5-1: three ways a reporter gets a record, each with its types in
# the order of the figure note.
ROUTES = (
    ("Look it up on the web or in data", ("agency website", "system", "court", "meetings")),
    ("Ask someone or file a request", ("press office", "records request")),
    ("Not identified", ("unidentifiable",)),
)
ASK = ROUTES[1][1]
# Figure 7-1 and the Method page's step 5 table, top to bottom.
COVERAGE_ORDER = (
    "court",
    "meetings",
    "system",
    "agency website",
    "records request",
    "press office",
    "unidentifiable",
)
TOOL_KINDS = (
    ("ai connector", "AI connector"),
    ("service", "Service"),
    ("open-source code", "Open-source code"),
)
PRICES = (
    ("free", "Free"),
    ("free tier plus paid", "Free tier plus paid"),
    ("paid", "Paid"),
    ("price not public", "Price not public"),
)
AI_INTERFACES = ("mcp", "both")
SPLITS = (("every", "Every use"), ("some", "Some uses"), ("none", "No use"))
VARIANTS = (("with", "With OpenCivicQuery"), ("without", "Without OpenCivicQuery"))
COUNTS_BY = (("sources", "Number of sources"), ("uses", "Number of uses"))

# Fill classes, defined in static/style.css. The blue steps are one ramp from
# the site's blue; the greys carry no data identity of their own.
BLUE, BLUE_MID, BLUE_LIGHT, GREY, PALE = "c-blue", "c-blue-mid", "c-blue-light", "c-grey", "c-pale"
# A label inside a fill is white on the dark blue and near-black on the rest.
ON_DARK = {BLUE}
# Marks are drawn for the eye only; their numbers are text elsewhere.
HIDDEN = 'aria-hidden="true" focusable="false"'
TABLE_SUMMARY = "See the numbers as a table"


# ---- Counting ----------------------------------------------------------------


def _objects(value: Any) -> list[dict[str, Any]]:
    return [item for item in value if isinstance(item, dict)] if isinstance(value, list) else []


def _tools_of(point: dict[str, Any], without: bool) -> set[str]:
    names = {str(n) for n in point.get("tools_named") or []} | {
        str(n) for n in point.get("tools_class") or []
    }
    return names - {AUTHOR_TOOL} if without else names


def count(data: dict[str, Any]) -> dict[str, Any]:
    """Every number the figures and the pages show, counted from the data."""
    stories = _objects(data.get("stories"))
    points = {str(p.get("name")): p for p in _objects(data.get("entry_points"))}
    tools = _objects(data.get("tools"))
    uses = [
        (story.get("id"), str(use.get("entry_point")))
        for story in stories
        for use in _objects(story.get("uses"))
    ]

    def kind_of(name: str) -> str:
        return str(points.get(name, {}).get("kind", ""))

    reach = Counter(len(set(p.get("stories") or [])) for p in points.values())
    covered: dict[str, set[str]] = {
        key: {name for name, p in points.items() if _tools_of(p, key == "without")}
        for key, _ in VARIANTS
    }
    coverage: dict[str, dict[str, dict[str, tuple[int, int]]]] = {}
    split: dict[str, dict[str, int]] = {}
    for key, _ in VARIANTS:
        coverage[key] = {
            "sources": {
                kind: (
                    sum(kind_of(n) == kind for n in covered[key]),
                    sum(kind_of(n) == kind for n in points),
                )
                for kind in COVERAGE_ORDER
            },
            "uses": {
                kind: (
                    sum(kind_of(n) == kind and n in covered[key] for _, n in uses),
                    sum(kind_of(n) == kind for _, n in uses),
                )
                for kind in COVERAGE_ORDER
            },
        }
        tally = Counter()
        for story in stories:
            flags = [
                str(use.get("entry_point")) in covered[key] for use in _objects(story.get("uses"))
            ]
            tally["every" if flags and all(flags) else "some" if any(flags) else "none"] += 1
        split[key] = {name: tally[name] for name, _ in SPLITS}
    return {
        "stories": len(stories),
        "records": sum(
            len(use.get("sources") or [])
            for story in stories
            for use in _objects(story.get("uses"))
        ),
        "sources": len(points),
        "uses": len(uses),
        "tools": len(tools),
        "sources_by_kind": Counter(kind_of(n) for n in points),
        "uses_by_kind": Counter(kind_of(n) for _, n in uses),
        "ask_stories": len({sid for sid, n in uses if kind_of(n) in ASK}),
        "reach": {n: reach.get(n, 0) for n in range(1, max(reach, default=0) + 1)},
        "tools_by": Counter((str(t.get("kind")), str(t.get("price_category"))) for t in tools),
        "ai_tools": sum(t.get("ai_interface") in AI_INTERFACES for t in tools),
        "coverage": coverage,
        "split": split,
    }


# ---- Small pieces ------------------------------------------------------------


def esc(value: Any) -> str:
    return html.escape(str(value))


def _pct(part: float, whole: float) -> str:
    """A share as an SVG percentage, short and exact enough for a pixel."""
    value = 100 * part / whole if whole else 0
    return f"{value:.3f}".rstrip("0").rstrip(".") + "%"


def _num(n: int) -> str:
    return f"{n:,}"


def _plural(n: int, one: str, many: str) -> str:
    return f"{_num(n)} {one if n == 1 else many}"


def _stacked_bar(
    parts: list[tuple[int, str, str]],
    track: int,
    height: int,
    *,
    labels: bool,
    square_start: bool,
) -> str:
    """One bar of touching blocks. `parts` holds (value, fill class, tooltip).
    Block widths are shares of `track`, so bars that share an axis use the
    same track. A 2px white line marks each join between blocks. With
    `labels`, a block wide enough prints its value at its leading edge; one
    that is narrow on a phone carries the class `tight`, which the style sheet
    hides there."""
    marks, joins, texts = [], [], []
    start = 0
    shown = [(v, c, t) for v, c, t in parts if v > 0]
    for i, (value, fill, tip) in enumerate(shown):
        x, w = _pct(start, track), _pct(value, track)
        marks.append(
            f'<rect class="mark {fill}" x="{x}" y="0" width="{w}" height="{height}" rx="3">'
            f"<title>{esc(tip)}</title></rect>"
        )
        if i == 0 and square_start:
            marks.append(f'<rect class="mark {fill}" x="0" y="0" width="3" height="{height}"/>')
        if i:
            joins.append(f'<line class="join" x1="{x}" x2="{x}" y1="0" y2="{height}"/>')
        share = value / track if track else 0
        if labels and share >= 0.05:
            tone = "on-dark" if fill in ON_DARK else "on-light"
            tight = " tight" if share < 0.12 else ""
            texts.append(
                f'<text class="seg-label {tone}{tight}" x="{x}" dx="6" y="{height / 2:g}" '
                f'dy="0.35em">{_num(value)}</text>'
            )
        start += value
    return (
        f'<svg class="bar" width="100%" height="{height}" {HIDDEN}>'
        + "".join(marks + joins + texts)
        + "</svg>"
    )


def _single_bar(value: int, track: int, height: int, tip: str) -> str:
    """One bar that grows from the left: a 4px round end, square at the start."""
    return (
        f'<svg class="bar" width="100%" height="{height}" {HIDDEN}>'
        f'<svg width="{_pct(value, track)}" height="{height}">'
        f'<rect class="mark {BLUE}" width="100%" height="{height}" rx="4">'
        f"<title>{esc(tip)}</title></rect>"
        f'<rect class="mark {BLUE}" width="4" height="{height}"/></svg></svg>'
    )


def _legend(items: list[tuple[str, str]]) -> str:
    """A legend: a swatch, then text. `items` holds (fill class, text)."""
    rows = "".join(
        f'<li><span class="swatch {fill}" aria-hidden="true"></span>{esc(text)}</li>'
        for fill, text in items
    )
    return f'<ul class="legend">{rows}</ul>'


def _table(
    head: list[str],
    rows: list[list[str]],
    *,
    total: list[str] | None = None,
    groups: frozenset[int] = frozenset(),
    note: str = "",
) -> str:
    """The table under a figure, in a disclosure. The first cell of a row is
    its header. Cells already hold escaped text. Rows whose index is in
    `groups` head a group of rows; `note` is a sentence under the table."""
    th = "".join(f'<th scope="col">{esc(h)}</th>' for h in head)
    body = []
    for i, row in enumerate([*rows, *([total] if total else [])]):
        cells = [f'<th scope="row">{row[0]}</th>']
        cells += [
            f'<td data-label="{esc(head[j])}">'
            f'<span class="cell-label">{esc(head[j])}</span>{cell}</td>'
            for j, cell in enumerate(row[1:], start=1)
        ]
        cls = " total" if total and i == len(rows) else " group" if i in groups else ""
        body.append(f'<tr class="row{cls}">{"".join(cells)}</tr>')
    after = f'<p class="fig-note">{esc(note)}</p>' if note else ""
    return (
        f'<details class="fig-table"><summary>{TABLE_SUMMARY}</summary>'
        f'<table class="prose-table"><thead><tr>{th}</tr></thead>'
        f"<tbody>{''.join(body)}</tbody></table>"
        f"{after}</details>"
    )


def _figure(fid: str, title: str, *parts: str) -> str:
    return (
        f'<figure class="fig" id="{fid}"><figcaption class="fig-title">{esc(title)}</figcaption>'
        + "".join(parts)
        + "</figure>"
    )


def _toggle(fid: str, key: str, legend: str, options: tuple[tuple[str, str], ...]) -> str:
    """A radio group that picks a version of a figure. Arrow keys move
    between its options, as in any radio group."""
    inputs = []
    for i, (value, label) in enumerate(options):
        iid = f"{fid}-{key}-{value}"
        checked = " checked" if i == 0 else ""
        inputs.append(
            f'<input type="radio" class="visually-hidden" id="{iid}" name="{fid}-{key}" '
            f'value="{value}"{checked}><label for="{iid}">{esc(label)}</label>'
        )
    return (
        f'<fieldset class="fig-toggle"><legend>{esc(legend)}</legend>{"".join(inputs)}</fieldset>'
    )


def _controls(*toggles: str) -> str:
    # Hidden until the script runs: without it, the first version shows and
    # the table under the figure holds every version.
    return f'<div class="fig-controls" hidden>{"".join(toggles)}</div>'


def _variant(key: str, first: bool, body: str) -> str:
    hidden = "" if first else " hidden"
    return f'<div class="fig-variant" data-variant="{key}"{hidden}>{body}</div>'


def _stat(number: str, words: str) -> str:
    return f'<p class="fig-stat"><span class="stat-n">{esc(number)}</span> {esc(words)}</p>'


# ---- The figures -------------------------------------------------------------


def figure_3(n: dict[str, Any]) -> str:
    c = README_COUNTS
    steps = [
        (c["entries"], "award entries", None),
        (c["stories"], "stories", "repeat entries for the same story across several awards."),
        (
            c["screened"],
            "stories",
            "work other than single stories and series with named stories (awards for a whole "
            "outlet or a whole career; photo, design and headline awards; opinion and reviews; "
            "student divisions; portfolios with no named story), and repeats under another title.",
        ),
        (c["about_city"], "stories", "stories that are not about San Francisco."),
        (c["read"], "stories", "stories whose full text I couldn’t read."),
        (
            n["stories"],
            "stories",
            "stories that used no government records, mostly arts, sports, religion and profile "
            "features.",
        ),
    ]
    rows = []
    for value, unit, removed in steps:
        note = f'<p class="funnel-removed">Removed: {esc(removed)}</p>' if removed else ""
        bar = _single_bar(value, c["entries"], 20, f"{_num(value)} {unit}")
        rows.append(
            '<li class="funnel-step"><p class="funnel-count">'
            f'<span class="funnel-n">{_num(value)}</span> {esc(unit)}</p>{bar}{note}</li>'
        )
    title = f"Figure 3: From {_num(c['entries'])} award entries to {_num(n['stories'])} stories"
    return _figure("figure-3", title, f'<ol class="funnel">{"".join(rows)}</ol>')


def figure_5_1(n: dict[str, Any]) -> str:
    by = n["uses_by_kind"]
    fills = (GREY, BLUE, PALE)
    parts, legend, rows, groups = [], [], [], set()
    for (route, kinds), fill in zip(ROUTES, fills, strict=True):
        ordered = sorted(kinds, key=lambda k: -by[k])
        total = sum(by[k] for k in kinds)
        for kind in ordered:
            parts.append(
                (by[kind], fill, f"{KIND_LABELS[kind]}: {_plural(by[kind], 'use', 'uses')}")
            )
        several = len(kinds) > 1
        detail = ", ".join(f"{KIND_LABELS[k]} {_num(by[k])}" for k in ordered) if several else ""
        legend.append((fill, f"{route}, {_num(total)}" + (f": {detail}" if detail else "")))
        groups.add(len(rows))
        rows.append([esc(route), esc(_num(total))])
        if several:
            rows += [[esc(KIND_LABELS[k]), esc(_num(by[k]))] for k in ordered]
    ask = sum(by[k] for k in ASK)
    title = (
        f"Figure 5-1: {_num(ask)} of {_num(n['uses'])} uses went to a press office "
        "or a records request channel"
    )
    visual = (
        '<div class="fig-split"><div class="fig-main">'
        + _stacked_bar(parts, n["uses"], 28, labels=True, square_start=False)
        + _legend(legend)
        + "</div>"
        + _stat(
            f"{_num(n['ask_stories'])} of {_num(n['stories'])} stories",
            "used a press office or a records request channel",
        )
        + "</div>"
    )
    table = _table(
        ["Type", "Uses"],
        rows,
        total=["Total", esc(_num(n["uses"]))],
        groups=frozenset(groups),
        note=(
            "Stories that used a press office or a records request channel: "
            f"{_num(n['ask_stories'])} of {_num(n['stories'])}."
        ),
    )
    return _figure("figure-5-1", title, visual, table)


def figure_5_2(n: dict[str, Any]) -> str:
    reach = n["reach"]
    top = max(reach.values(), default=0)
    plot, head, foot = 150, 22, 26
    base = head + plot
    slots = len(reach)
    marks = []
    for i, (stories, sources) in enumerate(reach.items()):
        x = _pct(i + 0.5, slots)
        h = 0 if not sources else max(2.0, plot * sources / top)
        tip = (
            f"Used by {_plural(stories, 'story', 'stories')}: "
            f"{_plural(sources, 'source', 'sources')}"
        )
        if h:
            marks.append(
                f'<rect class="mark {BLUE}" x="{x}" y="{base - h:g}" width="24" height="{h:g}" '
                f'rx="{4 if h >= 8 else 0}" transform="translate(-12 0)">'
                f"<title>{esc(tip)}</title></rect>"
            )
            if h >= 8:
                marks.append(
                    f'<rect class="mark {BLUE}" x="{x}" y="{base - 4:g}" width="24" height="4" '
                    'transform="translate(-12 0)"/>'
                )
        marks.append(
            f'<text class="col-value" x="{x}" y="{base - h - 6:g}" text-anchor="middle">'
            f"{_num(sources)}</text>"
        )
        marks.append(
            f'<text class="col-label" x="{x}" y="{base + 18}" text-anchor="middle">'
            f"{_num(stories)}</text>"
        )
    svg = (
        f'<svg class="columns" width="100%" height="{base + foot}" {HIDDEN}>'
        f'<line class="baseline" x1="0" x2="100%" y1="{base + 0.5}" y2="{base + 0.5}"/>'
        + "".join(marks)
        + "</svg>"
    )
    visual = (
        f'<div class="fig-columns">{svg}'
        '<p class="axis-title" aria-hidden="true">Number of stories that used a source</p></div>'
    )
    rows = [[esc(_num(stories)), esc(_num(sources))] for stories, sources in reach.items()]
    table = _table(
        ["Stories that used a source", "Sources"],
        rows,
        total=["Total", esc(_num(sum(reach.values())))],
    )
    single = reach.get(1, 0)
    title = (
        f"Figure 5-2: {_num(single)} of the {_num(n['sources'])} sources appear in only one story"
    )
    return _figure("figure-5-2", title, visual, table)


def figure_6(n: dict[str, Any]) -> str:
    by = n["tools_by"]
    fills = dict(zip([p for p, _ in PRICES], (BLUE, BLUE_MID, BLUE_LIGHT, PALE), strict=True))
    totals = {kind: sum(by[(kind, p)] for p, _ in PRICES) for kind, _ in TOOL_KINDS}
    track = max(totals.values(), default=0)
    rows_html, rows = [], []
    for kind, label in TOOL_KINDS:
        parts = [
            (
                by[(kind, price)],
                fills[price],
                f"{label}, {plabel}: {_plural(by[(kind, price)], 'tool', 'tools')}",
            )
            for price, plabel in PRICES
        ]
        rows_html.append(
            f'<li class="hbar-row"><span class="hbar-label">{esc(label)}</span>'
            f'<span class="hbar-value">{esc(_plural(totals[kind], "tool", "tools"))}</span>'
            + _stacked_bar(parts, track, 24, labels=True, square_start=True)
            + "</li>"
        )
        rows.append(
            [esc(label)] + [esc(_num(by[(kind, p)])) for p, _ in PRICES] + [esc(_num(totals[kind]))]
        )
    price_totals = {p: sum(by[(k, p)] for k, _ in TOOL_KINDS) for p, _ in PRICES}
    legend = _legend([(fills[p], f"{label} {_num(price_totals[p])}") for p, label in PRICES])
    title = (
        f"Figure 6: {_num(price_totals['free'])} of {_num(n['tools'])} tools are free, "
        f"and {_num(n['ai_tools'])} work with AI assistants"
    )
    visual = (
        '<div class="fig-split"><div class="fig-main">'
        + legend
        + f'<ul class="hbars">{"".join(rows_html)}</ul></div>'
        + _stat(f"{_num(n['ai_tools'])} of {_num(n['tools'])} tools", "work with AI assistants")
        + "</div>"
    )
    table = _table(
        ["Type", *[label for _, label in PRICES], "Total"],
        rows,
        total=["Total", *[esc(_num(price_totals[p])) for p, _ in PRICES], esc(_num(n["tools"]))],
        note=f"Tools that work with AI assistants: {_num(n['ai_tools'])} of {_num(n['tools'])}.",
    )
    return _figure("figure-6", title, visual, table)


def _of(part: int, whole: int, unit: tuple[str, str] | None = None) -> str:
    text = f"{_num(part)} of {_num(whole)}"
    return f"{text} {unit[0] if whole == 1 else unit[1]}" if unit else text


def figure_7_1(n: dict[str, Any]) -> str:
    units = {"sources": ("source", "sources"), "uses": ("use", "uses")}
    variants = []
    first = True
    for by, _ in COUNTS_BY:
        track = max(n["coverage"]["with"][by][k][1] for k in COVERAGE_ORDER)
        for key, _ in VARIANTS:
            table = n["coverage"][key][by]
            rows = []
            for kind in COVERAGE_ORDER:
                yes, total = table[kind]
                label = KIND_LABELS[kind]
                parts = [
                    (yes, BLUE, f"{label}: a tool says it covers {_of(yes, total, units[by])}"),
                    (
                        total - yes,
                        PALE,
                        f"{label}: no tool does for {_of(total - yes, total, units[by])}",
                    ),
                ]
                rows.append(
                    f'<li class="hbar-row"><span class="hbar-label">{esc(label)}</span>'
                    f'<span class="hbar-value">{esc(_of(yes, total, units[by]))}</span>'
                    + _stacked_bar(parts, track, 20, labels=False, square_start=True)
                    + "</li>"
                )
            yes = sum(table[k][0] for k in COVERAGE_ORDER)
            total = sum(table[k][1] for k in COVERAGE_ORDER)
            rows.append(
                '<li class="hbar-row hbar-total"><span class="hbar-label">Total</span>'
                f'<span class="hbar-value">{esc(_of(yes, total, units[by]))}</span></li>'
            )
            variants.append(
                _variant(f"{by}-{key}", first, f'<ul class="hbars">{"".join(rows)}</ul>')
            )
            first = False
    controls = _controls(
        _toggle("figure-7-1", "count", "Count by", COUNTS_BY),
        _toggle("figure-7-1", "tools", "Tools", VARIANTS),
    )
    legend = _legend([(BLUE, "A tool says it covers it"), (PALE, "No tool does")])
    head = ["Type"] + [
        f"{by.capitalize()}, {label[0].lower()}{label[1:]}"
        for by, _ in COUNTS_BY
        for _, label in VARIANTS
    ]
    cov = n["coverage"]
    rows = [
        [esc(KIND_LABELS[kind])]
        + [esc(_of(*cov[key][by][kind])) for by, _ in COUNTS_BY for key, _ in VARIANTS]
        for kind in COVERAGE_ORDER
    ]
    total = ["Total"] + [
        esc(
            _of(
                sum(cov[key][by][k][0] for k in COVERAGE_ORDER),
                sum(cov[key][by][k][1] for k in COVERAGE_ORDER),
            )
        )
        for by, _ in COUNTS_BY
        for key, _ in VARIANTS
    ]
    title = "Figure 7-1: For each type of source, how many a tool says it covers"
    return _figure(
        "figure-7-1",
        title,
        controls,
        legend,
        f'<div class="fig-variants">{"".join(variants)}</div>',
        _table(head, rows, total=total),
    )


def figure_7_2(n: dict[str, Any]) -> str:
    fills = {"every": BLUE, "some": BLUE_LIGHT, "none": PALE}
    variants = []
    for i, (key, _) in enumerate(VARIANTS):
        split = n["split"][key]
        squares = "".join(
            f'<span class="sq {fills[name]}"></span>' * split[name] for name, _ in SPLITS
        )
        legend = _legend([(fills[name], f"{label} {_num(split[name])}") for name, label in SPLITS])
        body = legend + f'<div class="squares" aria-hidden="true">{squares}</div>'
        variants.append(_variant(key, i == 0, body))
    controls = _controls(_toggle("figure-7-2", "tools", "Tools", VARIANTS))
    rows = [
        [esc(label)] + [esc(_num(n["split"][key][name])) for key, _ in VARIANTS]
        for name, label in SPLITS
    ]
    total = ["Total"] + [esc(_num(sum(n["split"][key].values()))) for key, _ in VARIANTS]
    # The caption gives both versions, since the switch changes the squares.
    every, every_without = (n["split"][key]["every"] for key, _ in VARIANTS)
    verb = "has" if every == 1 else "have"
    title = (
        f"Figure 7-2: Only {_num(every)} of {_num(n['stories'])} stories {verb} every use on a "
        f"source that a tool says it covers ({_num(every_without)} without {AUTHOR_TOOL})"
    )
    return _figure(
        "figure-7-2",
        title,
        controls,
        f'<div class="fig-variants">{"".join(variants)}</div>',
        _table(["Stories", *[label for _, label in VARIANTS]], rows, total=total),
    )


# ---- Page values -------------------------------------------------------------


def method_values(data: dict[str, Any]) -> dict[str, str]:
    n = count(data)
    return {
        "{{FIGURE_3}}": figure_3(n),
        "{{FIGURE_5_1}}": figure_5_1(n),
        "{{FIGURE_5_2}}": figure_5_2(n),
        "{{FIGURE_6}}": figure_6(n),
        "{{FIGURE_7_1}}": figure_7_1(n),
        "{{FIGURE_7_2}}": figure_7_2(n),
    }
