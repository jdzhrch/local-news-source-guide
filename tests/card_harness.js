const fs = require("fs");
const { JSDOM } = require(process.env.JSDOM_REQUIRE);
const R = process.env.ROOT;
let html = fs.readFileSync(R + "/templates/index.html", "utf8")
  .replace(/\{\{[A-Z_]+\}\}/g, "1").replace(/<script[^>]*><\/script>/, "");
const dom = new JSDOM(html, { runScripts: "dangerously", url: "http://localhost/" });
const w = dom.window;
w.fetch = () => Promise.reject(new Error("no fetch"));
const src = fs.readFileSync(R + "/static/app.js", "utf8") +
  "\nwindow.__x = { renderMatch, indexData, guide, setupAsk, renderStories, renderTools, lookup };";
const sc = w.document.createElement("script"); sc.textContent = src; w.document.head.append(sc);
const data = JSON.parse(fs.readFileSync(R + "/static/data/guide-data.json", "utf8"));
w.__x.setupAsk();
w.__x.guide.data = w.__x.indexData(data);
function card(match) {
  const m = Object.assign({ kind: "nothing", reading: "", stories: [], entry_points: [], tool: "", downgraded: false }, match);
  const art = w.document.createElement("article");
  for (const k of w.__x.renderMatch(m)) if (k) art.append(k);
  w.document.body.append(art);
  return art;
}
function openAll(art) {
  for (let i = 0; i < 100; i++) {
    const b = [...art.querySelectorAll("button.more")].find((x) => !x.hasAttribute("aria-expanded"));
    if (!b) break;
    b.click();
  }
  return art;
}
const out = {};
const rows = (art) => [...art.querySelectorAll("li.source")];
const names = (art) => rows(art).map((li) => li.querySelector(".source-name strong").textContent);
// 1. a downgraded match says plainly that nothing matched
const down = card({ reading: "I read this as a question about CivicBand.", downgraded: true });
out.downgraded = {
  text: down.textContent,
  examples: down.querySelectorAll("button.example").length,
  questions: [...down.querySelectorAll("button.example")].map((b) => b.dataset.question),
};
// 2. tools for a kind of record
const courts = data.entry_points.filter((p) => p.kind === "court").map((p) => p.name);
const kt = openAll(card({ kind: "tools_for_kind", entry_points: courts }));
out.kindSummary = kt.querySelector(".summary").textContent;
out.kindRows = rows(kt).map((li) => li.textContent);
// 2b. tools for a kind of record with zero, one and two places
const toolCount = (p) => new Set([...(p.tools_named || []), ...(p.tools_class || [])]).size;
const kindSummary = (names) => card({ kind: "tools_for_kind", entry_points: names }).querySelector(".summary").textContent;
const withTools = data.entry_points.filter((p) => toolCount(p) > 1);
const single = data.entry_points.find((p) => toolCount(p) === 1);
const bare = data.entry_points.find((p) => toolCount(p) === 0);
const pair = withTools.slice(0, 2).map((p) => p.name);
out.kindCases = {
  zero: kindSummary([]),
  oneMany: [kindSummary([withTools[0].name]), toolCount(withTools[0])],
  oneSingle: kindSummary([single.name]),
  oneBare: kindSummary([bare.name]),
  two: [kindSummary(pair), new Set(withTools.slice(0, 2).flatMap((p) => [...(p.tools_named || []), ...(p.tools_class || [])])).size],
};
// 3 and 6. subject order
for (const [key, ids] of [["two", [105, 134]], ["transport", [1, 42, 77, 109, 221]]]) {
  const art = openAll(card({ kind: "subject", stories: ids }));
  out[key] = rows(art).map((li) => ({
    name: li.querySelector(".source-name strong").textContent,
    kind: li.querySelector(".source-name .kind").textContent,
    uses: (li.querySelector(".uses") || {}).textContent || "",
    tools: !!li.querySelector(".tools-line .tool"),
    dots: [...li.querySelectorAll(".dot")].map((d) => (d.classList.contains("on") ? 1 : 0)),
  }));
}
// 11. the matrix: lettered columns, a key, and a story named on focus
const tm = card({ kind: "subject", stories: [1, 42, 77, 109, 221] });
out.matrix = {
  letters: [...tm.querySelectorAll("button.letter")].map((b) => b.textContent),
  letterLabel: tm.querySelector("button.letter").getAttribute("aria-label"),
  key: [...tm.querySelectorAll("ol.key li")].map((li) => li.textContent),
  rowsShown: tm.querySelectorAll("li.source").length,
};
tm.querySelectorAll("button.letter")[2].dispatchEvent(new w.FocusEvent("focusin", { bubbles: true }));
out.matrix.readout = [...tm.querySelectorAll(".readout.lit")].map((r) => r.textContent);
out.matrix.lit = tm.querySelectorAll(".dot.lit").length;
out.matrix.keyLit = [...tm.querySelectorAll("ol.key li.lit")].map((li) => li.textContent);
tm.querySelector(".matrix").dispatchEvent(new w.FocusEvent("focusout", { bubbles: true }));
out.matrix.cleared = tm.querySelectorAll(".lit").length;
// a tap on a letter pins its column, also on rows that "Show all" adds
const letterC = tm.querySelectorAll("button.letter")[2];
letterC.click();
out.matrix.pressed = letterC.getAttribute("aria-pressed");
tm.querySelector(".matrix button.more:not(.plus)").click();
out.matrix.pinnedLit = tm.querySelectorAll(".dot.lit").length;
out.matrix.rowsAll = tm.querySelectorAll("li.source").length;
letterC.click();
out.matrix.unpinned = [letterC.getAttribute("aria-pressed"), tm.querySelectorAll(".lit").length];
const eight = card({ kind: "subject", stories: data.stories.slice(0, 8).map((s) => s.id) });
out.eightLetters = eight.querySelectorAll("button.letter").length;
// 13. every dot, letter and key line of two matrices, for the test to check
// against the data file
out.grids = {};
for (const ids of [[1, 42, 77, 109, 221], [78, 407, 1, 72, 88, 112, 219, 340]]) {
  const art = openAll(card({ kind: "subject", stories: ids }));
  out.grids[ids.join(",")] = {
    letters: [...art.querySelectorAll("button.letter")].map((b) => [b.textContent, b.getAttribute("aria-label")]),
    readouts: [...art.querySelectorAll(".readout")].map((r) => r.textContent),
    key: [...art.querySelectorAll("ol.key li")].map((li) => li.textContent),
    rows: rows(art).map((li) => ({
      name: li.querySelector(".source-name strong").textContent,
      dots: [...li.querySelectorAll(".dot")].map((d) => (d.classList.contains("on") ? 1 : 0)),
    })),
  };
}
// 14. "where to get it" with several ways shows one line per way
const leg = card({ kind: "record", entry_points: ["California Legislative Information"] });
out.ways = [...leg.querySelectorAll("ul.ways li")].map((li) => li.textContent);
out.oneStory = (() => {
  const c = card({ kind: "subject", stories: [1] });
  return { buttons: [...c.querySelectorAll("button.more")].filter((b) => b.hasAttribute("aria-expanded")).length,
    shown: [...c.querySelectorAll("ul.stories li")].filter((li) => !li.closest("[hidden]")).map((li) => li.textContent) };
})();
// 12. one story and many stories draw no matrix
const one = card({ kind: "subject", stories: [1] });
out.one = { letters: one.querySelectorAll("button.letter").length, uses: one.querySelectorAll("li.source .uses").length };
const many = openAll(card({ kind: "subject", stories: data.stories.slice(0, 12).map((s) => s.id) }));
out.many = {
  letters: many.querySelectorAll("button.letter").length,
  uses: [...many.querySelectorAll("li.source .uses")].map((u) => u.textContent).slice(0, 2),
};
// 5. no space before the semicolon after opening a source's tools
const rec = card({ kind: "record", entry_points: ["San Francisco Board of Supervisors legislation (Legistar)"] });
const recPoint = data.entry_points.find((p) => p.name === "San Francisco Board of Supervisors legislation (Legistar)");
out.recPlus = rec.querySelector(".tools-line button.plus").textContent;
rec.querySelector(".tools-line button.plus").click();
out.toolsLine = [...rec.querySelectorAll(".tools-line li.tool")].map((li) => li.textContent);
out.recToolCount = new Set([...(recPoint.tools_named || []), ...(recPoint.tools_class || [])]).size;
// 7. tool card wording
const tc = card({ kind: "tool", tool: "CivicBand (civic.band) and clerk-fetchers" });
out.toolRows = [...tc.querySelectorAll("ul.rows li")].map((li) => li.textContent);
// 8. a kind named like a built-in property
out.lookup = [w.__x.lookup({ a: 1 }, "constructor"), w.__x.lookup({ a: 1 }, "a")];
const odd = card({ kind: "constructor", reading: "" });
out.oddKind = odd.textContent;
const weird = { ...data.entry_points[1], name: "Weird", kind: "constructor", level: "toString" };
w.__x.guide.data.points.set("Weird", weird);
out.weirdRow = card({ kind: "record", entry_points: ["Weird"] }).querySelector("li.source").textContent;
// 9. card headings and the off-task message carry no explanations
out.headings = [...w.document.querySelectorAll("article h3")].map((h) => h.textContent);
out.offTask = card({ kind: "off_task", reading: "" }).querySelector(".reading").textContent;
// 10. the Tools tab renders, with each tool's type
w.__x.renderTools(data);
out.toolCount = w.document.querySelector("#tool-count").textContent;
out.toolTypes = [...new Set([...w.document.querySelectorAll('#tool-rows td[data-label="Type"]')].map((td) => td.textContent))].sort();
// 4. the Stories tab counts questions answered
w.__x.renderStories(data);
out.storyCount = w.document.querySelector("#story-list .story .story-n").textContent;
// 15. one link to the How to start page wherever a result lists tools
const startLinks = (art) => [...art.querySelectorAll("a")].filter((a) => a.textContent === "How to start using a tool").map((a) => a.getAttribute("href"));
const kindOf = (kind) => data.tools.find((t) => t.kind === kind).name;
out.startLinks = {
  subject: startLinks(card({ kind: "subject", stories: [1, 42, 77, 109, 221] })),
  oneStory: startLinks(card({ kind: "subject", stories: [1] })),
  many: startLinks(card({ kind: "subject", stories: data.stories.slice(0, 12).map((s) => s.id) })),
  record: startLinks(card({ kind: "record", entry_points: ["San Francisco Board of Supervisors legislation (Legistar)"] })),
  kind: startLinks(card({ kind: "tools_for_kind", entry_points: courts })),
  kindNone: startLinks(card({ kind: "tools_for_kind", entry_points: [bare.name] })),
  connector: startLinks(card({ kind: "tool", tool: kindOf("ai connector") })),
  code: startLinks(card({ kind: "tool", tool: kindOf("open-source code") })),
  service: startLinks(card({ kind: "tool", tool: kindOf("service") })),
  nothing: startLinks(card({ kind: "nothing" })),
};
// Every tool's own card, with its type, for the test to check each link.
out.toolStartLinks = data.tools.map((t) => ({
  kind: t.kind, ai: t.ai_interface, links: startLinks(card({ kind: "tool", tool: t.name })),
}));
// 16. each type's short label on a tool card, beside the Tools tab's Type
// cell for the same tool
const typeCell = (name) => [...w.document.querySelectorAll("#tool-rows tr")]
  .find((tr) => tr.querySelector('td[data-label="Tool"]').firstChild.textContent === name)
  .querySelector('td[data-label="Type"]').textContent;
out.kindLabels = [...new Set(data.tools.map((t) => t.kind))].sort().map((kind) => {
  const name = kindOf(kind);
  const meta = card({ kind: "tool", tool: name }).querySelector(".tool-head .meta").textContent;
  return { kind, tool: name, card: meta.split(", ")[0], table: typeCell(name) };
});
process.stdout.write(JSON.stringify(out));
