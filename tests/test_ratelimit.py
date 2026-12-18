"""Rate limiting, the persisted daily ledger, and backoff."""
import json

from src.providers.base import Usage
from src.ratelimit import TokenBucket, UsageLedger, backoff_delays


def test_token_bucket_paces_to_the_configured_rpm():
    slept, now = [], [0.0]

    def sleep(s):
        slept.append(s); now[0] += s

    b = TokenBucket(60, clock=lambda: now[0], sleep=sleep)   # one per second
    waits = [b.acquire() for _ in range(4)]
    assert waits[0] == 0                       # first call is free
    assert all(abs(w - 1.0) < 1e-9 for w in waits[1:])
    assert len(slept) == 3                     # it only sleeps when it has to
    assert abs(now[0] - 3.0) < 1e-9            # 4 calls at 60rpm span 3 seconds


def test_ledger_persists_across_instances(tmp_path):
    """Free-tier runs span days, so a daily cap cannot live in memory: a resume the same
    afternoon must see today's calls."""
    p = tmp_path / "usage.json"
    a = UsageLedger(p)
    a.record("groq", "m1", Usage(10, 20, 0, 30), ok=True)
    a.record("groq", "m1", Usage(10, 20, 0, 30), ok=False)
    assert a.requests_today("groq") == 2

    b = UsageLedger(p)                          # fresh process
    assert b.requests_today("groq") == 2
    b.record("groq", "m1", Usage(1, 1, 0, 2), ok=True)
    assert b.requests_today("groq") == 3

    data = json.loads(p.read_text())
    day = next(iter(data["by_date"]))
    assert data["by_date"][day]["groq"]["failures"] == 1
    assert data["by_date"][day]["groq"]["total_tokens"] == 62
    assert data["by_date"][day]["groq"]["models"]["m1"]["requests"] == 3


def test_ledger_separates_providers_and_survives_corruption(tmp_path):
    p = tmp_path / "usage.json"
    p.write_text("{ not json", encoding="utf-8")
    led = UsageLedger(p)                        # must not raise: this is accounting
    assert led.requests_today("groq") == 0
    led.record("groq", "m", Usage(1, 1, 0, 2), ok=True)
    led.record("cloudflare", "m", Usage(1, 1, 0, 2), ok=True)
    assert led.requests_today("groq") == 1 and led.requests_today("cloudflare") == 1


def test_backoff_is_bounded_and_fully_jittered():
    import random
    delays = list(backoff_delays(8, base=1.0, cap=30.0, rng=random.Random(0)))
    assert len(delays) == 8
    assert all(0.0 <= d <= 30.0 for d in delays)
    # full jitter, not equal jitter: several workers retrying one 429 must not re-collide
    assert len(set(round(d, 6) for d in delays)) > 1
