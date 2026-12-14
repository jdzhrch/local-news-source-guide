"use strict";

// Everything on the page is built with DOM methods and textContent, never
// innerHTML, so the model's sentence and the data cannot inject markup.
// Every link on the page comes from the page's own data file, except fixed
// links to this site's own pages: How to start, and a row on the Sources or
// Tools page.
//
// One script serves five pages: the home page (the question and its result
// card), Sources, Tools, Method (the switches on its figures) and Dataset (the
// list of stories). Each part starts only on the page that has it.

const MAX_CHARS = Number(document.body.dataset.maxChars) || 2000;

const MESSAGES = {
  refusal: "The guide could not answer that question. Try asking in a different way, about a beat, a topic or a kind of record.",
  network: "The guide could not be reached. Check your connection and try again.",
  interrupted: "The guide stopped before it found a match. Please try again.",
  data: "The guide’s data could not be loaded. Please reload the page.",
  too_broad: "Almost every story in the guide fits that. Tell me your beat, a story you are working on, or the record you need.",
  downgraded: "Nothing in this guide matched that. Try another wording, or tell me the record your story turns on.",
  nothing: "No story or source in the guide fits that. Try another wording, or tell me the record your story turns on.",
  off_task: "The guide cannot help with that. Ask about a beat, a story or a kind of record.",
};

// A label from a fixed table, or undefined. Only the table's own keys count,
// so a value named like a built-in property ("constructor") finds nothing.
function lookup(table, key) {
  return typeof key === "string" && Object.hasOwn(table, key) ? table[key] : undefined;
}

function el(tag, attrs, ...children) {
  const node = document.createElement(tag);
  for (const [key, value] of Object.entries(attrs || {})) {
    if (value === null || value === undefined || value === false) continue;
    if (key === "class") node.className = value;
    else node.setAttribute(key, value === true ? "" : value);
  }
  for (const child of children.flat(Infinity)) {
    if (child === null || child === undefined || child === false) continue;
    node.append(child instanceof Node ? child : document.createTextNode(String(child)));
  }
  return node;
}

function safeLink(url, text) {
  try {
    const parsed = new URL(url, window.location.href);
    if (parsed.protocol === "https:" || parsed.protocol === "http:") {
      return el("a", { href: parsed.href, target: "_blank", rel: "noopener noreferrer" }, text || url);
    }
  } catch (_) { /* fall through */ }
  return document.createTextNode(text || url);
}

// A long address as short readable text: host and path, cut near 40 characters.
function shortUrl(url) {
  try {
    const parsed = new URL(url);
    const text = (parsed.host.replace(/^www\./, "") + parsed.pathname).replace(/\/$/, "");
    return text.length > 40 ? `${text.slice(0, 39)}…` : text;
  } catch (_) {
    return url;
  }
}

// Text from the data file with its web addresses turned into short links.
const URL_IN_TEXT = /https?:\/\/[^\s<>()]+[^\s<>().,;:!?'"]/g;

function linkify(text) {
  const out = [];
  let last = 0;
  for (const m of text.matchAll(URL_IN_TEXT)) {
    if (m.index > last) out.push(text.slice(last, m.index));
    out.push(safeLink(m[0], shortUrl(m[0])));
    last = m.index + m[0].length;
  }
  if (last < text.length) out.push(text.slice(last));
  return out;
}

// ---- The result card -----------------------------------------------------
// The model only says where a question lands: stories, entry points or a
// tool, plus one reading sentence. Everything else on the card comes from the
// page's own data file, computed here.

// How many rows a long list shows before its "Show all" button.
const SHOWN_ROWS = 5;
const SHOWN_TOOLS = 2;

const TOOL_KIND_SHORT = { service: "service", "ai connector": "AI connector", "open-source code": "open-source code" };
const PRICE_ORDER = ["free", "free tier plus paid", "paid", "price not public"];

const guide = {
  data: null, // { stories: Map, points: Map, tools: Map } once loaded
  busy: false,
  input: null,
  send: null,
  result: null,
};

function indexData(data) {
  const points = objects(data.entry_points);
  const tools = objects(data.tools);
  return {
    stories: new Map(objects(data.stories).map((s) => [s.id, s])),
    points: new Map(points.map((p) => [str(p.name), p])),
    tools: new Map(tools.map((t) => [str(t.name), t])),
    // Each row's id on the Sources and Tools pages, in data order, so a link
    // from one page to a row on the other finds the same id.
    pointIds: rowIds("source", points.map((p) => p.name)),
    toolIds: rowIds("tool", tools.map((t) => t.name)),
  };
}

// An id for each row, made from its name: "source-congress-gov". A later row
// whose name makes an id already taken gets the first free number after it,
// so ids stay unique. Returns the ids in order, and by name; with two rows of
// one name the last wins, as in the maps of points and tools above.
function rowIds(prefix, names) {
  const used = new Set();
  const ids = names.map((name) => {
    const base = `${prefix}-${str(name).toLowerCase().replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "")}`;
    let id = base;
    for (let n = 2; used.has(id); n += 1) id = `${base}-${n}`;
    used.add(id);
    return id;
  });
  const byName = new Map(names.map((name, i) => [str(name), ids[i]]));
  return { list: ids, byName };
}

// No programming first (services and AI connectors), then by price, then by name.
function toolRank(tool) {
  const code = tool && tool.kind === "open-source code" ? 1 : 0;
  const price = PRICE_ORDER.indexOf(tool && tool.price_category);
  return [code, price < 0 ? PRICE_ORDER.length : price];
}

function compareTools(a, b) {
  const [ra, rb] = [toolRank(guide.data.tools.get(a)), toolRank(guide.data.tools.get(b))];
  return ra[0] - rb[0] || ra[1] - rb[1] || a.localeCompare(b);
}

// Every tool the data lists for an entry point, those that name it and those
// that say they cover its kind, each once, in tool order.
function pointTools(point) {
  return [...new Set([...list(point.tools_named), ...list(point.tools_class)].map(str))].sort(compareTools);
}

function limitsOf(point) {
  const limits = new Map();
  for (const limit of objects(point.tool_limits)) {
    const tool = str(limit.tool);
    const excludes = str(limit.excludes);
    if (tool && excludes) limits.set(tool, [...(limits.get(tool) || []), excludes]);
  }
  return limits;
}

// A tool's name, linked to its page, then its kind and price in quieter type:
// "OpenCivicQuery  AI connector, free".
function toolLabel(name) {
  const tool = guide.data.tools.get(name);
  if (!tool) return [name];
  const kind = lookup(TOOL_KIND_SHORT, tool.kind) || str(tool.kind);
  const status = lookup(STATUS_LABELS, tool.status);
  const meta = [kind, str(tool.price_category)].filter(Boolean).join(", ");
  return [
    tool.url ? safeLink(tool.url, name) : name,
    meta ? [" ", el("span", { class: "meta" }, meta)] : null,
    status ? el("span", { class: "tool-status" }, ` ${status}`) : null,
  ];
}

// The line for a source no tool covers, with the size of the tool list.
const noToolText = () => `None of the ${guide.data.tools.size} tools in my list says it covers this.`;

const limitText = (limits) => el("span", { class: "tool-limit" }, ` (its own pages say it leaves out ${limits.join("; ")})`);

// A list that shows its first rows and opens the rest in place at once.
function expandable(items, shown, noun, tag = "ul", cls = "rows") {
  const node = el(tag, { class: cls });
  const head = items.slice(0, shown);
  const rest = items.slice(shown);
  node.append(...head);
  if (!rest.length) return node;
  const button = el("button", { type: "button", class: "more" }, `Show all ${items.length} ${noun}`);
  button.addEventListener("click", () => {
    node.append(...rest);
    button.remove();
    // The button is gone, so focus moves to the first row it opened.
    rest[0].tabIndex = -1;
    rest[0].focus();
  });
  return el("div", null, node, button);
}

// The tools of one entry point as tags: the first two, and the rest behind "+N".
function toolTags(point) {
  const names = pointTools(point);
  const limits = limitsOf(point);
  if (!names.length) return el("p", { class: "tools-line none" }, noToolText());
  const item = (name) => el("li", { class: "tool" }, el("span", { class: "tag" }, toolLabel(name)),
    limits.has(name) ? limitText(limits.get(name)) : null);
  const line = el("ul", { class: "tools-line tags", "aria-label": "Tools" }, names.slice(0, SHOWN_TOOLS).map(item));
  const rest = names.slice(SHOWN_TOOLS);
  if (rest.length) {
    const button = el("button", { type: "button", class: "more plus" },
      `+${rest.length}`, el("span", { class: "visually-hidden" }, " more tools"));
    const holder = el("li", { class: "plus-item" }, button);
    button.addEventListener("click", () => {
      const added = rest.map(item);
      holder.replaceWith(...added);
      added[0].tabIndex = -1;
      added[0].focus();
    });
    line.append(holder);
  }
  return line;
}

const LETTERS = "ABCDEFGHIJKLMNOPQRSTUVWXYZ";
// A subject match draws the story-by-source matrix up to this many stories;
// past it the columns would not fit and each source shows a plain count.
const MATRIX_MAX = 8;

// One entry point: name, kind and level, then where to get it and its tools.
// `uses` is how the row shows the stories that used it: a text count, or for
// the matrix the set of story columns that used it. A press office is someone
// to contact, so it gets only how to reach it.
const isSilent = (point) => point.kind === "press office" || point.kind === "unidentifiable";

// Whether rows of these entry points show any tool.
const showsTools = (points) => points.some((point) => !isSilent(point) && pointTools(point).length > 0);

// The part of the How to start page for a tool's type, one part per type in
// the Tools list.
const START_PARTS = { "ai connector": "ai-connector", service: "service", "open-source code": "open-source-code" };
const startPart = (tool) => (tool && lookup(START_PARTS, tool.kind)) || "";

// One link per result to the How to start page, wherever the result lists tools.
function startLink(part) {
  return el("p", { class: "start-link" }, el("a", { href: part ? `/start#${part}` : "/start" }, "How to start using a tool"));
}

function pointRow(point, uses) {
  const name = pointName(point);
  const kind = [lookup(KIND_LABELS, point.kind) || str(point.kind), lookup(LEVEL_LABELS, point.level)].filter(Boolean).join(", ");
  const silent = isSilent(point);
  let middle = null;
  if (uses && uses.columns) {
    const { used, letters } = uses.columns;
    const on = letters.filter((_, i) => used.has(i));
    middle = [
      el("div", { class: "dots", "aria-hidden": "true" },
        letters.map((_, i) => el("span", { class: used.has(i) ? "dot on" : "dot", "data-col": String(i) }))),
      el("span", { class: "uses visually-hidden" }, ` Used by ${on.length} of ${letters.length} stories: ${on.join(", ")}.`),
    ];
  } else if (uses) {
    middle = el("span", { class: "uses" }, uses);
  }
  const shape = uses && uses.columns ? " dotted" : uses ? " counted" : "";
  return el("li", { class: `source${shape}` },
    el("div", { class: "src" },
      el("p", { class: "source-name" }, el("strong", null, point.url ? safeLink(point.url, name) : name),
        kind ? [" ", el("span", { class: "kind" }, kind)] : null)),
    middle,
    el("div", { class: "get" },
      point.how_to_get ? routeOf(str(point.how_to_get)) : null,
      silent ? null : toolTags(point)));
}

// "Where to get it" names one way or several in one sentence. Each way gets its
// own short line; the words stay the data's own. The sentence splits at a
// semicolon outside parentheses, before ", also available through", and
// between two outside services joined by "records and".
function waysOf(text) {
  const parts = [];
  let depth = 0;
  let start = 0;
  for (let i = 0; i < text.length; i += 1) {
    const c = text[i];
    if (c === "(") depth += 1;
    else if (c === ")") depth = Math.max(0, depth - 1);
    else if (depth === 0 && c === ";" && text[i + 1] === " ") {
      parts.push(text.slice(start, i));
      start = i + 2;
    }
  }
  parts.push(text.slice(start));
  return parts
    .flatMap((part) => part.split(/, (?=also available through )/))
    .flatMap((part) => {
      // No lookbehind: older Safari cannot parse one, and the whole script would stop.
      const pieces = part.split(/says it offers these records and (?=\S)/);
      return pieces.map((piece, i) => (i < pieces.length - 1 ? `${piece}says it offers these records` : piece));
    })
    .map((part) => part.trim())
    .filter(Boolean)
    .map((part) => {
      const line = part.charAt(0).toUpperCase() + part.slice(1);
      return /[.!?]$/.test(line) ? line : `${line}.`;
    });
}

function routeOf(text) {
  const ways = waysOf(text);
  if (ways.length < 2) return el("p", { class: "route" }, linkify(text));
  return el("ul", { class: "route ways" }, ways.map((way) => el("li", null, linkify(way))));
}

function storyRow(story) {
  const headline = str(story.headline) || str(story.title);
  return el("li", null,
    story.url ? safeLink(story.url, headline) : headline,
    " ", el("span", { class: "outlet" }, str(story.outlet) + (story.about_city === "partly" ? ", partly about San Francisco" : "")));
}

function plural(n, word) {
  if (n === 1) return `${n} ${word}`;
  return `${n} ${word.endsWith("y") ? `${word.slice(0, -1)}ies` : `${word}s`}`;
}

function storyList(ids) {
  const stories = ids.map((id) => guide.data.stories.get(id)).filter(Boolean);
  if (!stories.length) return null;
  // A single story needs no button: it shows at once.
  if (stories.length === 1) return el("section", { class: "part" }, el("h3", null, "Story"), el("ul", { class: "rows stories" }, storyRow(stories[0])));
  const node = el("ul", { class: "rows stories", hidden: true }, stories.map(storyRow));
  const button = el("button", { type: "button", class: "more", "aria-expanded": "false" },
    `Show the ${plural(stories.length, "story")}`);
  button.addEventListener("click", () => {
    node.hidden = !node.hidden;
    button.setAttribute("aria-expanded", String(!node.hidden));
    button.textContent = node.hidden ? `Show the ${plural(stories.length, "story")}` : "Hide the stories";
  });
  return el("section", { class: "part" }, button, node);
}

// Entry points of the stories, each with how many of the stories used it.
// Most used first; a source the story does not name comes last.
function sourcesOf(ids) {
  const counts = new Map();
  for (const id of ids) {
    const story = guide.data.stories.get(id);
    const names = new Set(objects(story && story.uses).map((use) => str(use.entry_point)));
    for (const name of names) counts.set(name, (counts.get(name) || 0) + 1);
  }
  // A source the story does not identify always goes last. Among the rest,
  // more stories first; within the same count, a source with a tool first.
  const point = (name) => guide.data.points.get(name) || {};
  const unnamed = (name) => (point(name).kind === "unidentifiable" ? 1 : 0);
  const toolless = (name) => (pointTools(point(name)).length ? 0 : 1);
  return [...counts].sort((a, b) => unnamed(a[0]) - unnamed(b[0]) || b[1] - a[1] ||
    toolless(a[0]) - toolless(b[0]) || a[0].localeCompare(b[0]));
}

// The matrix: one column per story, lettered, one row per source, a filled dot
// where that story used that source. Pointing at, tapping or focusing a dot or
// a letter names the story beside the letters and marks its column and its
// line in the key below.
function storyMatrix(ids, sources) {
  const stories = ids.map((id) => guide.data.stories.get(id));
  const letters = stories.map((_, i) => LETTERS[i]);
  const usedBy = new Map();
  stories.forEach((story, i) => {
    for (const use of objects(story.uses)) {
      const name = str(use.entry_point);
      if (!usedBy.has(name)) usedBy.set(name, new Set());
      usedBy.get(name).add(i);
    }
  });
  const headline = (story) => str(story.headline) || str(story.title);
  // One readout per story, stacked in the same place; only the lit one shows.
  // The place is as tall as the longest, so naming a story never moves or
  // covers anything.
  const readouts = el("div", { class: "readouts", "aria-hidden": "true" }, stories.map((story, i) =>
    el("p", { class: "readout", "data-col": String(i) },
      el("span", { class: "readout-letter" }, letters[i]), " ",
      el("span", { class: "readout-title" }, headline(story)), " ", el("span", { class: "outlet" }, str(story.outlet)))));
  const head = el("div", { class: "mhead" },
    el("h3", null, "Sources"),
    el("div", { class: "letters" }, stories.map((story, i) => el("button", {
      type: "button", class: "letter", "data-col": String(i), "aria-pressed": "false",
      "aria-label": `${letters[i]}: ${headline(story)}, ${str(story.outlet)}`,
    }, letters[i]))),
    readouts);
  const rows = sources.map(([name]) => {
    const point = guide.data.points.get(name) || { name };
    return pointRow(point, { columns: { used: usedBy.get(name) || new Set(), letters } });
  });
  const key = el("ol", { class: "rows key" }, stories.map((story, i) => {
    const row = storyRow(story);
    row.dataset.col = String(i);
    row.prepend(el("span", { class: "key-letter" }, letters[i]), " ");
    return row;
  }));
  const matrix = el("section", { class: `part matrix cols-${letters.length}` },
    head, expandable(rows, SHOWN_ROWS, "sources", "ul", "rows mrows"));
  const keyPart = el("section", { class: "part matrix-key" }, el("h3", null, "Stories"), key);

  // Which column is lit: the one under the pointer or focus, else the one a
  // tap pinned.
  let pinned = null;
  const light = (col) => {
    for (const node of [...matrix.querySelectorAll(".lit"), ...key.querySelectorAll(".lit")]) node.classList.remove("lit");
    if (col === null) return;
    const sel = `[data-col="${col}"]`;
    for (const node of [...matrix.querySelectorAll(sel), ...key.querySelectorAll(sel)]) node.classList.add("lit");
  };
  const colOf = (event) => {
    const node = event.target.closest && event.target.closest("[data-col]");
    return node ? node.dataset.col : null;
  };
  for (const part of [matrix, key]) {
    // Off a dot or a letter, the pinned column (if any) shows again.
    part.addEventListener("mouseover", (event) => light(colOf(event) ?? pinned));
    part.addEventListener("mouseleave", () => light(pinned));
  }
  const pin = (col) => {
    pinned = col;
    for (const button of matrix.querySelectorAll("button.letter")) {
      button.setAttribute("aria-pressed", String(button.dataset.col === pinned));
    }
    light(pinned);
  };
  matrix.addEventListener("click", (event) => {
    const col = colOf(event);
    // Any other click (such as "Show all" adding rows) keeps the pinned
    // column marked on every row.
    if (col === null) light(pinned);
    else pin(pinned === col ? null : col);
  });
  matrix.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && pinned !== null) pin(null);
  });
  matrix.addEventListener("focusin", (event) => {
    const col = colOf(event);
    if (col !== null) light(col);
  });
  matrix.addEventListener("focusout", () => light(pinned));
  return [matrix, keyPart];
}

function subjectCard(match) {
  const ids = match.stories.filter((id) => guide.data.stories.has(id));
  const partly = ids.filter((id) => guide.data.stories.get(id).about_city === "partly").length;
  const sources = sourcesOf(ids);
  const link = showsTools(sources.map(([name]) => guide.data.points.get(name) || {})) ? startLink() : null;
  const one = ids.length === 1;
  const summary = `${plural(ids.length, "story")} ${one ? "matches" : "match"}${partly ? `, ${partly} partly about San Francisco` : ""}. ` +
    `${one ? "It" : "They"} used ${plural(sources.length, "source")}.`;
  if (!one && ids.length <= MATRIX_MAX) {
    const [matrix, keyPart] = storyMatrix(ids, sources);
    return [el("p", { class: "summary" }, summary), matrix, link, keyPart];
  }
  const rows = sources.map(([name, n]) => {
    const point = guide.data.points.get(name) || { name };
    return pointRow(point, one ? "" : `${n} of ${ids.length} stories`);
  });
  return [
    el("p", { class: "summary" }, summary),
    el("section", { class: `part ${one ? "plain" : "counted"}` }, el("h3", null, "Sources"), expandable(rows, SHOWN_ROWS, "sources")),
    link,
    storyList(ids),
  ];
}

function pointsUsedBy(points) {
  return [...new Set(points.flatMap((p) => list(p.stories)))].sort((a, b) => a - b);
}

function recordCard(match) {
  const points = match.entry_points.map((name) => guide.data.points.get(name)).filter(Boolean);
  const rows = points.map((p) => pointRow(p, plural(list(p.stories).length, "story") + " used it"));
  return [
    el("p", { class: "summary" }, `${plural(points.length, "source")} to get this.`),
    el("section", { class: "part" }, expandable(rows, SHOWN_ROWS, "sources")),
    showsTools(points) ? startLink() : null,
    storyList(pointsUsedBy(points)),
  ];
}

// Which tools cover a kind of record: each tool once, with the entry points it
// covers, then the entry points no tool covers.
function toolsForKindCard(match) {
  const points = match.entry_points.map((name) => guide.data.points.get(name)).filter(Boolean);
  const covers = new Map();
  for (const point of points) {
    for (const name of pointTools(point)) covers.set(name, [...(covers.get(name) || []), point]);
  }
  // Tool order, and within the same kind and price, the tool that covers more
  // of these places first.
  const names = [...covers.keys()].sort((a, b) => {
    const [ra, rb] = [toolRank(guide.data.tools.get(a)), toolRank(guide.data.tools.get(b))];
    return ra[0] - rb[0] || ra[1] - rb[1] || covers.get(b).length - covers.get(a).length || a.localeCompare(b);
  });
  // Each place the tool covers, with what the tool's own pages say it leaves
  // out there, as on the other cards.
  const coveredPlace = (name, point, i) => {
    const limits = limitsOf(point).get(name);
    return [i ? "; " : "", pointName(point), limits ? limitText(limits) : null];
  };
  const toolRows = names.map((name) => el("li", { class: "source" },
    el("div", { class: "src" }, el("p", { class: "source-name" }, toolLabel(name))),
    el("div", { class: "get" },
      el("p", { class: "route" }, label("Covers: "), covers.get(name).flatMap((p, i) => coveredPlace(name, p, i))))));
  const bare = points.filter((p) => !pointTools(p).length);
  const bareRows = bare.map((p) => pointRow(p, ""));
  const covered = points.length - bare.length;
  // With one source, "all" and "any of" read wrong, so name it as "the 1 source".
  const places = plural(points.length, "source");
  const every = points.length === 1 ? `the ${places}` : `all ${places}`;
  const anyOf = points.length === 1 ? `the ${places}` : `any of the ${places}`;
  const summary = !names.length
    ? `No tool in my list says it covers ${anyOf} to get this.`
    : `${plural(names.length, "tool")} in my list ${names.length === 1 ? "says it covers" : "say they cover"} ` +
      `${covered === points.length ? every : `${covered} of the ${places}`} to get this` +
      (bare.length ? `; no tool says it covers the other ${bare.length}.` : ".");
  return [
    el("p", { class: "summary" }, summary),
    names.length ? el("section", { class: "part" }, el("h3", null, "Tools"), expandable(toolRows, SHOWN_ROWS, "tools")) : null,
    names.length ? startLink() : null,
    bare.length ? el("section", { class: "part" }, el("h3", null, "No tool in my list says it covers these"), expandable(bareRows, SHOWN_ROWS, "sources")) : null,
  ];
}

// The entry points a tool names, and those of a kind it says it covers, each
// list most used first.
function toolPlaces(name) {
  const named = [];
  const sameKind = [];
  for (const point of guide.data.points.values()) {
    if (list(point.tools_named).map(str).includes(name)) named.push(point);
    else if (list(point.tools_class).map(str).includes(name)) sameKind.push(point);
  }
  const byUse = (a, b) => list(b.stories).length - list(a.stories).length || str(a.name).localeCompare(str(b.name));
  return [named.sort(byUse), sameKind.sort(byUse)];
}

// A tool card and a Tools page row list the sources a tool names, then those
// it covers through a claim on a whole class of sources.
const GROUP_SOURCES = "Sources in this guide that belong to a group it says it covers";
const NO_SOURCE = "No source in this guide is named by it or belongs to a group it says it covers.";

function toolCard(match) {
  const tool = guide.data.tools.get(match.tool);
  if (!tool) return [el("p", null, MESSAGES.nothing), exampleList()];
  const [named, sameKind] = toolPlaces(match.tool);
  const row = (point) => {
    const limits = limitsOf(point).get(match.tool);
    return el("li", { class: "place" },
      el("span", { class: "place-name" }, pointName(point), limits ? limitText(limits) : null),
      " ", el("span", { class: "uses" }, `${plural(list(point.stories).length, "story")} used it`));
  };
  const period = str(tool.period);
  return [
    el("p", { class: "tool-head" }, toolLabel(match.tool)),
    el("div", { class: "covers" },
      el("p", null, label("Records: "), str(tool.record_types)),
      el("p", null, label("Places: "), str(tool.places)),
      period && period !== "not stated" ? el("p", null, label("Period: "), period) : null),
    startLink(startPart(tool)),
    named.length ? el("section", { class: "part" }, el("h3", null, "Sources in this guide it names"),
      expandable(named.map(row), SHOWN_ROWS, "sources")) : null,
    sameKind.length ? el("section", { class: "part" }, el("h3", null, GROUP_SOURCES),
      expandable(sameKind.map(row), SHOWN_ROWS, "sources")) : null,
    !named.length && !sameKind.length ? el("p", null, NO_SOURCE) : null,
  ];
}

// The opening's example questions again, each a short label that asks the
// full question it carries.
function exampleList() {
  const examples = document.querySelectorAll("#examples button.example");
  return el("div", { class: "try" }, el("span", { class: "try-label", "aria-hidden": "true" }, "Try"),
    el("ul", { class: "examples", "aria-label": "Example questions" },
      [...examples].map((b) => el("li", null,
        el("button", { type: "button", class: "example", "data-question": b.dataset.question }, b.textContent)))));
}

const CARDS = { subject: subjectCard, record: recordCard, tools_for_kind: toolsForKindCard, tool: toolCard };

function renderMatch(match) {
  const reading = str(match.reading);
  const build = lookup(CARDS, match.kind);
  if (match.downgraded) {
    // The reading was written for a match the server could not keep, so the
    // card says plainly that nothing matched.
    return [reading ? el("h2", { class: "reading" }, reading) : null,
      el("p", { class: "summary" }, MESSAGES.downgraded), exampleList()];
  }
  if (!build) {
    return [el("h2", { class: "reading message" }, reading || lookup(MESSAGES, match.kind) || MESSAGES.nothing), exampleList()];
  }
  return [reading ? el("h2", { class: "reading" }, reading) : null, ...build(match)];
}

function showCard(children, { busy = false } = {}) {
  const card = el("article", { class: "card", tabindex: "-1", "aria-busy": busy ? "true" : null }, children);
  guide.result.replaceChildren(card);
  return card;
}

function setBusy(busy) {
  guide.busy = busy;
  guide.send.disabled = busy;
  guide.input.readOnly = busy;
  for (const button of document.querySelectorAll("button.example")) button.disabled = busy;
}

async function readLines(response, onLine) {
  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let cut;
    while ((cut = buffer.indexOf("\n")) >= 0) {
      const line = buffer.slice(0, cut).trim();
      buffer = buffer.slice(cut + 1);
      if (line) onLine(JSON.parse(line));
    }
  }
}

async function ask(text) {
  if (guide.busy) return;
  setBusy(true);
  // After the first question the opening steps aside: the question line moves
  // to the top and the result sits under it.
  document.getElementById("ask").classList.add("asked");
  const status = showCard(el("p", { class: "status", role: "status" }, "Matching your question"), { busy: true });
  status.scrollIntoView({ block: "nearest" });
  let closing = null;
  try {
    const response = await fetch("/api/match", {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ question: text }),
    });
    if (!response.ok) {
      let message = MESSAGES.network;
      try {
        message = (await response.json()).error || message;
      } catch (_) { /* keep the generic message */ }
      closing = { type: "error", message };
    } else {
      await readLines(response, (event) => {
        if (["match", "refusal", "error"].includes(event.type)) closing = event;
      });
    }
  } catch (_) {
    closing = closing || { type: "error", message: MESSAGES.network };
  }

  let children;
  if (closing && closing.type === "match") {
    try {
      if (!guide.data) guide.data = indexData(await dataReady);
      children = renderMatch({
        kind: str(closing.kind),
        reading: str(closing.reading),
        stories: list(closing.stories),
        entry_points: list(closing.entry_points).map(str),
        tool: str(closing.tool),
        downgraded: closing.downgraded === true,
      });
    } catch (_) {
      children = [el("p", { class: "notice" }, MESSAGES.data)];
    }
  } else if (closing && closing.type === "refusal") {
    children = [el("p", { class: "notice" }, MESSAGES.refusal)];
  } else {
    children = [el("p", { class: "notice" }, (closing && closing.message) || MESSAGES.interrupted)];
  }
  const card = showCard(children);
  setBusy(false);
  const still = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  card.scrollIntoView({ block: "start", behavior: still ? "auto" : "smooth" });
  card.focus({ preventScroll: true });
}

function updateCounter() {
  const left = MAX_CHARS - guide.input.value.length;
  document.getElementById("counter").textContent = left < 300 ? `${left} characters left` : "";
}

function setupAsk() {
  guide.input = document.getElementById("question");
  guide.send = document.getElementById("send");
  guide.result = document.getElementById("result");
  const form = document.getElementById("ask-form");

  form.addEventListener("submit", (event) => {
    event.preventDefault();
    const text = guide.input.value.trim();
    if (!text || guide.busy || text.length > MAX_CHARS) return;
    ask(text);
  });
  guide.input.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && !event.shiftKey && !event.isComposing) {
      event.preventDefault();
      form.requestSubmit();
    }
  });
  guide.input.addEventListener("input", updateCounter);
  // On the home page the site name leads back to the opening in place, with
  // no reload, and does nothing while a question is running. A click with a
  // modifier key, such as one to open a new tab, works as a plain link.
  document.querySelector(".home").addEventListener("click", (event) => {
    if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return;
    event.preventDefault();
    if (guide.busy) return;
    document.getElementById("ask").classList.remove("asked");
    guide.result.replaceChildren();
    guide.input.value = "";
    updateCounter();
  });
  // An example question is fixed page text. A click puts it in the box and
  // asks it, as if the reporter had typed it.
  document.getElementById("ask").addEventListener("click", (event) => {
    const button = event.target.closest("button.example");
    if (!button || button.disabled || guide.busy) return;
    const question = button.dataset.question || button.textContent;
    guide.input.value = question;
    updateCounter();
    ask(question);
  });
}

// ---- Labels and small helpers ---------------------------------------------
// The result card and the Sources and Tools pages read the guide data file
// that the data repo builds together with the model's knowledge text, so all
// show the same content.

const KIND_LABELS = {
  system: "Database or search system",
  "agency website": "Agency website",
  "records request": "Records request",
  "press office": "Press office",
  meetings: "Meetings",
  court: "Court records",
  unidentifiable: "Not identified",
};
const LEVEL_LABELS = { city: "city", state: "state", federal: "federal", "other local": "other local government" };
const AI_LABELS = {
  mcp: "AI connector",
  api: "API",
  both: "AI connector and API",
  none: "No",
  "not stated": "Not stated",
};
const TOOL_KIND_LABELS = { service: "Service", "ai connector": "AI connector", "open-source code": "Open-source code" };
const GIVES_LABELS = {
  content: "The records themselves",
  pointer: "Links or alerts only",
  both: "Records, and links or alerts",
  "not stated": "Not stated",
};
const OBTAINED_LABELS = {
  "public online": "public online",
  "told to reporter": "told to the reporter",
  "court filing": "court filing",
  "records request": "records request",
  "archive visit": "archive visit",
};
const STATUS_LABELS = {
  "not reachable": "Website not reachable on the days I read its pages",
  closed: "Closed",
};
// Raw price texts that say nothing beyond the price category.
const PLAIN_PRICES = new Set(["", "free", "paid", "free tier", "not stated"]);

const list = (value) => (Array.isArray(value) ? value : []);
const isObject = (value) => value !== null && typeof value === "object" && !Array.isArray(value);
const objects = (value) => list(value).filter(isObject);
const str = (value) => (value === null || value === undefined ? "" : String(value));
const label = (text) => el("span", { class: "label" }, text);
const capitalize = (text) => (text ? text.charAt(0).toUpperCase() + text.slice(1) : text);

function pointName(point) {
  const name = str(point.name);
  return point.kind === "unidentifiable" ? name.replace(/^unidentifiable:\s*/i, "") : name;
}

// ---- Rows that open ---------------------------------------------------------
// On the Sources and Tools pages each row's name is a button. It opens a
// second row under it with more about that source or tool, built the first
// time it opens. A link from the other page, such as /tools#tool-courtlistener,
// opens that row when the page loads. The opened row's id starts with
// "detail-", a start no row's own id has, so a name such as "X detail" can
// never take the id of the row that X opens.

function opener(id, name, columns, build) {
  const detailId = `detail-${id}`;
  const detail = el("tr", { class: "detail-row", id: detailId, hidden: true });
  const button = el("button", { type: "button", class: "toggle", "aria-expanded": "false", "aria-controls": detailId }, name);
  const open = (state) => {
    if (state && !detail.firstChild) detail.append(el("td", { colspan: String(columns) }, build()));
    detail.hidden = !state;
    button.setAttribute("aria-expanded", String(state));
  };
  button.addEventListener("click", () => open(detail.hidden));
  return { button, detail, open };
}

// A row the filters hide shows again once they are cleared.
function openFromHash(rows, showAll) {
  const id = location.hash.slice(1);
  const row = id && rows.find((r) => r.id === id);
  if (!row) return;
  if (!row.node.isConnected) showAll();
  row.toggle.open(true);
  if (typeof row.node.scrollIntoView === "function") row.node.scrollIntoView({ block: "start" });
  row.toggle.button.focus({ preventScroll: true });
}

// The stories in the data file that used an entry point, in the data's order.
const storiesOf = (point) => list(point.stories).map((id) => guide.data.stories.get(id)).filter(Boolean);

// Text as the Sources and Tools searches compare it: lower case, with every
// left and right single quote written as a straight apostrophe. The data
// mostly writes "California’s" and sometimes "Mayor's", and a reporter
// may type either, so the query and the searched text both go through this.
const searchable = (text) => str(text).toLowerCase().replace(/[\u2018\u2019]/g, "'");

// A cell of the Sources or Tools table. On a narrow screen the table's head
// is hidden and the cells of a row stack, so each cell starts with its
// column's name as text of its own, which the style sheet shows only there.
// A screen reader then reads the name with the value, as a sighted reader
// sees it.
function cell(column, attrs, ...children) {
  return el("td", { ...attrs, "data-label": column }, el("span", { class: "cell-label" }, column), ...children);
}

// ---- Sources page -----------------------------------------------------------
// One row per entry point: name, type, where to get it, how many stories used
// it and how many tools say they cover it. Most used first; a source the
// stories do not identify always goes last.

// What a story needed from a source, and the record that answered it.
function recordItem(need, record) {
  const item = isObject(record) ? record : { source: str(record) };
  const name = str(item.source);
  const obtained = lookup(OBTAINED_LABELS, item.obtained);
  return el("li", null,
    need ? el("span", { class: "need" }, str(need)) : null,
    name ? el("span", { class: "answer" }, label("Record: "),
      item.official_url ? safeLink(item.official_url, name) : name,
      obtained ? [" ", el("span", { class: "kind" }, obtained)] : null) : null);
}

// The needs and records of every use of one entry point in one story.
function recordsOf(story, name) {
  return objects(story.uses).filter((use) => str(use.entry_point) === name).flatMap((use) => {
    const needs = list(use.needs);
    const records = list(use.sources);
    return Array.from({ length: Math.max(needs.length, records.length) }, (_, i) => recordItem(needs[i], records[i]));
  });
}

// A tool's name, linked to its row on the Tools page, then its type and price
// in quieter type.
function toolLink(name) {
  const tool = guide.data.tools.get(name);
  const id = guide.data.toolIds.byName.get(name);
  if (!tool || !id) return [name];
  const kind = lookup(TOOL_KIND_SHORT, tool.kind) || str(tool.kind);
  const meta = [kind, str(tool.price_category)].filter(Boolean).join(", ");
  return [el("a", { href: `/tools#${id}` }, name), meta ? [" ", el("span", { class: "meta" }, meta)] : null];
}

// The tools that name this source, then those that say they cover its kind.
function toolGroups(point) {
  const limits = limitsOf(point);
  const named = [...new Set(list(point.tools_named).map(str))].sort(compareTools);
  const sameKind = [...new Set(list(point.tools_class).map(str))].filter((name) => !named.includes(name)).sort(compareTools);
  if (!named.length && !sameKind.length) return [el("p", { class: "detail-part none" }, noToolText())];
  const item = (name) => el("li", null, toolLink(name), limits.has(name) ? limitText(limits.get(name)) : null);
  const group = (title, names) => (names.length
    ? el("section", { class: "detail-part" }, el("h2", null, title), el("ul", { class: "tool-list" }, names.map(item)))
    : null);
  return [group("Tools that say they cover this source", named), group("Tools that say they cover a whole group this source belongs to", sameKind)];
}

function sourceDetail(point) {
  const name = str(point.name);
  const stories = storiesOf(point).map((story) => {
    const row = storyRow(story);
    const records = recordsOf(story, name);
    if (records.length) row.append(el("ul", { class: "needs" }, records));
    return row;
  });
  return el("div", { class: "detail" },
    el("section", { class: "detail-part" }, el("h2", null, "Stories that used it"), el("ul", { class: "used" }, stories)),
    // A source the stories do not identify skips the line that no tool covers it.
    point.kind === "unidentifiable" && !pointTools(point).length ? null : toolGroups(point));
}

// Search covers what a source's row shows and what it shows once it opens:
// its stories, what each needed, each record with how the story got it, and
// its tools with what each tool's own pages say it leaves out.
function sourceText(point) {
  const name = str(point.name);
  const tools = pointTools(point);
  const limits = limitsOf(point);
  const parts = [pointName(point), lookup(KIND_LABELS, point.kind), lookup(LEVEL_LABELS, point.level), point.how_to_get,
    ...tools, ...tools.flatMap((tool) => limits.get(tool) || [])];
  for (const story of storiesOf(point)) {
    parts.push(story.headline, story.title, story.outlet);
    for (const use of objects(story.uses)) {
      if (str(use.entry_point) !== name) continue;
      parts.push(...list(use.needs));
      for (const record of list(use.sources)) {
        const item = isObject(record) ? record : { source: record };
        parts.push(item.source, lookup(OBTAINED_LABELS, item.obtained));
      }
    }
  }
  return searchable(parts.map(str).join(" "));
}

function renderSources(data) {
  const body = document.getElementById("source-rows");
  const search = document.getElementById("source-search");
  const kind = document.getElementById("source-kind");
  const count = document.getElementById("source-count");
  const unnamed = (point) => (point.kind === "unidentifiable" ? 1 : 0);
  const rows = objects(data.entry_points).map((point, i) => {
    const id = guide.data.pointIds.list[i];
    const used = storiesOf(point).length;
    const toggle = opener(id, pointName(point), 5, () => sourceDetail(point));
    const kindText = [lookup(KIND_LABELS, point.kind) || str(point.kind), lookup(LEVEL_LABELS, point.level)].filter(Boolean).join(", ");
    const node = el("tr", { class: "source-row", id },
      el("th", { scope: "row" }, toggle.button),
      cell("Type", null, kindText),
      cell("Where to get it", null, point.how_to_get ? routeOf(str(point.how_to_get)) : null),
      cell("Stories that used it", { class: "num" }, String(used)),
      cell("Tools that say they cover it", { class: "num" }, String(pointTools(point).length)));
    return { id, node, toggle, point, used, name: pointName(point), kind: str(point.kind), text: sourceText(point) };
  });
  rows.sort((a, b) => unnamed(a.point) - unnamed(b.point) || b.used - a.used || a.name.localeCompare(b.name));
  const apply = () => {
    const q = searchable(search.value.trim());
    let shown = 0;
    body.replaceChildren();
    for (const row of rows) {
      if ((!q || row.text.includes(q)) && (!kind.value || row.kind === kind.value)) {
        body.append(row.node, row.toggle.detail);
        shown += 1;
      }
    }
    count.textContent = `Showing ${shown} of ${rows.length} sources`;
  };
  for (const control of [search, kind]) control.addEventListener("input", apply);
  apply();
  const showAll = () => {
    search.value = "";
    kind.value = "";
    apply();
  };
  openFromHash(rows, showAll);
  window.addEventListener("hashchange", () => openFromHash(rows, showAll));
}

// ---- Tools page -------------------------------------------------------------
// One row per tool. The type buttons above the table filter it, together with
// the search box and the price. A tool's name opens what it says it covers in
// this guide, the first step for its type and its official website.

function toolDetail(tool) {
  const name = str(tool.name);
  const [named, sameKind] = toolPlaces(name);
  const row = (point) => {
    const limits = limitsOf(point).get(name);
    const id = guide.data.pointIds.byName.get(str(point.name));
    return el("li", { class: "place" },
      el("span", { class: "place-name" }, id ? el("a", { href: `/sources#${id}` }, pointName(point)) : pointName(point),
        limits ? limitText(limits) : null),
      " ", el("span", { class: "uses" }, `${plural(storiesOf(point).length, "story")} used it`));
  };
  const places = (title, points) => (points.length
    ? el("section", { class: "detail-part" }, el("h2", null, title), expandable(points.map(row), SHOWN_ROWS, "sources", "ul", "places"))
    : null);
  // The first step for the tool's type is the same sentence as above the table.
  const type = [...document.querySelectorAll("li.type")].find((li) => li.dataset.kind === str(tool.kind));
  const step = type && type.querySelector(".first-step");
  return el("div", { class: "detail" },
    places("Sources in this guide it names", named),
    places(GROUP_SOURCES, sameKind),
    !named.length && !sameKind.length
      ? el("p", { class: "detail-part none" }, NO_SOURCE) : null,
    el("section", { class: "detail-part" }, el("h2", null, "How to start"), step ? step.cloneNode(true) : startLink(startPart(tool))),
    tool.url ? el("p", { class: "detail-part official" }, label("Official website: "), safeLink(tool.url, shortUrl(tool.url))) : null);
}

function renderTools(data) {
  const body = document.getElementById("tool-rows");
  const search = document.getElementById("tool-search");
  const price = document.getElementById("tool-price");
  const buttons = [...document.querySelectorAll("button.type-button")];
  const count = document.getElementById("tool-count");
  let kind = "";
  const rows = objects(data.tools).map((tool, i) => {
    const id = guide.data.toolIds.list[i];
    const name = str(tool.name);
    const rawPrice = str(tool.price);
    const category = str(tool.price_category);
    const status = lookup(STATUS_LABELS, tool.status);
    const period = str(tool.period);
    const toggle = opener(id, name, 6, () => toolDetail(tool));
    const covers = el("div", { class: "covers" },
      el("p", null, label("Records: "), str(tool.record_types)),
      el("p", null, label("Places: "), str(tool.places)),
      period && period !== "not stated" ? el("p", null, label("Period: "), period) : null);
    const node = el("tr", { class: "tool-row", id },
      el("th", { scope: "row" }, toggle.button,
        status ? el("span", { class: "tool-status" }, status) : null),
      cell("Type", null, lookup(TOOL_KIND_LABELS, tool.kind) || str(tool.kind)),
      cell("Price", null, capitalize(category),
        PLAIN_PRICES.has(rawPrice.trim().toLowerCase()) ? null : el("span", { class: "price-detail" }, rawPrice)),
      cell("What the tool says it covers", null, covers),
      cell("What it gives", null, lookup(GIVES_LABELS, tool.gives) || str(tool.gives)),
      cell("AI connector or API", null, lookup(AI_LABELS, tool.ai_interface) || str(tool.ai_interface)));
    const text = searchable([name, tool.record_types, tool.places, period, category, rawPrice, status,
      lookup(TOOL_KIND_LABELS, tool.kind), lookup(GIVES_LABELS, tool.gives), lookup(AI_LABELS, tool.ai_interface),
      // A maker may call an AI connector an MCP server, so a search for "MCP" finds these too.
      /^(mcp|both)$/.test(str(tool.ai_interface)) ? "MCP server" : ""].map(str).join(" "));
    return { id, node, toggle, text, price: category, kind: str(tool.kind) };
  });
  const apply = () => {
    const q = searchable(search.value.trim());
    let shown = 0;
    body.replaceChildren();
    for (const row of rows) {
      if ((!q || row.text.includes(q)) && (!price.value || row.price === price.value) && (!kind || row.kind === kind)) {
        body.append(row.node, row.toggle.detail);
        shown += 1;
      }
    }
    count.textContent = `Showing ${shown} of ${rows.length} tools`;
  };
  for (const control of [search, price]) control.addEventListener("input", apply);
  // One type at a time; "All types" shows every type again.
  const pick = (button) => {
    kind = (button && button.dataset.kind) || "";
    for (const other of buttons) other.setAttribute("aria-pressed", String(other === button));
    apply();
  };
  for (const button of buttons) button.addEventListener("click", () => pick(button));
  apply();
  const showAll = () => {
    search.value = "";
    price.value = "";
    pick(buttons.find((button) => !button.dataset.kind));
  };
  openFromHash(rows, showAll);
  window.addEventListener("hashchange", () => openFromHash(rows, showAll));
}

// ---- Dataset page -----------------------------------------------------------
// The stories that used government records, in story number order: the
// headline linked to the story, the outlet, each award, whether the story is
// about San Francisco or partly about it, how many sources it used
// and its one-sentence summary. The search covers the headline, the outlet
// and the summary.

const ABOUT_LABELS = { yes: "Yes", partly: "Partly" };

// One award as its name and year, its category (with the division when there
// is one) and its placing.
function awardLine(award) {
  const category = [str(award.category), award.division ? `(${str(award.division)})` : ""].filter(Boolean).join(" ");
  return [[str(award.program), str(award.year)].filter(Boolean).join(" "), category, capitalize(str(award.placement))]
    .filter(Boolean).join(", ");
}

function renderStories(data) {
  const body = document.getElementById("story-rows");
  const search = document.getElementById("story-search");
  const count = document.getElementById("story-count");
  const stories = objects(data.stories).slice().sort((a, b) => Number(a.id) - Number(b.id));
  const rows = stories.map((story) => {
    const headline = str(story.headline) || str(story.title);
    const awards = objects(story.awards).map(awardLine);
    const node = el("tr", { class: "story-row", id: `story-${str(story.id)}` },
      el("th", { scope: "row" }, story.url ? safeLink(story.url, headline) : headline),
      cell("Outlet", null, str(story.outlet)),
      cell("Awards", null, awards.length ? el("ul", { class: "awards" }, awards.map((line) => el("li", null, line))) : null),
      cell("About San Francisco", null, lookup(ABOUT_LABELS, story.about_city) || str(story.about_city)),
      cell("Sources used", { class: "num" }, String(objects(story.uses).length)),
      cell("Summary", null, str(story.note)));
    return { node, text: searchable([headline, story.outlet, story.note].map(str).join(" ")) };
  });
  const apply = () => {
    const q = searchable(search.value.trim());
    let shown = 0;
    body.replaceChildren();
    for (const row of rows) {
      if (!q || row.text.includes(q)) {
        body.append(row.node);
        shown += 1;
      }
    }
    count.textContent = `Showing ${shown} of ${rows.length} stories`;
  };
  search.addEventListener("input", apply);
  apply();
}

// ---- Method page ------------------------------------------------------------
// A figure with choices (by sources or by uses, with or without
// OpenCivicQuery) holds one version for each pair of choices, made by the
// server. The radio groups pick which version shows. Without this script the
// first version shows, and the table under the figure holds every version.

function setupFigures() {
  for (const controls of document.querySelectorAll(".fig-controls")) {
    const figure = controls.closest("figure");
    const groups = [...controls.querySelectorAll("fieldset")];
    const variants = [...figure.querySelectorAll("[data-variant]")];
    const show = () => {
      const key = groups.map((group) => {
        const picked = group.querySelector("input:checked");
        return picked ? picked.value : "";
      }).join("-");
      for (const variant of variants) variant.hidden = variant.dataset.variant !== key;
    };
    controls.addEventListener("change", show);
    controls.hidden = false;
    show();
  }
}

// ---- Start ------------------------------------------------------------------

const FAILED = "The table could not be loaded. Please reload the page.";

// The parsed data file. The result card waits on it too.
let dataReady = null;

// Each page's table renders on its own, so a problem in one leaves the rest.
async function loadData(renders) {
  dataReady = fetch("/static/data/guide-data.json", { cache: "no-cache" }).then((response) => {
    if (!response.ok) throw new Error(String(response.status));
    return response.json();
  });
  try {
    const data = await dataReady;
    guide.data = indexData(data);
    for (const [render, id] of renders) {
      try {
        render(data);
      } catch (_) {
        document.getElementById(id).textContent = FAILED;
      }
    }
  } catch (_) {
    for (const [, id] of renders) document.getElementById(id).textContent = FAILED;
  }
}

// The home page's old Stories and Tools tabs are pages of their own now, so
// links made before the move go to the new pages: when the home page loads
// with one of the old addresses, and when a link within the open home page
// changes the address to one. Returns whether the page is leaving.
const MOVED = { "#stories": "/sources", "#tools": "/tools" };

function leaveIfMoved() {
  const moved = lookup(MOVED, location.hash);
  if (moved) location.replace(moved);
  return Boolean(moved);
}

function init() {
  const renders = [];
  if (document.getElementById("ask-form")) {
    if (leaveIfMoved()) return Promise.resolve();
    window.addEventListener("hashchange", leaveIfMoved);
    setupAsk();
    updateCounter();
  }
  setupFigures();
  if (document.getElementById("source-rows")) renders.push([renderSources, "source-count"]);
  if (document.getElementById("tool-rows")) renders.push([renderTools, "tool-count"]);
  if (document.getElementById("story-rows")) renders.push([renderStories, "story-count"]);
  // The Method page has its figures from the server and needs no data file.
  if (!renders.length && !document.getElementById("ask-form")) return Promise.resolve();
  return loadData(renders);
}

document.addEventListener("DOMContentLoaded", init);
