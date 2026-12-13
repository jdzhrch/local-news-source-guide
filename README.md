# Local news source guide

A web page for reporters at small local newsrooms. A reporter types one question about what they cover. An AI model says where the question lands in a fixed body of knowledge, and the page shows one clean result: which award-winning stories match (San Francisco is the first city; more will be added), which government sources those stories used, where a reporter can get each source, and which tools say they cover it. Each question stands alone; there is no conversation. The same page has two tables to browse: the stories with their sources, and the tools with their prices and what each tool says it covers. A second page, How to start (`/start`), tells a reporter how to start using each type of tool, and a third (`/start/opencivicquery`) shows one real session with one AI connector.

The site name is a placeholder. Change `DEFAULT_SITE_NAME` in `app/config.py`, or set `SITE_NAME`, and the page follows.

## How it fits together

One small Python service (Starlette on uvicorn, Python 3.13) serves the page, its data and the match endpoint from one address.

| Path | What it is |
|---|---|
| `app/main.py` | The web app: page, How to start page (`/start`), OpenCivicQuery session page (`/start/opencivicquery`), `/api/match`, `/healthz`, static files |
| `app/match.py` | The model call, the match format, and the check of every number and name against the data |
| `app/validation.py` | Checks on the question the page sends |
| `app/limits.py` | Per-visitor and daily request limits |
| `app/config.py` | Settings, limits and the site name |
| `prompts/instructions.md` | The model’s instructions: matching rules only |
| `knowledge/knowledge.md` | The knowledge text, built from the public data repository’s tables |
| `templates/index.html`, `static/` | The page: plain HTML, CSS and JavaScript, no build step |
| `templates/start.html`, `templates/opencivicquery.html`, `templates/footer.html` | The How to start page, the OpenCivicQuery session page, and the footer every page shares |
| `content/walkthrough.md`, `templates/walkthrough.html`, `static/walkthrough/` | The OpenCivicQuery walkthrough, its HTML and its screenshots, copied from the OpenCivicQuery repo |
| `scripts/copy_guide.py` | Copies the two guide files into this repo |
| `scripts/copy_walkthrough.py` | Copies the OpenCivicQuery walkthrough and its screenshots into this repo |
| `tests/fixtures/guide/` | A small invented sample of the two guide files |

The match endpoint takes `{"question": "<text>"}` and nothing else, adds the system prompt on the server, and calls `claude-opus-5-5` with adaptive thinking at the effort `EFFORT` sets (default `medium`). The model writes no answer. It returns one small JSON match through structured outputs (`output_config.format` with a JSON schema): a kind, a one-sentence reading in the reporter’s language, and story numbers, entry point names or a tool name. The server drops every number and name the data file does not know and sends the checked match back. The page then builds the whole result card from its own copy of the data. The browser never sees the API key and cannot send system text or history.

### The match endpoint

`POST /api/match` with `Content-Type: application/json` and the body `{"question": "I cover transportation"}`. The reply is `application/x-ndjson`, one JSON object per line:

1. `{"type": "status", "status": "matching"}` at once, so the page can show that matching runs.
2. Then exactly one of:
   - `{"type": "match", "kind": ..., "reading": ..., "stories": [...], "entry_points": [...], "tool": ..., "downgraded": ...}`. `kind` is `subject` (stories filled), `record` or `tools_for_kind` (entry points filled), `tool` (tool filled), or `too_broad`, `nothing` or `off_task` (all three empty). A data kind left with nothing known after the check, or a kind the schema does not have, becomes `nothing` with `downgraded: true`; the page then says plainly that nothing matched under the model’s reading. Names are compared without case, outer spaces, runs of inner spaces or the difference between curly and straight quote marks; nothing fuzzier. `reading` is one plain line of at most 400 characters.
   - `{"type": "refusal"}` when every model declined.
   - `{"type": "error", "code": ..., "message": ...}`, with a message safe to show. A match cut off at the output limit, or text that is no match object, is an error.

Bad requests get a JSON error with status 400, 408, 413, 415, 429 or 503 before any model call.

## Run it locally

```bash
uv sync
```

```bash
ANTHROPIC_API_KEY=placeholder PORT=8080 uv run python -m app.main
```

Open http://localhost:8080. The guide files and the walkthrough are committed, so the page runs without either copy script. The tables work with a placeholder key. Matching needs a real key: with a placeholder, the model call fails and the page shows that the guide is not available.

The two guide files are built together from the tables in the public data repository, [local-news-source-data](https://github.com/jdzhrch/local-news-source-data), by a builder that is not part of this repository. To copy a new build, give the copy script the folder that holds them: `uv run python scripts/copy_guide.py <folder>`. It copies `data.json` becomes `static/data/guide-data.json` (the page tables) and `knowledge.md` becomes `knowledge/knowledge.md` (the model’s knowledge). Both are copied byte for byte, so the model matches against exactly the stories, entry points and tools the page shows. Nothing is copied unless both files pass a basic shape check. Run it again after every rebuild of the guide files. To try the page with a small invented sample instead, run `uv run python scripts/copy_guide.py tests/fixtures/guide`.

The walkthrough script reads `../opencivicquery/docs/walkthrough.md`, or another path given as its argument, and only reads that repo. It copies the Markdown byte for byte to `content/walkthrough.md`, copies only the screenshots the Markdown shows or links to into `static/walkthrough/` (and removes any it no longer uses), and writes the Markdown as HTML to `templates/walkthrough.html`. The HTML is made here, with `markdown-it-py`, a development dependency only, so the running site needs no Markdown library. Headings move down one level, so the walkthrough’s title is an h2 under the session page’s h1 and its steps are h3s, with no level skipped; each screenshot gets its width and height, lazy loading and the Markdown’s alt text; links to other pages of the OpenCivicQuery repo point to the repo on GitHub, and outside links open in a new tab. Raw HTML other than `<sub>`, an image without a file or without alt text, or a link that is neither a web address nor a relative path stops the copy, and nothing is written. Run it again whenever the walkthrough changes over there; the committed files are what the site serves. The server refuses to start without `templates/walkthrough.html`, and so does the image build.

## Tests

```bash
uv run pytest
```

The tests use a fake model client, so they make no network calls and need no key. They cover request checks, every limit, the request shape (schema, effort, thinking, fallbacks, cache), the match check (unknown numbers and names dropped, a data kind with nothing left becomes `nothing`, loose kinds, wrong types, text around the JSON), refusals, cut-off matches, errors before and during the call, the logs, the font’s content type on a system without a MIME types file (as in the container image), and both copy scripts. `tests/test_start_page.py` covers the How to start page and the session page: their security headers, every number on them against the data file (also after the tool list changes, and no other number written in by hand), one part per type with the same names as the Tools list’s Type filter, a three-row table with no counts, the same shape in every part (before you start, steps, a framed example ending in its official guide, with the connector example’s last line linking to OpenCivicQuery’s install instructions), every command in a block inside a numbered step, the session page’s title, back link and disclosure in order, headings on both pages that never skip a level, every screenshot present with its size, alt text and lazy loading, the screenshot folder holding only what the walkthrough uses, the walkthrough HTML against the copied Markdown, every local link and anchor reaching a page or file, no dashes, inline styles, inline scripts or straight apostrophes in the copy, the navigation links back to the home page’s sections, and the part ids the result card links to. They also check that the page’s opening guidance matches the instructions, that all three pages carry the same footer (the fixed note, then the four-line block) and no other note above it repeats it, that the old footer sentence does not come back, that the instructions keep the reading to how the question was read (the rating clause only for a rating question), that the story count written in the instructions matches the data, and that every number and name in the instructions’ example matches exists in the data. `tests/test_card.py` renders the result card in jsdom under Node against the real data file (order of sources, the matrix dots against each source’s count, the lettered columns and key, every dot, letter, story name and key line checked against the stories’ sources in the data file, focus and pinning that name a story, one line per way to get a source, a single story shown at once, no matrix for one story or more than eight, the tools-for-a-kind summary and limits, tool tags opening in place, the downgraded message, the tool card wording, safe label lookups, the Stories tab label, the card headings and off-task message, the Tools tab, each type’s short label on a card matching the Tools tab’s Type name apart from case, the one link to the How to start page on each result that lists tools, and every tool’s own card linking to the part for its type). It is skipped when Node or jsdom is missing; set `JSDOM_PATH` to a jsdom folder if Node cannot find jsdom on its own.

## Settings

All limits come from environment variables. The defaults are in `app/config.py`.

| Variable | Default | What it limits |
|---|---|---|
| `MAX_MESSAGE_CHARS` | 2000 | Characters in one question |
| `VISITOR_REQUESTS_PER_HOUR` | 20 | Questions one visitor can ask in an hour |
| `DAILY_REQUEST_CEILING` | 100 | Questions all visitors together can ask in a day (resets at 00:00 UTC) |
| `MAX_TRACKED_VISITORS` | 100000 | Size of the visitor table in memory |
| `TRUSTED_PROXY_HOPS` | 1 | How many proxies add to `X-Forwarded-For` (see below) |
| `MAX_OUTPUT_TOKENS` | 128000 | Thinking plus the match for one question. The default is the most the model accepts, so in practice no match is cut off; the server refuses to start with a value above it or below 1024. A cut-off match is reported as an error. |
| `EFFORT` | `medium` | How hard the model thinks: `low`, `medium`, `high`, `xhigh` or `max`. The server refuses to start with any other value. Higher effort costs more tokens and time per match. |
| `CACHE_TTL` | `5m` | Prompt cache lifetime, `5m` or `1h` |
| `SITE_NAME` | Local news source guide | Name on the page |
| `ANTHROPIC_API_KEY` | none | The only source of the key |
| `PORT`, `HOST` | 8080, 0.0.0.0 | Where the server listens |

## What the limits can and cannot do

The limits slow down abuse and keep one visitor from using up the day. They are not a spending cap.

- **The hard cap on spending is the spend limit in the Anthropic Console**, which is already set for this key. Nothing in this service can stop charges once a request reaches Anthropic.
- **Counters live in memory.** They reset when the container restarts, and Cloud Run restarts containers when it scales to zero, deploys a new revision or moves an instance. After a restart, the daily ceiling and every visitor’s hourly count start again from zero.
- **Each instance counts on its own.** With three instances, the real daily ceiling is three times the setting. Deploy with `--max-instances=1` to make the counters mean what they say.
- **A visitor is an IP address.** People behind one office or school network share one count. Someone with many addresses gets many counts; the daily ceiling is the backstop for that. IPv6 addresses are grouped by their /64 network, since one household usually holds a whole /64.
- **`TRUSTED_PROXY_HOPS` must match the deployment.** Cloud Run’s front end adds the client address as the last entry of `X-Forwarded-For`, so the default of 1 is right for a service reached at its run.app address. Behind a Google load balancer, use 2. If the setting is higher than the real number of proxies, visitors can forge their address and reset their own count. With 0 the header is ignored, which suits a local run.
- **The hourly window starts with a visitor’s first question.** Close to the end of one window and the start of the next, a visitor can ask up to twice the hourly limit in a short span. The daily ceiling still applies.
- **The visitor table has a fixed size.** When it is full, the visitor seen longest ago is dropped, so a flood of new addresses cannot use up memory. A dropped visitor starts again from zero.
- **Each question stands alone.** The server keeps no history and accepts none, so every request costs one question’s worth of tokens. The hourly limit is what bounds how much one visitor can ask.

Other bounds: request bodies over the size the limits allow are refused before they are read in full, a body that takes more than 15 seconds to arrive is refused, the endpoint accepts only `application/json` (so other websites cannot make visitors’ browsers send questions), and Cloud Run’s `--concurrency` setting bounds how many matches run at once on one instance.

## Privacy

Questions and readings are never written to disk or to the logs. Each match request writes one log line with counts and status only: number of characters, the match kind, how many stories and entry points it kept and how many numbers or names it dropped, input and output tokens, cache read and cache write tokens, whether a fallback model answered, the stop reason and the time taken. Rejected and rate-limited requests log the reason only. Our own log lines carry no IP address either.

Two things sit outside this code:

- The Anthropic SDK logs full request bodies when `ANTHROPIC_LOG=debug` is set. The service pins the SDK’s logger to warnings whatever that variable says, but do not set it in production anyway.
- Cloud Run writes its own request log (time, path, status, client address) for every request. It does not include request bodies.

The footer says where questions go: to Claude by Anthropic, to find the matching stories, and that this site does not store them. That line holds because of what is described above: the question reaches the model call and nothing else. It is not in the log line (only its length), not in error replies, not in any file and not in a cache of ours; the prompt cache covers only the two system blocks before the question.

## Instructions, matching and the result card

`prompts/instructions.md` holds the approved matching rules. Change its wording only when the rules change upstream. It covers matching only: the kinds of match, generous matching on the main subject, nicknames, misspellings and other languages, the place rule (the reading says when a question is about a place outside San Francisco, and that so far the guide holds San Francisco stories), and when nothing fits. The reading says only how the question was read, in one short sentence. It adds a clause in two cases only: a place outside San Francisco, and a request to rate a tool (“the guide does not rate tools”). Everything about the shape of the result lives in the page code.

- **Opening guidance.** The page opens with the headline “What are you covering?”, a fixed intro line, one large question line and a row of four short example labels after “Try”. They are plain page text in `templates/index.html`, so showing them costs no model call. Each label carries its full example question in `data-question`; a click puts that question in the box and asks it. The four questions must stay the same as the “Example questions” list in the instructions; a test fails when the two differ. A `too_broad`, `nothing` or `off_task` match shows the reading (or a fixed message when the reading is empty) and the four labels again.
- **One question, one result.** After the first question the headline and intro step aside, the question line sits at the top, and the result sits directly under it on the page, with no box around it. A new question replaces the result. While matching runs, the result says so with moving dots, and the button and examples are disabled. When the match arrives, the page scrolls so the result is in view and the result takes focus without drawing an outline. The site name leads back to the opening and empties the question box.
- **The result card.** The page computes everything from `static/data/guide-data.json`:
  - A subject: the reading, how many stories match and how many are only partly about San Francisco, how many sources they used, then the sources sorted by how many of the stories used each; within the same count a source with a tool comes first, then by name, and a source the story does not identify always goes last. Each source shows its kind and level, where to get it and its tools. With two to eight stories the sources form a matrix: one lettered column per story (A, B, C), one row per source, a yellow dot where that story used that source and an empty ring where it did not, and the lettered story list (headline linked, outlet) under it. Pointing at, tapping or focusing a dot or a letter names the story beside the letters and marks its column and its line in the list; a tap or click on a letter pins the column (Escape clears it). The names of all the stories sit stacked in one place, which is as tall as the longest, so showing one moves and covers nothing; on screens 1000 px and wider the letters row stays in view while the sources scroll. A used source is a large yellow dot with a heavy black edge and an unused one a small thin grey ring, so the two read apart without colour. Each row carries a hidden sentence for screen readers (“Used by 3 of 5 stories: A, B, D.”). With more than eight stories each source shows a plain count (“3 of 12 stories”) instead, and a button opens the stories. With one story there is no count and the story shows at once under the heading “Story”.
  - Where to get it: when a source has more than one way to get it (the website, an official API or bulk download, an outside service), each way shows as its own short line with its link, in the data’s own words.
  - A record: the entry points that hold it, each with how many stories used it, where to get it and its tools, then the stories that used them.
  - Which tools cover a kind of record: a summary that says how many of the entry points the tools cover between them, each tool once with its kind, price and the entry points it covers (with any limit the tool states for one of them), then the entry points no tool covers.
  - A tool: its kind, price, records, places and period in its own words, then the entry points it names and those of a kind it says it covers, each with “N stories used it”.
  - The Stories tab counts each story’s “questions answered” (one per need and source pair). On the card, a source is a place to get records, so the two counts carry different names.
- **Rules the card follows.** Tools sort with no programming first (services and AI connectors before open-source code), then by price: free, free tier plus paid, paid, price not public, then by name; in the tools-for-a-kind card, a tool that covers more of the entry points comes first within the same kind and price. A source with no tool says “No tool in our list says it covers this.” A press office, and a source the story does not name, shows only its route. A tool’s stated limit shows beside it where the data records one for that entry point. Award details stay in the Stories tab. Card headings name the list (“Sources”, “Tools”) and do not explain the order.
- **Long parts.** A list shows its first five rows; a “Show all” button opens the rest in place at once and moves focus to the first new row. A source shows its first two tools as tags, and a “+N” button opens the rest in place. The story list opens and closes in place. Nothing waits on the model after the match.
- **Safety.** The page builds every element with DOM methods and `textContent`. Labels are looked up only among a table’s own keys, so a data value such as `constructor` cannot reach a built-in property. Static files carry the same `nosniff` header as the page. The model’s reading is plain text. Every link comes from the data file: web addresses inside a “where to get it” line become short links (host and path) that open in a new tab, and only `http` and `https` addresses become links.
- **Page layout.** The look is a reporter’s desk: a pure white page, black text, links in ballpoint blue (#1F3FD1), and highlighter yellow (#FFE45C) used only on data (the matrix dots, the marked column and letter). There is no bar, no tab strip and no gray panel; structure comes from alignment, spacing and type size, with hairlines between rows. The one box is the thin frame, with no fill, around each worked example on How to start, so an example reads apart from the steps for any tool. There are no all-caps labels, no arrows after link text and no strings of details joined by middle dots. The small site name sits top left and leads to the opening; “Stories”, “Tools” and “How to start” are three quiet links top right. Under the intro, one small line says San Francisco is the first city in the guide and more cities are coming. The scope line (counts from the data file) sits quietly at the foot of the page above the footer: so far, the San Francisco stories and the places to get records they used, and the tools, which are not limited to San Francisco. Nothing on the page states San Francisco as a permanent limit. The page carries one fixed note, the first footer line: the AI model’s match can be wrong, a tool’s coverage is the tool’s own claim, and we did not check those claims. Under it, a four-line block says where the data is (the public data repository), where the site’s code is (this repository), where a question goes and that the site does not store it, and who made the site, with a link to the data repository’s issues page. No other explanatory note appears: the tabs have no intro text, and the tools method text in the data file is not shown. One type family, Schibsted Grotesk, is self-hosted as a variable woff2 in `static/fonts/` with its SIL Open Font License (`static/fonts/OFL.txt`), taken from the font’s official repository (github.com/schibsted/schibsted-grotesk). Below 700 px wide the button drops under the question line, matrix rows put the dots under the source name and where to get it under the dots at full width, and the tables become stacked rows. Motion only answers an action and stops under reduced motion.
- **Story count.** The instructions say the guide holds 57 stories. A test compares that number with the data file, so a rebuild that changes the count fails the tests until the instructions are updated upstream.

- **How to start.** One link above the Tools table, and one on each result that lists tools, lead to `/start`. On a tool’s own card the link goes to the part of `/start` for that tool’s type: `#ai-connector`, `#service` (every service, with or without an API) or `#open-source-code`.

## The How to start page

`/start` is plain server-made HTML with no script, so it works with JavaScript off. It has the same masthead, footer, type and colours as the home page; its “Stories” and “Tools” links lead back to the home page’s sections. Its parts follow the three types in the Tools list’s Type column, with the same names. In order: the title and intro, a table of three rows (one per type) and four columns (type, what it is, whether you need to code, what you need), with each type linking to its part, then three parts with ids other pages can link to: `ai-connector`, `service` and `open-source-code`, then a closing note that says which examples we ran ourselves. Every part has the same shape: one sentence on what the type is; “Before you start” with three rows (code, account, install); the steps for any tool of that type; one worked example in a thin frame, ending with its official guide (the connector example first links to the whole session, then to OpenCivicQuery’s install instructions); the Service part has two ways in, the website and an API, each with its own steps and example. The examples are OpenCivicQuery in Claude (connector), Census Reporter (website), Shovels (API, through its Google Sheets add-on) and the congress package for R (open-source code).

`/start/opencivicquery` holds the whole OpenCivicQuery session: the title, a link back to the connector part of `/start`, a sentence saying who built OpenCivicQuery, then the walkthrough copied from its repo, unchanged. The connector part of `/start` keeps only the steps to connect and links to this page. The “How to start” link in the masthead stays marked on this page.

The numbers on both How to start pages (all tools, AI connectors, services, services that offer an API) are counted from `static/data/guide-data.json` when the server starts. Outside links open in a new tab, like the tool links on the home page. Screenshots have a thin grey edge, at most 480 px wide, and load only as they come into view. Commands use a quiet monospace that wraps, so nothing scrolls sideways on a phone; below 700 px the table becomes stacked rows and the example frames take less padding.

## Prompt files and caching

`prompts/instructions.md` and `knowledge/knowledge.md` are read once at startup and sent as two system blocks, byte for byte the same on every request. The prompt cache breakpoint sits after the knowledge text, so every visitor reads the same cached prefix. The match schema is the same on every request, so the API compiles it once and keeps the compiled grammar for 24 hours after its last use; the first request with a new schema waits a little longer.

To check that caching works after launch, look at `cache_read_input_tokens` in the log lines: after the first request, it should be close to the size of the two files in tokens. If it stays at zero, something changed the files or the request between calls. Editing either file requires a restart, and the first request after a restart writes the cache again.

`CACHE_TTL=1h` costs more per cache write and keeps the cache through gaps of up to an hour. With visitors more than five minutes apart on most days, the default `5m` costs less.

## Refusals and fallbacks

Anthropic’s safety classifiers can decline a request, sometimes a harmless one. The request opts into server-side fallbacks (`fallbacks: "default"` with the `server-side-fallback-2026-07-01` beta), so a declined request runs again on the model Anthropic recommends for that kind of refusal, within the same call. The log line records `fallback_used` and `served_by`. If every model declines, the page asks the visitor to rephrase. Nothing from a declined request reaches the page, since the server sends the match only after the call ends.

## Data and git

`static/data/guide-data.json` and `knowledge/knowledge.md` are copied by `scripts/copy_guide.py` and committed with the code, so each commit records the data the page and the model used. Do not edit them by hand: change the data, rebuild the guide files, and copy again. The Dockerfile stops the build if either file is missing, and the server refuses to start without them. The counts in the page’s scope line, at the foot of the page, come from the data file’s `scope` when the server starts.

The page links its script and style sheet with a short hash of their contents, so after an update a returning visitor’s browser cannot pair a cached old script with new table data.

## Deploying

The site runs on Cloud Run at https://local-news-source-guide-1040721507408.us-west1.run.app, deployed by hand. It was first deployed on Dec. 13, 2026. It runs as its own service account, which holds one permission: Secret Manager Secret Accessor on the secret with the key. It has no role on the project, so the public page cannot reach anything else there. The deployment pins the key’s secret version instead of `latest`.

Cloud Run keeps paths that end in `z`, such as `/healthz`, for itself. At the run.app address `/healthz` returns Cloud Run’s own 404 and never reaches the app. Check the site with a page or a question instead.

The cost of a question depends on the prompt cache, which lasts five minutes. The first question after a quiet spell writes the cache, about 86,000 input tokens. A question within five minutes of the last one reads the cache, which costs a small fraction of that.

To deploy again:

1. Run the copy scripts.
2. Build the image from this folder for `linux/amd64`, the only platform Cloud Run runs, and push it to an Artifact Registry repository in the project. On an Apple silicon Mac a plain `docker build` makes an arm64 image that Cloud Run refuses, so pass `--platform linux/amd64` (this needs BuildKit, through `docker buildx build`). Building in Cloud Build with `gcloud run deploy --source .` avoids the local build and makes an amd64 image.
3. The service account the site runs as needs the Secret Manager Secret Accessor role on the secret that holds the key. Without it the new revision fails to start. Give it only that role, on that secret.
4. Deploy to Cloud Run with the key from Secret Manager mapped to `ANTHROPIC_API_KEY`, one instance, a request timeout long enough for a long match, and public access, since the page has no sign-in. For example: `gcloud run deploy <service> --source=. --project=<project> --region=<region> --service-account=<runtime-account> --set-secrets=ANTHROPIC_API_KEY=<secret-name>:<version> --allow-unauthenticated --max-instances=1 --concurrency=40 --timeout=900`. The image listens on the `PORT` Cloud Run sets (8080), so no port flag is needed, and the default 512 MiB of memory is enough (the server uses about 120 MiB). `TRUSTED_PROXY_HOPS` stays at 1 for the run.app address.
5. Ask one question and check the log line: status `ok`, then `cache_read_input_tokens` above zero on the second question.

## License

The code is under the MIT License (see `LICENSE`). Three parts come from elsewhere and keep their own terms:

- `static/data/guide-data.json` and `knowledge/knowledge.md` are built from the public data repository, [local-news-source-data](https://github.com/jdzhrch/local-news-source-data), and are under its license, CC BY 4.0.
- Schibsted Grotesk in `static/fonts/` is under the SIL Open Font License (`static/fonts/OFL.txt`).
- `content/walkthrough.md` and the screenshots in `static/walkthrough/` come from [OpenCivicQuery](https://github.com/jdzhrch/Open-Civic-Query), which is also under the MIT License.
