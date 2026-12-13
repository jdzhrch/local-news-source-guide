// The Sources and Tools pages, run in jsdom under Node against the real data
// file. Prints what each page shows as JSON for tests/test_list_pages.py.
const fs = require("fs");
const { JSDOM } = require(process.env.JSDOM_REQUIRE);
const R = process.env.ROOT;
const data = JSON.parse(fs.readFileSync(R + "/static/data/guide-data.json", "utf8"));
const script = fs.readFileSync(R + "/static/app.js", "utf8") +
  "\nwindow.__x = { init, renderMatch, rowIds };";

// One page as the server makes it, with a stand-in masthead. The script goes
// in after the page has loaded, so only the call below starts it.
async function open(page, hash = "") {
  const html = fs.readFileSync(`${R}/templates/${page}.html`, "utf8")
    .replace("{{MASTHEAD}}", '<header><p><a href="/" class="home">Guide</a></p></header>')
    .replace(/\{\{[A-Z_]+\}\}/g, "1").replace(/<script[^>]*><\/script>/, "");
  const dom = new JSDOM(html, { runScripts: "dangerously", url: `http://localhost/${page}${hash}` });
  const w = dom.window;
  if (w.document.readyState !== "complete") await new Promise((done) => w.addEventListener("load", done));
  w.fetch = () => Promise.resolve({ ok: true, json: () => Promise.resolve(JSON.parse(JSON.stringify(data))) });
  const sc = w.document.createElement("script");
  sc.textContent = script;
  w.document.head.append(sc);
  await w.__x.init();
  return w;
}

const text = (node) => (node ? node.textContent : null);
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
    type: text(tr.querySelector('td[data-label="Type"]')),
    where: text(tr.querySelector('td[data-label="Where to get it"]')),
    stories: text(tr.querySelector('td[data-label="Stories that used it"]')),
    tools: text(tr.querySelector('td[data-label="Tools that say they cover it"]')),
  });
  const sources = { count: text(sd.querySelector("#source-count")), rows: sourceRows().map(sourceCells) };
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
      sameKind: group("Tools that say they cover this kind of source"),
      none: text(detail.querySelector(".none")),
    };
  });
  // With every row open, no id on the page is used twice.
  const sourcePageIds = [...sd.querySelectorAll("[id]")].map((node) => node.id);
  sources.duplicateIds = sourcePageIds.filter((id, i) => sourcePageIds.indexOf(id) !== i);
  out.sources = sources;
  const hashed = await open("sources", "#source-congress-gov");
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
      type: text(tr.querySelector('td[data-label="Type"]')),
    })),
  };
  const buttons = [...td.querySelectorAll("button.type-button")];
  const pressed = () => buttons.map((b) => b.getAttribute("aria-pressed"));
  tools.pressedAtStart = pressed();
  tools.byType = buttons.map((button) => {
    button.click();
    return { kind: button.dataset.kind, label: text(button), count: text(td.querySelector("#tool-count")),
      types: [...new Set(toolRows().map((tr) => text(tr.querySelector('td[data-label="Type"]'))))], pressed: pressed() };
  });
  // A type and a price together.
  buttons.find((b) => b.dataset.kind === "service").click();
  set(t, td.querySelector("#tool-price"), "free");
  tools.serviceFree = toolRows().map((tr) => [text(tr.querySelector('td[data-label="Type"]')),
    tr.querySelector('td[data-label="Price"]').firstChild.textContent]);
  set(t, td.querySelector("#tool-price"), "");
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
      sameKind: group("Sources in this guide of a kind it says it covers"),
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
    return { kind: k, card: text(art.querySelector(".tool-head .meta")).split(", ")[0], table: text(row.querySelector('td[data-label="Type"]')) };
  });
  out.tools = tools;
  const toolHash = await open("tools", "#tool-opencivicquery");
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
  await new Promise((done) => setTimeout(done, 20));
  out.toolHidden = {
    shown: ocq.isConnected,
    expanded: ocq.querySelector("button.toggle").getAttribute("aria-expanded"),
    count: text(td.querySelector("#tool-count")),
    search: td.querySelector("#tool-search").value,
    pressed: pressed(),
  };
  set(s, sd.querySelector("#source-kind"), "court");
  s.location.hash = "#source-congress-gov";
  await new Promise((done) => setTimeout(done, 20));
  const congress = sd.getElementById("source-congress-gov");
  out.sourceHidden = {
    shown: congress.isConnected,
    expanded: congress.querySelector("button.toggle").getAttribute("aria-expanded"),
    kind: sd.querySelector("#source-kind").value,
  };
  // Names that make the same id get the first free number.
  out.ids = t.__x.rowIds("tool", ["X", "X", "X 2", "!!"]);
  out.ids = { list: out.ids.list, byName: [...out.ids.byName] };
  // Every link from one page to a row of the other finds that row.
  const sourceIds = new Set(sources.rows.map((r) => r.id));
  const toolIds = new Set(tools.rows.map((r) => r.id));
  const toTools = sources.details.flatMap((d) => [...(d.named || []), ...(d.sameKind || [])].map(([, href]) => href));
  const toSources = tools.details.flatMap((d) => [...(d.named || []), ...(d.sameKind || [])].map(([, href]) => href));
  out.crossLinks = {
    toTools: toTools.length,
    toSources: toSources.length,
    broken: [...toTools.filter((h) => !h.startsWith("/tools#") || !toolIds.has(h.slice(7))),
      ...toSources.filter((h) => !h.startsWith("/sources#") || !sourceIds.has(h.slice(9)))],
  };
  process.stdout.write(JSON.stringify(out));
})().catch((err) => {
  process.stderr.write(String(err && err.stack ? err.stack : err));
  process.exit(1);
});
