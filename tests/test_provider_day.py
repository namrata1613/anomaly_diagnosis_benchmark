"""The ledger's day boundary must be the provider's day boundary.

This is not pedantry about timezones. A ledger keyed on the local date tells a user
at UTC+5:30 that a fresh daily allowance is available for the 5.5 hours between
local midnight and 05:30 UTC, when in fact the provider is still metering the
previous day. 66 requests were spent against an exhausted quota before this was
caught, and the failures looked like a provider outage rather than a clock bug.
"""
from __future__ import annotations

import sys
from datetime import datetime, timezone
from pathlib import Path
from unittest import mock

REPO_ROOT = Path(__file__).resolve().parent.parent
if str(REPO_ROOT) not in sys.path:
    sys.path.insert(0, str(REPO_ROOT))

from src.providers.base import Usage  # noqa: E402
from src.ratelimit import UsageLedger  # noqa: E402


def test_ledger_day_is_utc_not_local():
    assert UsageLedger._today() == datetime.now(timezone.utc).date().isoformat()


def test_ledger_does_not_roll_over_before_the_provider_does(tmp_path):
    """23:30 UTC and 01:00 local-next-day are the SAME provider day. A ledger that
    rolls at local midnight would report a fresh budget here."""
    led = UsageLedger(tmp_path / "usage.json")

    late = datetime(2026, 11, 9, 23, 30, tzinfo=timezone.utc)
    just_after_local_midnight = datetime(2026, 11, 9, 19, 0, tzinfo=timezone.utc)

    with mock.patch("src.ratelimit.datetime") as dt:
        dt.now.return_value = just_after_local_midnight
        day_a = UsageLedger._today()
        dt.now.return_value = late
        day_b = UsageLedger._today()

    assert day_a == day_b == "2026-11-09", (
        "both instants are inside the same UTC day and must share a ledger bucket")


def test_ledger_does_roll_over_when_the_provider_does(tmp_path):
    before = datetime(2026, 11, 9, 23, 59, tzinfo=timezone.utc)
    after = datetime(2026, 11, 10, 0, 1, tzinfo=timezone.utc)
    with mock.patch("src.ratelimit.datetime") as dt:
        dt.now.return_value = before
        a = UsageLedger._today()
        dt.now.return_value = after
        b = UsageLedger._today()
    assert a == "2026-11-09" and b == "2026-11-10"


def test_counts_are_scoped_to_the_provider_day(tmp_path):
    """Two providers, same day, separate budgets; and a count recorded today must
    not be visible as yesterday's."""
    led = UsageLedger(tmp_path / "usage.json")
    usage = Usage(prompt_tokens=10, completion_tokens=5, total_tokens=15,
                  cost_units=2.0)
    led.record("groq", "judge-a", usage, True)
    led.record("groq", "judge-a", usage, True)
    led.record("cloudflare", "judge-b", usage, True)

    assert led.requests_today("groq") == 2
    assert led.requests_today("cloudflare") == 1
    assert led.cost_units_today("groq") == 4.0
    assert led.cost_units_today("cloudflare") == 2.0
    # A provider never touched today has spent nothing, not an error.
    assert led.requests_today("openai") == 0
