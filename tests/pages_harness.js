// The Sources and Tools pages, and the home page's section addresses, run in
// jsdom under Node against the real data file. Prints what each page shows
// as JSON for tests/test_list_pages.py.
const fs = require("fs");
const { JSDOM } = require(process.env.JSDOM_REQUIRE);
const idl = require(`${process.env.JSDOM_REQUIRE}/lib/jsdom/living/generated/utils.js`);
const R = process.env.ROOT;
const data = JSON.parse(fs.readFileSync(R + "/static/data/guide-data.json", "utf8"));
const script = fs.readFileSync(R + "/static/app.js", "utf8") +
  "\nwindow.__x = { init, renderMatch, rowIds, OBTAINED_LABELS };";

// jsdom loads no other page, and a script cannot replace its location
// object, so the harness reaches the object's implementation and notes each
// address a page tries to leave for, with whether it replaces the current
// one. A change of the part after "#" goes ahead as before. A newer jsdom
// that renames this stops the harness instead of letting a test pass.
function watchLeaving(w) {
  const impl = idl.implForWrapper(w.location);
  if (!impl || typeof impl._locationObjectNavigate !== "function") {
    throw new Error("jsdom changed: the harness cannot see where a page goes");
  }
  const original = impl._locationObjectNavigate;
  const left = [];
  impl._locationObjectNavigate = function (url, flags = {}) {
    const path = `/${url.path.join("/")}`;
    if (path === w.location.pathname && `?${url.query || ""}` === (w.location.search || "?")) {
      return original.call(this, url, flags);
    }
    left.push([path, flags.replacement === true]);
    return undefined;
  };
  return left;
}

// One page as the server makes it, with a stand-in masthead. The script goes
// in after the page has loaded, so only the call below starts it. The home
// page is "index", at "/".
async function open(page, { hash = "", pageData = data } = {}) {
  const html = fs.readFileSync(`${R}/templates/${page}.html`, "utf8")
    .replace("{{MASTHEAD}}", '<header><p><a href="/" class="home">Guide</a></p></header>')
    .replace(/\{\{[A-Z_]+\}\}/g, "1").replace(/<script[^>]*><\/script>/, "");
  const path = page === "index" ? "" : page;
  const dom = new JSDOM(html, { runScripts: "dangerously", url: `http://localhost/${path}${hash}` });
  const w = dom.window;
  if (w.document.readyState !== "complete") await new Promise((done) => w.addEventListener("load", done));
  w.__left = watchLeaving(w);
  w.fetch = () => Promise.resolve({ ok: true, json: () => Promise.resolve(JSON.parse(JSON.stringify(pageData))) });
  const sc = w.document.createElement("script");
  sc.textContent = script;
  w.document.head.append(sc);
  await w.__x.init();
  return w;
}

const text = (node) => (node ? node.textContent : null);
// What a table cell shows beside its column's name, which the cell also holds
// for a narrow screen.
const value = (td) => (td ? [...td.childNodes]
  .filter((n) => !(n.nodeType === 1 && n.classList.contains("cell-label"))).map((n) => n.textContent).join("") : null);
// Each cell's own column name against the table's head, for every row: the
// row's name cell has none, every other cell starts with its column's name.
function labelErrors(doc, rowSelector) {
  const head = [...doc.querySelectorAll("table.list thead th")].map(text);
  return [...doc.querySelectorAll(rowSelector)].flatMap((tr) => [...tr.cells].flatMap((c, i) => {
    const first = c.firstElementChild;
    const own = first && first.classList.contains("cell-label") ? first.textContent : null;
    const wanted = c.tagName === "TH" ? null : head[i];
    return own === wanted && c.querySelectorAll(".cell-label").length === (wanted ? 1 : 0) ? [] : [[tr.id, i, own, wanted]];
  }));
}
const wait = () => new Promise((done) => setTimeout(done, 20));
const links = (root, sel) => [...root.querySelectorAll(sel)].map((a) => [a.textContent, a.getAttribute("href")]);
const set = (w, node, value) => {
  node.value = value;
  node.dispatchEvent(new w.Event("input"));
};
// Opens every "Show all" list inside a node.
function openAll(node) {
  for (let i = 0; i < 50; i++) {
    const more = node.querySelector("button.more");
    if (!more) break;
    more.click();
  }
}

(async () => {
  const out = {};

  // ---- Sources ----
  const s = await open("sources");
  const sd = s.document;
  const sourceRows = () => [...sd.querySelectorAll("#source-rows > tr.source-row")];
  const sourceCells = (tr) => ({
    id: tr.id,
    name: text(tr.querySelector("th button.toggle")),
    type: value(tr.querySelector('td[data-label="Type"]')),
    where: value(tr.querySelector('td[data-label="Where to get it"]')),
    stories: value(tr.querySelector('td[data-label="Stories that used it"]')),
    tools: value(tr.querySelector('td[data-label="Tools that say they cover it"]')),
  });
  const sources = { count: text(sd.querySelector("#source-count")), rows: sourceRows().map(sourceCells) };
  sources.labelErrors = labelErrors(sd, "#source-rows > tr.source-row");
  // Within the same count, names follow the page's own comparison.
  const names = sources.rows.map((r) => r.name);
  sources.tiesInOrder = sources.rows.every((r, i) => i === 0 || sources.rows[i - 1].stories !== r.stories ||
    names[i - 1].localeCompare(r.name) <= 0 || /Not identified/.test(r.type) !== /Not identified/.test(sources.rows[i - 1].type));
  sources.toggles = sourceRows().map((tr) => {
    const button = tr.querySelector("button.toggle");
    const next = tr.nextElementSibling;
    return { tag: button.tagName, type: button.getAttribute("type"), expanded: button.getAttribute("aria-expanded"),
      controls: button.getAttribute("aria-controls") === (next && next.id), hidden: next.hidden };
  });
  const kind = sd.querySelector("#source-kind");
  sources.kindOptions = [...kind.options].map((o) => [o.value, o.textContent]);
  sources.byKind = {};
  for (const [value] of sources.kindOptions.slice(1)) {
    set(s, kind, value);
    sources.byKind[value] = { count: text(sd.querySelector("#source-count")), types: sourceRows().map((tr) => sourceCells(tr).type) };
  }
  set(s, kind, "");
  const search = sd.querySelector("#source-search");
  set(s, search, "hot dog");
  sources.search = { count: text(sd.querySelector("#source-count")), names: sourceRows().map((tr) => sourceCells(tr).name) };
  set(s, kind, "press office");
  sources.searchAndKind = sourceRows().map((tr) => sourceCells(tr).name);
  set(s, kind, "");
  // A search for what a tool's own pages say it leaves out, in the data's
  // own words, finds the source it is about.
  sources.limitSearch = data.entry_points.flatMap((point) => (point.tool_limits || []).map((limit) => {
    set(s, search, limit.excludes);
    return { source: point.name, tool: limit.tool, excludes: limit.excludes, found: sourceRows().map((tr) => sourceCells(tr).name) };
  }));
  // A search for the words an opened row shows for how a story got a record
  // finds every source with such a record.
  sources.obtainedSearch = Object.entries(s.__x.OBTAINED_LABELS).map(([raw, words]) => {
    set(s, search, words);
    return { raw, words, found: sourceRows().map((tr) => sourceCells(tr).name) };
  });
  // The count says how many rows a search leaves, and focus stays in the box.
  search.focus();
  set(s, search, "court");
  sources.afterTyping = { focused: sd.activeElement === search, role: sd.querySelector("#source-count").getAttribute("role") };
  set(s, search, "");
  // Open and close the first row, then open every row.
  const first = sourceRows()[0];
  const firstButton = first.querySelector("button.toggle");
  firstButton.click();
  sources.firstOpen = [firstButton.getAttribute("aria-expanded"), first.nextElementSibling.hidden];
  firstButton.click();
  sources.firstClosed = [firstButton.getAttribute("aria-expanded"), first.nextElementSibling.hidden];
  sources.details = sourceRows().map((tr) => {
    tr.querySelector("button.toggle").click();
    const detail = tr.nextElementSibling;
    const group = (title) => {
      const part = [...detail.querySelectorAll("section.detail-part")].find((p) => text(p.querySelector("h2")) === title);
      return part ? links(part, "ul.tool-list > li > a") : null;
    };
    return {
      id: tr.id,
      headings: [...detail.querySelectorAll("h2")].map(text),
      stories: [...detail.querySelectorAll("ul.used > li")].map((li) => ({
        headline: text(li.querySelector("a")) || li.firstChild.textContent,
        needs: [...li.querySelectorAll("ul.needs .need")].map(text),
        records: [...li.querySelectorAll("ul.needs .answer")].map(text),
      })),
      named: group("Tools that say they cover this source"),
      sameKind: group("Tools that say they cover a whole group this source belongs to"),
      none: text(detail.querySelector(".none")),
    };
  });
  // With every row open, no id on the page is used twice.
  const sourcePageIds = [...sd.querySelectorAll("[id]")].map((node) => node.id);
  sources.duplicateIds = sourcePageIds.filter((id, i) => sourcePageIds.indexOf(id) !== i);
  out.sources = sources;
  const hashed = await open("sources", { hash: "#source-congress-gov" });
  const target = hashed.document.getElementById("source-congress-gov");
  out.sourceHash = {
    expanded: target.querySelector("button.toggle").getAttribute("aria-expanded"),
    focused: hashed.document.activeElement === target.querySelector("button.toggle"),
    open: !target.nextElementSibling.hidden,
  };

  // ---- Tools ----
  const t = await open("tools");
  const td = t.document;
  const toolRows = () => [...td.querySelectorAll("#tool-rows > tr.tool-row")];
  const tools = {
    count: text(td.querySelector("#tool-count")),
    rows: toolRows().map((tr) => ({
      id: tr.id,
      name: text(tr.querySelector("th button.toggle")),
      linksInName: tr.querySelectorAll("th a").length,
      type: value(tr.querySelector('td[data-label="Type"]')),
    })),
  };
  tools.labelErrors = labelErrors(td, "#tool-rows > tr.tool-row");
  const buttons = [...td.querySelectorAll("button.type-button")];
  const pressed = () => buttons.map((b) => b.getAttribute("aria-pressed"));
  tools.pressedAtStart = pressed();
  tools.byType = buttons.map((button) => {
    button.focus();
    button.click();
    return { kind: button.dataset.kind, label: text(button), count: text(td.querySelector("#tool-count")),
      types: [...new Set(toolRows().map((tr) => value(tr.querySelector('td[data-label="Type"]'))))], pressed: pressed(),
      focused: td.activeElement === button };
  });
  // A type and a price together.
  buttons.find((b) => b.dataset.kind === "service").click();
  const priceBox = td.querySelector("#tool-price");
  priceBox.focus();
  set(t, priceBox, "free");
  tools.priceFocused = td.activeElement === priceBox;
  tools.countRole = td.querySelector("#tool-count").getAttribute("role");
  // The price's own words come first in its cell, before any detail.
  tools.serviceFree = toolRows().map((tr) => [value(tr.querySelector('td[data-label="Type"]')),
    text([...tr.querySelector('td[data-label="Price"]').childNodes].find((n) => n.nodeType === 3))]);
  set(t, priceBox, "");
  buttons.find((b) => !b.dataset.kind).click();
  tools.afterAll = text(td.querySelector("#tool-count"));
  tools.types = [...td.querySelectorAll("li.type")].map((li) => ({
    kind: li.dataset.kind,
    button: li.querySelector("button.type-button").dataset.kind,
    links: links(li, ".first-step a"),
  }));
  tools.details = toolRows().map((tr) => {
    tr.querySelector("button.toggle").click();
    const detail = tr.nextElementSibling;
    openAll(detail);
    const group = (title) => {
      const part = [...detail.querySelectorAll("section.detail-part")].find((p) => text(p.querySelector("h2")) === title);
      return part ? links(part, "li.place .place-name > a") : null;
    };
    const official = detail.querySelector(".official a");
    return {
      id: tr.id,
      named: group("Sources in this guide it names"),
      sameKind: group("Sources in this guide that belong to a group it says it covers"),
      none: text(detail.querySelector(".none")),
      start: links(detail, "section.detail-part a[href^='/start']"),
      official: official ? [official.getAttribute("href"), official.getAttribute("target"), official.getAttribute("rel")] : null,
    };
  });
  const toolPageIds = [...td.querySelectorAll("[id]")].map((node) => node.id);
  tools.duplicateIds = toolPageIds.filter((id, i) => toolPageIds.indexOf(id) !== i);
  // Each type's short label on a tool's result card, beside the table's Type
  // cell for the same tool.
  tools.kindLabels = [...new Set(data.tools.map((x) => x.kind))].sort().map((k) => {
    const tool = data.tools.find((x) => x.kind === k);
    const art = td.createElement("article");
    for (const part of t.__x.renderMatch({ kind: "tool", reading: "", stories: [], entry_points: [], tool: tool.name, downgraded: false })) {
      if (part) art.append(part);
    }
    const row = toolRows().find((tr) => text(tr.querySelector("th button.toggle")) === tool.name);
    return { kind: k, card: text(art.querySelector(".tool-head .meta")).split(", ")[0], table: value(row.querySelector('td[data-label="Type"]')) };
  });
  out.tools = tools;
  const toolHash = await open("tools", { hash: "#tool-opencivicquery" });
  const toolTarget = toolHash.document.getElementById("tool-opencivicquery");
  out.toolHash = {
    expanded: toolTarget.querySelector("button.toggle").getAttribute("aria-expanded"),
    focused: toolHash.document.activeElement === toolTarget.querySelector("button.toggle"),
  };
  // A link to a row the filters hide clears the filters and opens it.
  const ocq = td.getElementById("tool-opencivicquery");
  ocq.querySelector("button.toggle").click();
  buttons.find((b) => b.dataset.kind === "service").click();
  set(t, td.querySelector("#tool-search"), "court");
  t.location.hash = "#tool-opencivicquery";
  await wait();
  out.toolHidden = {
    shown: ocq.isConnected,
    expanded: ocq.querySelector("button.toggle").getAttribute("aria-expanded"),
    count: text(td.querySelector("#tool-count")),
    search: td.querySelector("#tool-search").value,
    pressed: pressed(),
  };
  set(s, sd.querySelector("#source-kind"), "court");
  s.location.hash = "#source-congress-gov";
  await wait();
  const congress = sd.getElementById("source-congress-gov");
  out.sourceHidden = {
    shown: congress.isConnected,
    expanded: congress.querySelector("button.toggle").getAttribute("aria-expanded"),
    kind: sd.querySelector("#source-kind").value,
  };
  // Names that make the same id get the first free number.
  out.ids = t.__x.rowIds("tool", ["X", "X", "X 2", "!!"]);
  out.ids = { list: out.ids.list, byName: [...out.ids.byName] };
  // A source or tool named like another's opened row, "X detail", still
  // leaves every id on the page used once, with every row open.
  out.detailNames = {};
  for (const [page, key, rowSel] of [["sources", "entry_points", "#source-rows"], ["tools", "tools", "#tool-rows"]]) {
    const extra = JSON.parse(JSON.stringify(data));
    const first = extra[key].find((item) => item.kind !== "unidentifiable");
    extra[key].push({ ...first, name: `${first.name} detail` });
    const w = await open(page, { pageData: extra });
    for (const button of w.document.querySelectorAll(`${rowSel} button.toggle`)) button.click();
    const ids = [...w.document.querySelectorAll("[id]")].map((node) => node.id);
    out.detailNames[page] = {
      rows: w.document.querySelectorAll(`${rowSel} > tr:not(.detail-row)`).length,
      duplicates: ids.filter((id, i) => ids.indexOf(id) !== i),
    };
  }
  // A search with each of the three single quotes a reporter may type: the
  // straight apostrophe, the left quote and the right quote, which the data
  // mostly uses. Two rows are added to the data, one that writes a word with
  // a straight apostrophe and one with a right quote; and one word as the
  // real data writes it, with a right quote.
  const QUOTES = ["'", "\u2018", "\u2019"];
  out.apostrophes = {};
  for (const [page, key, rowSel, box, field, real] of [
    ["sources", "entry_points", "#source-rows", "#source-search", "how_to_get", "California\u2019s"],
    ["tools", "tools", "#tool-rows", "#tool-search", "record_types", "State\u2019s"],
  ]) {
    const extra = JSON.parse(JSON.stringify(data));
    const first = extra[key].find((item) => item.kind !== "unidentifiable");
    extra[key].push({ ...first, name: "Added straight", [field]: "Quinn's records" },
      { ...first, name: "Added curly", [field]: "Quinn\u2019s records" });
    const w = await open(page, { pageData: extra });
    const input = w.document.querySelector(box);
    const found = (word) => Object.fromEntries(QUOTES.map((quote) => {
      set(w, input, word.split("\u2019").join(quote));
      return [quote, [...w.document.querySelectorAll(`${rowSel} > tr:not(.detail-row) button.toggle`)].map(text)];
    }));
    out.apostrophes[page] = { added: found("quinn\u2019s"), real: found(real) };
  }
  // Every link from one page to a row of the other: the row its address
  // names on the other page is the row of the source or tool the link's words
  // name.
  const sourceNames = new Map(sources.rows.map((r) => [r.id, r.name]));
  const toolNames = new Map(tools.rows.map((r) => [r.id, r.name]));
  const toTools = sources.details.flatMap((d) => [...(d.named || []), ...(d.sameKind || [])]);
  const toSources = tools.details.flatMap((d) => [...(d.named || []), ...(d.sameKind || [])]);
  const rowAt = (names, start, href) => (href.startsWith(start) ? names.get(href.slice(start.length)) : undefined);
  out.crossLinks = {
    toTools: toTools.length,
    toSources: toSources.length,
    wrong: [...toTools.filter(([words, href]) => rowAt(toolNames, "/tools#", href) !== words),
      ...toSources.filter(([words, href]) => rowAt(sourceNames, "/sources#", href) !== words)],
  };
  // One link each way, on the other page: it opens one row, the row the link
  // names.
  const follow = async (page, [words, href]) => {
    const w = await open(page, { hash: href.slice(href.indexOf("#")) });
    return { words, opened: [...w.document.querySelectorAll("tr > th > button.toggle[aria-expanded='true']")].map(text) };
  };
  out.crossLinks.followed = [await follow("tools", toTools[toTools.length - 1]),
    await follow("sources", toSources[toSources.length - 1])];

  // ---- The home page's section addresses ----
  // On load, and when a link within the open page changes the address.
  out.moved = { load: {}, inPage: {} };
  for (const hash of ["#stories", "#tools", "#ask", ""]) {
    const w = await open("index", { hash });
    out.moved.load[hash] = w.__left;
  }
  const home = await open("index");
  for (const hash of ["#ask", "#tools", "#stories"]) {
    const before = home.__left.length;
    home.location.hash = hash;
    await wait();
    out.moved.inPage[hash] = home.__left.slice(before);
  }
  process.stdout.write(JSON.stringify(out));
})().catch((err) => {
  process.stderr.write(String(err && err.stack ? err.stack : err));
  process.exit(1);
});
