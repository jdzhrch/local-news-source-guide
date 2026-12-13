"""In-memory request limits.

These counters live in one server process. They reset when the process
restarts, and each Cloud Run instance keeps its own. The hard spending cap is
the one set in the Anthropic Console; these limits only slow down abuse.
"""

from __future__ import annotations

import ipaddress
import time
from collections import OrderedDict
from collections.abc import Callable
from datetime import UTC, datetime

from starlette.requests import Request


def visitor_key(request: Request, trusted_proxy_hops: int) -> str:
    """Return a key for the visitor: the client IP, with IPv6 cut to its /64.

    Proxies append the address they saw to X-Forwarded-For, so only the last
    `trusted_proxy_hops` entries were written by infrastructure we trust.
    Entries further left come from the client and can be forged.
    """
    raw = ""
    if trusted_proxy_hops > 0:
        header = request.headers.get("x-forwarded-for", "")
        hops = [part.strip() for part in header.split(",") if part.strip()]
        if len(hops) >= trusted_proxy_hops:
            raw = hops[-trusted_proxy_hops]
    if not raw and request.client is not None:
        raw = request.client.host
    try:
        address = ipaddress.ip_address(raw)
    except ValueError:
        return "unknown"
    if address.version == 6:
        if address.ipv4_mapped is not None:
            return str(address.ipv4_mapped)
        return str(ipaddress.ip_network(f"{address}/64", strict=False))
    return str(address)


class Limiter:
    """Per-visitor hourly limit plus one daily ceiling for everyone.

    Each visitor gets a one-hour window that starts with their first request.
    The visitor table has a fixed maximum size so that many addresses cannot
    use up memory; when it is full, the visitor seen longest ago is dropped.
    """

    WINDOW_SECONDS = 3600

    def __init__(
        self,
        per_visitor_per_hour: int,
        daily_ceiling: int,
        max_visitors: int,
        clock: Callable[[], float] = time.monotonic,
        today: Callable[[], str] = lambda: datetime.now(UTC).date().isoformat(),
    ) -> None:
        self.per_visitor = per_visitor_per_hour
        self.daily_ceiling = daily_ceiling
        self.max_visitors = max_visitors
        self._clock = clock
        self._today = today
        self._visitors: OrderedDict[str, tuple[float, int]] = OrderedDict()
        self._day = today()
        self._day_count = 0

    def check(self, key: str) -> str | None:
        """Count one request. Return None if allowed, else the limit hit.

        Check and count happen with no await in between, so concurrent
        requests on the event loop cannot both slip past a limit.
        """
        now = self._clock()
        day = self._today()
        if day != self._day:
            self._day, self._day_count = day, 0
        if self._day_count >= self.daily_ceiling:
            return "daily"

        start, count = self._visitors.get(key, (now, 0))
        if now - start >= self.WINDOW_SECONDS:
            start, count = now, 0
        if count >= self.per_visitor:
            self._visitors.move_to_end(key)
            return "visitor"

        self._visitors[key] = (start, count + 1)
        self._visitors.move_to_end(key)
        self._day_count += 1
        self._evict()
        return None

    def _evict(self) -> None:
        # The table is ordered by last request, so the front holds the
        # visitors seen longest ago. One pop per new visitor keeps this O(1);
        # a full scan here would let a flood of addresses burn CPU.
        while len(self._visitors) > self.max_visitors:
            self._visitors.popitem(last=False)

    @property
    def tracked_visitors(self) -> int:
        return len(self._visitors)

    @property
    def requests_today(self) -> int:
        return self._day_count
