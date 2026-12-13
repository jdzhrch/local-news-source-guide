from __future__ import annotations

from types import SimpleNamespace as NS

import pytest

from app.limits import Limiter, visitor_key


class Clock:
    def __init__(self) -> None:
        self.now = 1000.0
        self.day = "2026-12-12"

    def __call__(self) -> float:
        return self.now


def limiter(clock: Clock, per_visitor=3, daily=100, max_visitors=1000) -> Limiter:
    return Limiter(per_visitor, daily, max_visitors, clock=clock, today=lambda: clock.day)


def test_visitor_limit_and_window_reset():
    clock = Clock()
    lim = limiter(clock)
    assert [lim.check("a") for _ in range(3)] == [None, None, None]
    assert lim.check("a") == "visitor"
    assert lim.check("b") is None  # other visitors are not affected
    clock.now += 3599
    assert lim.check("a") == "visitor"
    clock.now += 1
    assert lim.check("a") is None


def test_refused_requests_do_not_count_toward_daily_total():
    clock = Clock()
    lim = limiter(clock, per_visitor=1)
    lim.check("a")
    for _ in range(10):
        assert lim.check("a") == "visitor"
    assert lim.requests_today == 1


def test_daily_ceiling_covers_everyone_and_resets_next_day():
    clock = Clock()
    lim = limiter(clock, per_visitor=10, daily=5)
    for i in range(5):
        assert lim.check(f"v{i}") is None
    assert lim.check("fresh-visitor") == "daily"
    clock.day = "2026-12-13"
    assert lim.check("fresh-visitor") is None


def test_visitor_table_stays_bounded_under_a_flood_of_addresses():
    clock = Clock()
    lim = limiter(clock, max_visitors=100, daily=10**9)
    for i in range(50_000):
        lim.check(f"addr-{i}")
    assert lim.tracked_visitors == 100


def test_a_visitor_at_the_limit_is_not_evicted_by_their_own_retries():
    clock = Clock()
    lim = limiter(clock, per_visitor=1, max_visitors=100, daily=10**9)
    lim.check("abuser")
    for i in range(99):
        lim.check(f"other-{i}")
    assert lim.check("abuser") == "visitor"  # moves to the back of the table
    lim.check("one-more")  # evicts the oldest other visitor, not the abuser
    assert lim.check("abuser") == "visitor"


def request(xff: str | None = None, peer: str | None = "10.0.0.1"):
    headers = {"x-forwarded-for": xff} if xff is not None else {}
    return NS(headers=headers, client=NS(host=peer) if peer else None)


@pytest.mark.parametrize(
    ("xff", "hops", "expected"),
    [
        ("198.51.100.9", 1, "198.51.100.9"),
        ("6.6.6.6, 198.51.100.9", 1, "198.51.100.9"),  # forged left entry ignored
        ("1.1.1.1, 2.2.2.2, 198.51.100.9", 1, "198.51.100.9"),
        ("198.51.100.9, 35.191.0.1", 2, "198.51.100.9"),  # behind a load balancer
        ("198.51.100.9", 0, "10.0.0.1"),  # header not trusted
        (None, 1, "10.0.0.1"),
        ("not-an-ip", 1, "unknown"),
        ("2001:db8:1:2:aaaa::1", 1, "2001:db8:1:2::/64"),
        ("::ffff:198.51.100.9", 1, "198.51.100.9"),
    ],
)
def test_visitor_key(xff, hops, expected):
    assert visitor_key(request(xff), hops) == expected


def test_ipv6_addresses_in_one_slash64_share_a_key():
    a = visitor_key(request("2001:db8:1:2::1"), 1)
    b = visitor_key(request("2001:db8:1:2:ffff:ffff:ffff:ffff"), 1)
    c = visitor_key(request("2001:db8:1:3::1"), 1)
    assert a == b != c
