"""One small web service: the pages, their data, and the match endpoint."""

from __future__ import annotations

import asyncio
import hashlib
import html
import json
import logging
import mimetypes
import os
import sys
from pathlib import Path
from typing import Any

import anthropic
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import HTMLResponse, JSONResponse, Response, StreamingResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from .config import ROOT, Settings
from .figures import method_values
from .limits import Limiter, visitor_key
from .match import Catalog, load_system, log_event, run_match
from .validation import TOO_LARGE, InvalidRequest, parse_question

STATIC = ROOT / "static"
# A slow sender holds a connection slot; a body this small arrives in well
# under a second on any working connection.
BODY_READ_SECONDS = 15
TEMPLATES = ROOT / "templates"
TEMPLATE = TEMPLATES / "index.html"
SOURCES_TEMPLATE = TEMPLATES / "sources.html"
TOOLS_TEMPLATE = TEMPLATES / "tools.html"
METHOD_TEMPLATE = TEMPLATES / "method.html"
DATASET_TEMPLATE = TEMPLATES / "dataset.html"
START_TEMPLATE = TEMPLATES / "start.html"
SESSION_TEMPLATE = TEMPLATES / "opencivicquery.html"
# Shared by every page, and the walkthrough made by scripts/copy_walkthrough.py.
FOOTER = TEMPLATES / "footer.html"
WALKTHROUGH = TEMPLATES / "walkthrough.html"
COUNTS = ("stories", "entry_points", "tools")
# The four sections in every page's masthead, in order. The site name leads
# to the home page, so it has no link here.
SECTIONS = (
    ("/sources", "Sources"),
    ("/tools", "Tools"),
    ("/method", "Method"),
    ("/dataset", "Dataset"),
)

SECURITY_HEADERS = {
    "Content-Security-Policy": (
        "default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self' data:; "
        "connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"
    ),
    "X-Content-Type-Options": "nosniff",
    "Referrer-Policy": "no-referrer",
}

LIMIT_REPLIES = {
    "visitor": (
        "visitor_limit",
        "You have asked the most questions allowed in an hour. Please try again later.",
    ),
    "daily": (
        "daily_limit",
        "The guide has answered all the questions it can today. Please come back tomorrow.",
    ),
}


class StaticWithHeaders(StaticFiles):
    """Static files with the same nosniff header as the page and the API."""

    async def get_response(self, path: str, scope: Any) -> Response:
        response = await super().get_response(path, scope)
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response


def setup_logging() -> None:
    """Our own log lines go to stdout as JSON. Library loggers stay quiet.

    The SDK logs full request bodies at debug level when ANTHROPIC_LOG is
    set, so its logger is pinned to WARNING whatever the environment says.
    """
    guide = logging.getLogger("guide")
    if not guide.handlers:
        handler = logging.StreamHandler(sys.stdout)
        handler.setFormatter(logging.Formatter("%(message)s"))
        guide.addHandler(handler)
    guide.setLevel(logging.INFO)
    guide.propagate = False
    for name in ("anthropic", "httpx", "httpx2", "httpcore"):
        logging.getLogger(name).setLevel(logging.WARNING)


def make_client() -> Any | None:
    """Build the client from ANTHROPIC_API_KEY only, or return None.

    The key is passed explicitly so the SDK never falls back to a local
    sign-in profile or other credentials on the machine.
    """
    key = os.environ.get("ANTHROPIC_API_KEY", "").strip()
    if not key:
        return None
    return anthropic.AsyncAnthropic(api_key=key)


def asset_version() -> str:
    """A short hash of the script and style sheet. The page links them with it,
    so a browser never pairs a cached old script with new table data."""
    digest = hashlib.sha256()
    for name in ("app.js", "style.css"):
        digest.update((STATIC / name).read_bytes())
    return digest.hexdigest()[:12]


def guide_data() -> dict[str, Any]:
    path = STATIC / "data" / "guide-data.json"
    if not path.is_file():
        raise FileNotFoundError(f"{path} is missing (run scripts/copy_guide.py)")
    return json.loads(path.read_text(encoding="utf-8"))


def scope_counts(data: dict[str, Any]) -> dict[str, str]:
    """The scope line counts, read from the same data file the tables load, so
    the page never carries a stale number of its own."""
    scope = data.get("scope", {})
    return {f"{{{{COUNT_{key.upper()}}}}}": html.escape(str(scope.get(key, ""))) for key in COUNTS}


def tool_counts(data: dict[str, Any]) -> dict[str, str]:
    """The numbers on the Tools page and the How to start pages, counted from
    the tools list."""
    tools = [t for t in data.get("tools", []) if isinstance(t, dict)]
    services = [t for t in tools if t.get("kind") == "service"]
    counts = {
        "TOOLS_ALL": len(tools),
        "TOOLS_CONNECTOR": sum(t.get("kind") == "ai connector" for t in tools),
        "TOOLS_SERVICE": len(services),
        "TOOLS_SERVICE_API": sum(t.get("ai_interface") in ("api", "both") for t in services),
        "TOOLS_CODE": sum(t.get("kind") == "open-source code" for t in tools),
    }
    return {f"{{{{{key}}}}}": str(value) for key, value in counts.items()}


def fill(page: str, values: dict[str, str]) -> str:
    for token, value in values.items():
        page = page.replace(token, value)
    return page


def masthead(section: str = "", *, within: bool = False, heading: bool = False) -> str:
    """The site name, which leads home, and the four sections.

    `section` is the path of the section the page belongs to. The page that is
    the section itself marks its link as the current page; a page inside a
    section (`within`, such as How to start inside Tools) marks the link as the
    section it sits in. On the home page the site name is the page's heading.
    """
    tag = "h1" if heading else "p"
    links = []
    for path, label in SECTIONS:
        current = ""
        if path == section:
            current = ' aria-current="true"' if within else ' aria-current="page"'
        links.append(f'    <a href="{path}" class="tab"{current}>{label}</a>')
    return "\n".join(
        [
            '<header class="wrap masthead">',
            f'  <{tag} class="site-name"><a href="/" class="home">{{{{SITE_NAME}}}}</a></{tag}>',
            '  <nav class="tabs" aria-label="Sections">',
            *links,
            "  </nav>",
            "</header>",
        ]
    )


def shared_values(settings: Settings, header: str) -> dict[str, str]:
    # The masthead and the footer go in first, so the site name in them is
    # filled too.
    return {
        "{{MASTHEAD}}": header,
        "{{FOOTER}}": FOOTER.read_text(encoding="utf-8").rstrip("\n"),
        "{{ASSET_VERSION}}": asset_version(),
        "{{SITE_NAME}}": html.escape(settings.site_name),
    }


def render_index(settings: Settings) -> str:
    page = TEMPLATE.read_text(encoding="utf-8")
    values = {
        **shared_values(settings, masthead(heading=True)),
        **scope_counts(guide_data()),
        "{{MAX_MESSAGE_CHARS}}": str(settings.max_message_chars),
    }
    return fill(page, values)


def render_section(
    settings: Settings, template: Path, section: str, extra: dict[str, str] | None = None
) -> str:
    """A page that is one of the four sections: Sources, Tools, Method, Dataset.
    `extra` holds the page's own values, such as the Method page's figures."""
    return fill(
        template.read_text(encoding="utf-8"),
        {
            **shared_values(settings, masthead(section)),
            **tool_counts(guide_data()),
            **(extra or {}),
        },
    )


def render_start(settings: Settings) -> str:
    """The How to start page, inside the Tools section."""
    return fill(
        START_TEMPLATE.read_text(encoding="utf-8"),
        {**shared_values(settings, masthead("/tools", within=True)), **tool_counts(guide_data())},
    )


def render_session(settings: Settings) -> str:
    """The page with the whole OpenCivicQuery session. The walkthrough goes in
    last, so text in it that looks like a token stays as written."""
    if not WALKTHROUGH.is_file():
        raise FileNotFoundError(f"{WALKTHROUGH} is missing (run scripts/copy_walkthrough.py)")
    page = fill(
        SESSION_TEMPLATE.read_text(encoding="utf-8"),
        {**shared_values(settings, masthead("/tools", within=True)), **tool_counts(guide_data())},
    )
    return page.replace("{{WALKTHROUGH}}", WALKTHROUGH.read_text(encoding="utf-8").rstrip("\n"))


async def read_body(request: Request, limit: int) -> bytes:
    """Read at most `limit` bytes, whatever Content-Length claims."""
    declared = request.headers.get("content-length")
    if declared is not None and (not declared.isdigit() or int(declared) > limit):
        raise InvalidRequest(TOO_LARGE, 413)
    body = bytearray()
    async for chunk in request.stream():
        body.extend(chunk)
        if len(body) > limit:
            raise InvalidRequest(TOO_LARGE, 413)
    return bytes(body)


def create_app(settings: Settings | None = None, client: Any | None = None) -> Starlette:
    settings = settings or Settings.from_env()
    setup_logging()
    # Python 3.13 knows .woff2 only from the system's mime.types file, which
    # the slim container image does not have. Without this line the font is
    # served as text/plain there.
    mimetypes.add_type("font/woff2", ".woff2")
    system = load_system(settings)
    catalog = Catalog.load(settings.data_path)
    # Every page is made once, at startup, and served as it is.
    pages = {
        "/": render_index(settings),
        "/sources": render_section(settings, SOURCES_TEMPLATE, "/sources"),
        "/tools": render_section(settings, TOOLS_TEMPLATE, "/tools"),
        "/method": render_section(
            settings, METHOD_TEMPLATE, "/method", method_values(guide_data())
        ),
        "/dataset": render_section(settings, DATASET_TEMPLATE, "/dataset"),
        "/start": render_start(settings),
        "/start/opencivicquery": render_session(settings),
    }
    limiter = Limiter(
        settings.visitor_requests_per_hour,
        settings.daily_request_ceiling,
        settings.max_tracked_visitors,
    )
    if client is None:
        client = make_client()
    if client is None:
        log_event(event="startup", severity="WARNING", status="no_api_key")

    def error(message: str, status: int, code: str) -> JSONResponse:
        return JSONResponse({"error": message, "code": code}, status, headers=SECURITY_HEADERS)

    def page(text: str):
        async def endpoint(request: Request) -> Response:
            headers = {**SECURITY_HEADERS, "Cache-Control": "no-cache"}
            return HTMLResponse(text, headers=headers)

        return endpoint

    async def health(request: Request) -> Response:
        return JSONResponse({"ok": True})

    async def match(request: Request) -> Response:
        content_type = request.headers.get("content-type", "").split(";")[0].strip().lower()
        if content_type != "application/json":
            # Browsers must preflight a cross-site JSON POST, and this server
            # answers no preflight, so other sites cannot spend visitors' quota.
            return error("The request must be sent as JSON.", 415, "invalid")
        try:
            async with asyncio.timeout(BODY_READ_SECONDS):
                body = await read_body(request, settings.max_body_bytes)
            question = parse_question(body, settings)
        except TimeoutError:
            log_event(event="match", status="rejected", reason="slow_body", http_status=408)
            return error("The request took too long to arrive.", 408, "invalid")
        except InvalidRequest as exc:
            log_event(event="match", status="rejected", reason=exc.code, http_status=exc.status)
            return error(str(exc), exc.status, exc.code)
        if client is None:
            return error("The guide is not configured yet.", 503, "unavailable")

        hit = limiter.check(visitor_key(request, settings.trusted_proxy_hops))
        if hit is not None:
            code, message = LIMIT_REPLIES[hit]
            log_event(
                event="match",
                status="limited",
                reason=code,
                tracked_visitors=limiter.tracked_visitors,
            )
            return error(message, 429, code)

        stream = run_match(client, system, question, settings, catalog)
        headers = {**SECURITY_HEADERS, "Cache-Control": "no-store", "X-Accel-Buffering": "no"}
        return StreamingResponse(stream, media_type="application/x-ndjson", headers=headers)

    return Starlette(
        routes=[
            *(Route(path, page(text), methods=["GET"]) for path, text in pages.items()),
            Route("/healthz", health, methods=["GET"]),
            Route("/api/match", match, methods=["POST"]),
            Mount("/static", StaticWithHeaders(directory=STATIC), name="static"),
        ]
    )


def main() -> None:
    import uvicorn

    port = int(os.environ.get("PORT", "8080"))
    host = os.environ.get("HOST", "0.0.0.0")
    # access_log=False: uvicorn's access log would add client addresses and
    # paths to our logs. Cloud Run keeps its own request log.
    uvicorn.run(create_app(), host=host, port=port, access_log=False, proxy_headers=False)


if __name__ == "__main__":
    main()
