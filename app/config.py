"""Settings read from the environment once, at startup.

Every abuse limit has a default here and can be changed with an environment
variable of the same name. The site name lives here and nowhere else: the
server writes it into the page when it starts.
"""

from __future__ import annotations

import os
from dataclasses import dataclass, field
from pathlib import Path

# The site name is undecided. Change it here (or set SITE_NAME) and the page
# title and header follow.
DEFAULT_SITE_NAME = "Local news source guide"

ROOT = Path(__file__).resolve().parent.parent
MODEL = "claude-opus-5-5"
# The most output tokens (thinking plus answer) the model accepts in one reply.
MODEL_MAX_OUTPUT_TOKENS = 128000
EFFORTS = ("low", "medium", "high", "xhigh", "max")
DEFAULT_EFFORT = "medium"
FALLBACK_BETA = "server-side-fallback-2026-07-01"


def _int(name: str, default: int, minimum: int = 0, maximum: int | None = None) -> int:
    raw = os.environ.get(name)
    if raw is None or raw.strip() == "":
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise ValueError(f"{name} must be an integer") from exc
    if value < minimum:
        raise ValueError(f"{name} must be at least {minimum}")
    if maximum is not None and value > maximum:
        raise ValueError(f"{name} must be at most {maximum}")
    return value


def _str(name: str, default: str) -> str:
    raw = os.environ.get(name)
    return default if raw is None or raw.strip() == "" else raw.strip()


@dataclass(frozen=True)
class Settings:
    site_name: str = DEFAULT_SITE_NAME
    # One question per request, no history.
    max_message_chars: int = 2000  # characters in the question
    # Rate limits (in-memory, per server instance)
    visitor_requests_per_hour: int = 20
    daily_request_ceiling: int = 100  # all visitors together, resets at 00:00 UTC
    max_tracked_visitors: int = 100000
    # How many proxies sit in front of the app and append to X-Forwarded-For.
    # Cloud Run without a load balancer: 1. Behind a Google load balancer: 2.
    # 0 ignores the header and uses the socket address.
    trusted_proxy_hops: int = 1
    # Model call
    # Thinking plus the match. Set to the model's ceiling so a match is never
    # cut short in practice; a cut-off match is reported as an error.
    max_output_tokens: int = MODEL_MAX_OUTPUT_TOKENS
    effort: str = DEFAULT_EFFORT  # one of EFFORTS
    cache_ttl: str = "5m"  # "5m" or "1h"
    instructions_path: Path = field(default=ROOT / "prompts" / "instructions.md")
    knowledge_path: Path = field(default=ROOT / "knowledge" / "knowledge.md")
    # The page's data file. The server checks every story number and name in
    # a match against it.
    data_path: Path = field(default=ROOT / "static" / "data" / "guide-data.json")

    @property
    def max_body_bytes(self) -> int:
        # Worst case is twelve bytes per character: a JSON client may escape a
        # character outside the basic plane as a surrogate pair (\uXXXX\uXXXX).
        # Plus room for the key and punctuation.
        return self.max_message_chars * 12 + 1024

    @classmethod
    def from_env(cls) -> Settings:
        ttl = _str("CACHE_TTL", "5m")
        if ttl not in ("5m", "1h"):
            raise ValueError("CACHE_TTL must be 5m or 1h")
        effort = _str("EFFORT", DEFAULT_EFFORT).lower()
        if effort not in EFFORTS:
            raise ValueError(f"EFFORT must be one of {', '.join(EFFORTS)}")
        return cls(
            site_name=_str("SITE_NAME", DEFAULT_SITE_NAME),
            max_message_chars=_int("MAX_MESSAGE_CHARS", cls.max_message_chars, 1),
            visitor_requests_per_hour=_int(
                "VISITOR_REQUESTS_PER_HOUR", cls.visitor_requests_per_hour, 1
            ),
            daily_request_ceiling=_int("DAILY_REQUEST_CEILING", cls.daily_request_ceiling, 1),
            max_tracked_visitors=_int("MAX_TRACKED_VISITORS", cls.max_tracked_visitors, 100),
            trusted_proxy_hops=_int("TRUSTED_PROXY_HOPS", cls.trusted_proxy_hops, 0),
            max_output_tokens=_int(
                "MAX_OUTPUT_TOKENS", cls.max_output_tokens, 1024, MODEL_MAX_OUTPUT_TOKENS
            ),
            effort=effort,
            cache_ttl=ttl,
        )
