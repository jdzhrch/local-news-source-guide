// The Method and Dataset pages as the server makes them, run in jsdom under
// Node with the real data file. Prints what each page shows as JSON for
// tests/test_method_dataset.py. The test writes the two pages to files and
// passes their paths in METHOD_HTML and DATASET_HTML.
const fs = require("fs");
const { JSDOM } = require(process.env.JSDOM_REQUIRE);
const R = process.env.ROOT;
const data = JSON.parse(fs.readFileSync(R + "/static/data/guide-data.json", "utf8"));
const script = fs.readFileSync(R + "/static/app.js", "utf8") + "\nwindow.__x = { init };";

// The page without its script tag; the script goes in after load, so only
// the call below starts it. Each fetch of the data file is counted.
async function open(file, { pageData = data } = {}) {
  const html = fs.readFileSync(file, "utf8").replace(/<script[^>]*><\/script>/g, "");
  const dom = new JSDOM(html, { runScripts: "dangerously", url: "http://localhost/" });
  const w = dom.window;
  if (w.document.readyState !== "complete") await new Promise((done) => w.addEventListener("load", done));
  w.__fetches = 0;
  w.fetch = () => {
    w.__fetches += 1;
    return Promise.resolve({ ok: true, json: () => Promise.resolve(JSON.parse(JSON.stringify(pageData))) });
  };
  const sc = w.document.createElement("script");
  sc.textContent = script;
  w.document.head.append(sc);
  await w.__x.init();
  return w;
}

const text = (node) => (node ? node.textContent : null);
const value = (td) => (td ? [...td.childNodes]
  .filter((n) => !(n.nodeType === 1 && n.classList.contains("cell-label"))).map((n) => n.textContent).join("") : null);
const set = (w, node, v) => {
  node.value = v;
  node.dispatchEvent(new w.Event("input"));
};

(async () => {
  const out = {};

  // ---- Method: the switches on the figures ----
  const m = await open(process.env.METHOD_HTML);
  const md = m.document;
  out.method = { fetches: m.__fetches, figures: {} };
  for (const figure of md.querySelectorAll("figure.fig")) {
    const controls = figure.querySelector(".fig-controls");
    if (!controls) continue;
    const groups = [...controls.querySelectorAll("fieldset")];
    const radios = groups.map((g) => [...g.querySelectorAll("input")]);
    const shown = () => [...figure.querySelectorAll("[data-variant]")].filter((v) => !v.hidden).map((v) => v.dataset.variant);
    const result = {
      controlsHidden: controls.hidden,
      groups: groups.map((g) => ({
        legend: text(g.querySelector("legend")),
        options: [...g.querySelectorAll("input")].map((input) => {
          const label = g.querySelector(`label[for="${input.id}"]`);
          return { type: input.type, name: input.name, value: input.value, checked: input.checked, label: text(label) };
        }),
      })),
      atStart: shown(),
      picks: {},
    };
    // Every combination of choices, picked as a reader would: a change event
    // from the radio that was picked.
    const combos = radios.reduce((acc, list) => acc.flatMap((c) => list.map((r) => [...c, r])), [[]]);
    for (const combo of combos) {
      for (const radio of combo) {
        radio.checked = true;
        radio.dispatchEvent(new m.Event("change", { bubbles: true }));
      }
      result.picks[combo.map((r) => r.value).join("-")] = shown();
    }
    out.method.figures[figure.id] = result;
  }

  // ---- Dataset: the list of stories ----
  const d = await open(process.env.DATASET_HTML);
  const dd = d.document;
  const rows = () => [...dd.querySelectorAll("#story-rows > tr")];
  const cells = (tr) => {
    const a = tr.querySelector("th a");
    return {
      id: tr.id,
      first: tr.cells[0] ? tr.cells[0].tagName : null,
      headline: text(tr.querySelector("th")),
      href: a ? a.getAttribute("href") : null,
      target: a ? a.getAttribute("target") : null,
      rel: a ? a.getAttribute("rel") : null,
      outlet: value(tr.querySelector('td[data-label="Outlet"]')),
      awards: [...tr.querySelectorAll('td[data-label="Awards"] li')].map(text),
      about: value(tr.querySelector('td[data-label="About San Francisco"]')),
      sources: value(tr.querySelector('td[data-label="Government sources"]')),
      summary: value(tr.querySelector('td[data-label="Summary"]')),
    };
  };
  const head = [...dd.querySelectorAll("table.stories-list thead th")].map(text);
  const labelErrors = rows().flatMap((tr) => [...tr.cells].flatMap((c, i) => {
    const first = c.firstElementChild;
    const own = first && first.classList.contains("cell-label") ? first.textContent : null;
    const wanted = c.tagName === "TH" ? null : head[i];
    return own === wanted ? [] : [[tr.id, i, own, wanted]];
  }));
  const count = () => text(dd.querySelector("#story-count"));
  const search = dd.querySelector("#story-search");
  const ids = () => rows().map((tr) => tr.id);
  out.dataset = { fetches: d.__fetches, head, count: count(), rows: rows().map(cells), labelErrors, searches: {} };
  for (const query of process.env.STORY_QUERIES.split("|")) {
    set(d, search, query);
    out.dataset.searches[query] = { count: count(), ids: ids() };
  }
  search.focus();
  set(d, search, "court");
  out.dataset.afterTyping = { focused: dd.activeElement === search, role: dd.querySelector("#story-count").getAttribute("role") };
  set(d, search, "");
  out.dataset.cleared = count();

  // The three single quotes a reporter may type find a headline written with
  // a straight apostrophe and one written with a right quote.
  const QUOTES = ["'", "‘", "’"];
  const extra = JSON.parse(JSON.stringify(data));
  const first = extra.stories[0];
  extra.stories.push({ ...first, id: 9001, headline: "Quinn's records" }, { ...first, id: 9002, headline: "Quinn’s records" });
  const q = await open(process.env.DATASET_HTML, { pageData: extra });
  const qbox = q.document.querySelector("#story-search");
  out.dataset.apostrophes = Object.fromEntries(QUOTES.map((quote) => {
    set(q, qbox, `quinn${quote}s`);
    return [quote, [...q.document.querySelectorAll("#story-rows > tr")].map((tr) => tr.id)];
  }));
  process.stdout.write(JSON.stringify(out));
})().catch((err) => {
  process.stderr.write(String(err && err.stack ? err.stack : err));
  process.exit(1);
});
