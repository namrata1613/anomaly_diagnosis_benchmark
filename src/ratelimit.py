"""Per-provider rate limiting, a persisted daily ledger, and backoff.

Free-tier runs span days, so the daily cap CANNOT live in memory: a resume on the next
morning must start from zero, and a resume the same afternoon must not. The ledger is
keyed by date and written atomically, so an interrupted run does not corrupt it.
"""
from __future__ import annotations

import json
import os
import random
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from src.providers.base import Usage

LEDGER_VERSION = "1.0.0"


class TokenBucket:
    """Simple requests-per-minute gate. `acquire` blocks until a slot frees."""

    def __init__(self, rpm: int, clock=time.monotonic, sleep=time.sleep):
        self.rpm = max(1, int(rpm))
        self._interval = 60.0 / self.rpm
        self._clock, self._sleep = clock, sleep
        self._lock = threading.Lock()
        self._next_at = 0.0

    def acquire(self) -> float:
        with self._lock:
            now = self._clock()
            wait = max(0.0, self._next_at - now)
            self._next_at = max(now, self._next_at) + self._interval
        if wait:
            self._sleep(wait)
        return wait


class UsageLedger:
    """Call counts and token usage per provider per DATE, persisted."""

    def __init__(self, path: str | Path):
        self.path = Path(path)
        self._lock = threading.Lock()
        self._data: dict[str, Any] = {"schema_version": LEDGER_VERSION, "by_date": {}}
        if self.path.is_file():
            try:
                loaded = json.loads(self.path.read_text(encoding="utf-8"))
                if isinstance(loaded, dict) and "by_date" in loaded:
                    self._data = loaded
            except json.JSONDecodeError:
                pass  # a corrupt ledger must not block a run; it is accounting

    @staticmethod
    def _today() -> str:
        """UTC, because that is the clock the PROVIDERS meter on.

        Using the local date here was a real defect: for a user at UTC+5:30 the
        window from local midnight to 05:30 is still the provider's previous day,
        so the ledger reported a fresh daily budget while every call was rejected
        against an allowance that had already been spent. 66 requests were burned
        that way before this was found. The ledger is only useful if its day
        boundary is the same boundary the quota resets on."""
        return datetime.now(timezone.utc).date().isoformat()

    def _bucket(self, day: str, provider: str) -> dict[str, Any]:
        return (self._data.setdefault("by_date", {})
                .setdefault(day, {})
                .setdefault(provider, {"requests": 0, "failures": 0, "prompt_tokens": 0,
                                       "completion_tokens": 0, "reasoning_tokens": 0,
                                       "total_tokens": 0, "cost_units": 0.0,
                                       "models": {}}))

    def requests_today(self, provider: str) -> int:
        with self._lock:
            return self._bucket(self._today(), provider)["requests"]

    def cost_units_today(self, provider: str) -> float:
        with self._lock:
            return float(self._bucket(self._today(), provider).get("cost_units", 0.0))

    def record(self, provider: str, model_key: str, usage: Usage, ok: bool) -> None:
        with self._lock:
            b = self._bucket(self._today(), provider)
            b["requests"] += 1
            if not ok:
                b["failures"] += 1
            for field_name, value in usage.as_dict().items():
                b[field_name] = b.get(field_name, 0) + value
            m = b["models"].setdefault(model_key, {"requests": 0, "failures": 0,
                                                   "total_tokens": 0})
            m["requests"] += 1
            if not ok:
                m["failures"] += 1
            m["total_tokens"] += usage.total_tokens
            self._flush_locked()

    def _flush_locked(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(self.path.suffix + ".tmp")
        tmp.write_text(json.dumps(self._data, indent=2, sort_keys=True) + "\n",
                       encoding="utf-8")
        os.replace(tmp, self.path)   # atomic; an interrupt cannot leave a half file

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return json.loads(json.dumps(self._data))


class DailyQuotaExceeded(RuntimeError):
    pass


def backoff_delays(attempts: int, base: float = 1.0, cap: float = 60.0,
                   rng: random.Random | None = None):
    """Exponential backoff with FULL jitter.

    Full jitter rather than equal jitter: with several workers retrying after the same
    429, equal jitter leaves them clustered and they collide again.
    """
    r = rng or random
    for attempt in range(attempts):
        yield r.uniform(0.0, min(cap, base * (2 ** attempt)))
