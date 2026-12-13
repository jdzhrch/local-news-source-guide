"""Ask Claude where a reporter's question lands in the guide, and check it.

The model's only job is matching: it maps loose words to stories, entry
points or a tool in the knowledge file and writes one short reading
sentence. The page builds everything else from its own data file. The
system prompt is built once at startup and never changes, so the prompt
cache can reuse it across visitors. Nothing here logs or stores the
question or the reading.
"""

from __future__ import annotations

import json
import logging
import re
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import anthropic

from .config import FALLBACK_BETA, MODEL, Settings

log = logging.getLogger("guide")

BUSY = "The guide is busy right now. Please try again in a minute."
UNAVAILABLE = "The guide is not available right now. Please try again later."
UNREACHABLE = "The guide could not reach the model. Please try again."

# What a question can land on. "subject" gives stories; "record" gives the
# entry points that hold a kind of record or a fact; "tools_for_kind" gives
# entry points to show by tool; "tool" gives one tool. The last three are
# messages with no data: too broad, nothing fits, or outside the guide.
KINDS = ("subject", "record", "tools_for_kind", "tool", "too_broad", "nothing", "off_task")
MESSAGE_KINDS = ("too_broad", "nothing", "off_task")
MAX_READING_CHARS = 400

# Every field is required and none is a union, so the schema stays far below
# the API's limits on optional and union parameters.
SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "kind": {"type": "string", "enum": list(KINDS)},
        "reading": {"type": "string"},
        "stories": {"type": "array", "items": {"type": "integer"}},
        "entry_points": {"type": "array", "items": {"type": "string"}},
        "tool": {"type": "string"},
    },
    "required": ["kind", "reading", "stories", "entry_points", "tool"],
    "additionalProperties": False,
}


# Quote marks a model may write either way. Only these are forgiven, with
# case and spacing: a name must otherwise be the name the data writes.
QUOTES = str.maketrans({"\u2018": "'", "\u2019": "'", "\u201c": '"', "\u201d": '"'})


def name_key(name: str) -> str:
    """A name without case, outer spaces, runs of inner spaces or curly quotes."""
    return re.sub(r"\s+", " ", name.translate(QUOTES)).strip().casefold()


@dataclass(frozen=True)
class Catalog:
    """The names and numbers a match may use, from the page's data file."""

    stories: frozenset[int]
    entry_points: dict[str, str]  # name_key(name) -> name as written
    tools: dict[str, str]

    @classmethod
    def load(cls, path: Path) -> Catalog:
        if not path.is_file():
            raise FileNotFoundError(f"{path} is missing (run scripts/copy_guide.py)")
        data = json.loads(path.read_text(encoding="utf-8"))

        def names(items: Any) -> dict[str, str]:
            out = {}
            for item in items if isinstance(items, list) else []:
                name = item.get("name") if isinstance(item, dict) else None
                if isinstance(name, str) and name.strip():
                    out[name_key(name)] = name
            return out

        stories = frozenset(
            s["id"]
            for s in data.get("stories", [])
            if isinstance(s, dict) and isinstance(s.get("id"), int)
        )
        return cls(stories, names(data.get("entry_points")), names(data.get("tools")))


def load_system(settings: Settings) -> list[dict[str, Any]]:
    """Read the two prompt files once. Both blocks stay byte-identical."""
    blocks = []
    for path in (settings.instructions_path, settings.knowledge_path):
        if not path.is_file():
            hint = " (run scripts/copy_guide.py)" if path == settings.knowledge_path else ""
            raise FileNotFoundError(f"{path} is missing{hint}")
        text = path.read_text(encoding="utf-8")
        if not text.strip():
            raise ValueError(f"{path.name} is empty")
        blocks.append({"type": "text", "text": text})
    cache: dict[str, str] = {"type": "ephemeral"}
    if settings.cache_ttl == "1h":
        cache["ttl"] = "1h"
    # One breakpoint after the knowledge text: everything before it is shared
    # by every visitor.
    blocks[-1]["cache_control"] = cache
    return blocks


def read_json(text: str) -> dict[str, Any] | None:
    """The match object from the model's text. Structured output should make
    this plain JSON; if anything surrounds it, take the outermost braces."""
    for candidate in (text, text[text.find("{") : text.rfind("}") + 1]):
        try:
            value = json.loads(candidate)
        except (ValueError, RecursionError):
            continue
        if isinstance(value, dict):
            return value
    return None


def clean_text(value: Any) -> str:
    """One line of plain text, cut at a word near the limit."""
    text = re.sub(r"\s+", " ", value if isinstance(value, str) else "").strip()
    if len(text) <= MAX_READING_CHARS:
        return text
    cut = text[:MAX_READING_CHARS].rsplit(" ", 1)[0]
    return cut.rstrip(" ,;:") + "…"


def _strings(value: Any) -> list[str]:
    return [v for v in value if isinstance(v, str)] if isinstance(value, list) else []


def check_match(raw: dict[str, Any], catalog: Catalog) -> tuple[dict[str, Any], int]:
    """Keep only what the data knows. Returns the match and how many numbers
    or names were dropped. A data kind left with nothing, or a kind the
    schema does not have, becomes "nothing" with "downgraded" set, so the
    page can say plainly that nothing matched: the model's reading was
    written for a match that is gone."""
    kind = raw.get("kind")
    kind = kind.strip().lower() if isinstance(kind, str) else ""
    downgraded = kind not in KINDS
    if downgraded:
        kind = "nothing"
    dropped = 0
    stories: list[int] = []
    points: list[str] = []
    tool = ""
    if kind == "subject":
        for n in raw.get("stories") if isinstance(raw.get("stories"), list) else []:
            # bool is an int in Python; a story number never is.
            if isinstance(n, int) and not isinstance(n, bool) and n in catalog.stories:
                if n not in stories:
                    stories.append(n)
            else:
                dropped += 1
        stories.sort()
        if not stories:
            kind, downgraded = "nothing", True
    elif kind in ("record", "tools_for_kind"):
        for name in _strings(raw.get("entry_points")):
            known = catalog.entry_points.get(name_key(name))
            if known is None:
                dropped += 1
            elif known not in points:
                points.append(known)
        if not points:
            kind, downgraded = "nothing", True
    elif kind == "tool":
        name = raw.get("tool")
        known = catalog.tools.get(name_key(name)) if isinstance(name, str) else None
        if known is None:
            dropped += 1
            kind, downgraded = "nothing", True
        else:
            tool = known
    match = {
        "kind": kind,
        "reading": clean_text(raw.get("reading")),
        "stories": stories,
        "entry_points": points,
        "tool": tool,
        "downgraded": downgraded,
    }
    return match, dropped


def line(payload: dict[str, Any]) -> bytes:
    return (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")


def log_event(**fields: Any) -> None:
    """Write one structured log line. Callers pass counts and status only."""
    log.info(json.dumps({"severity": fields.pop("severity", "INFO"), **fields}))


def _usage_fields(message: Any) -> dict[str, Any]:
    usage = getattr(message, "usage", None)
    if usage is None:
        return {}
    iterations = getattr(usage, "iterations", None) or []
    return {
        "input_tokens": getattr(usage, "input_tokens", None),
        "output_tokens": getattr(usage, "output_tokens", None),
        "cache_read_input_tokens": getattr(usage, "cache_read_input_tokens", None),
        "cache_creation_input_tokens": getattr(usage, "cache_creation_input_tokens", None),
        "fallback_used": any(getattr(i, "type", None) == "fallback_message" for i in iterations),
        "served_by": getattr(message, "model", None),
    }


def _error_reply(exc: Exception) -> tuple[str, str, int | None]:
    """Map an SDK error to (code, visitor message, status). Most specific first."""
    if isinstance(exc, anthropic.RateLimitError):
        return "busy", BUSY, exc.status_code
    if isinstance(exc, (anthropic.AuthenticationError, anthropic.PermissionDeniedError)):
        return "unavailable", UNAVAILABLE, exc.status_code
    if isinstance(exc, anthropic.BadRequestError):
        return "unavailable", UNAVAILABLE, exc.status_code
    if isinstance(exc, anthropic.APIStatusError):
        # 5xx, 529 overloaded, and error events that arrive mid-stream (200).
        if exc.status_code >= 500 or exc.status_code == 200:
            return "busy", BUSY, exc.status_code
        return "unavailable", UNAVAILABLE, exc.status_code
    if isinstance(exc, anthropic.APIConnectionError):  # includes timeouts
        return "unreachable", UNREACHABLE, None
    return "unavailable", UNAVAILABLE, None


async def run_match(
    client: Any,
    system: list[dict[str, Any]],
    question: str,
    settings: Settings,
    catalog: Catalog,
) -> AsyncIterator[bytes]:
    """Yield NDJSON lines: a status line while the model works, then one of
    {"type": "match", ...}, {"type": "refusal"} or {"type": "error", ...}.

    The call streams only so a long think never meets an HTTP timeout and the
    connection stays busy; the page waits for the one result line.
    """
    started = time.monotonic()
    fields: dict[str, Any] = {"event": "match", "chars": len(question)}
    status = "cancelled"  # stays so if the visitor disconnects
    try:
        yield line({"type": "status", "status": "matching"})
        async with client.beta.messages.stream(
            model=MODEL,
            max_tokens=settings.max_output_tokens,
            system=system,
            messages=[{"role": "user", "content": question}],
            thinking={"type": "adaptive"},
            output_config={
                "effort": settings.effort,
                "format": {"type": "json_schema", "schema": SCHEMA},
            },
            # A safety classifier can decline a benign question. "default"
            # re-runs a declined request on the model Anthropic recommends
            # for that kind of refusal, inside the same call.
            betas=[FALLBACK_BETA],
            fallbacks="default",
        ) as stream:
            final = await stream.get_final_message()

        fields.update(_usage_fields(final))
        reason = final.stop_reason
        fields["stop_reason"] = reason
        if reason == "refusal":
            details = getattr(final, "stop_details", None)
            fields["refusal_category"] = getattr(details, "category", None)
            status = "refusal"
            yield line({"type": "refusal"})
            return
        text = "".join(
            getattr(block, "text", "")
            for block in getattr(final, "content", None) or []
            if getattr(block, "type", None) == "text"
        )
        raw = read_json(text) if reason in ("end_turn", "stop_sequence") else None
        if raw is None:
            # Cut off, an unexpected stop, or text that is not a match.
            status = "error"
            fields["severity"] = "WARNING"
            yield line({"type": "error", "code": "unavailable", "message": UNAVAILABLE})
            return
        match, dropped = check_match(raw, catalog)
        fields.update(
            kind=match["kind"],
            stories=len(match["stories"]),
            entry_points=len(match["entry_points"]),
            dropped=dropped,
            downgraded=match["downgraded"],
        )
        status = "ok"
        yield line({"type": "match", **match})
    except Exception as exc:  # noqa: BLE001 - every failure gets a plain reply
        code, message, upstream = _error_reply(exc)
        status = "error"
        fields.update(error=type(exc).__name__, upstream_status=upstream, severity="WARNING")
        yield line({"type": "error", "code": code, "message": message})
    finally:
        fields["status"] = status
        fields["ms"] = round((time.monotonic() - started) * 1000)
        log_event(**fields)
