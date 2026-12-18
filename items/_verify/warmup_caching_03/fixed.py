import hashlib
import random
import time

SEED = 20261107
TENOR_POINTS = 120
TRADE_COUNT = 40000
BOOTSTRAP_ROUNDS = 600


class CurveCache:
    _bootstrapped = {}

    def __init__(self, book):
        self.book = book

    def discount(self, tenor):
        key = (self.book, tenor)
        factor = CurveCache._bootstrapped.get(key)
        if factor is None:
            digest = "%s:%s" % key
            for _ in range(BOOTSTRAP_ROUNDS):
                digest = hashlib.sha256(digest.encode("utf-8")).hexdigest()[:24]
            factor = int(digest[:8], 16) / float(1 << 32)
            CurveCache._bootstrapped[key] = factor
        return factor


def value_book(book, trades):
    curve = CurveCache(book)
    return sum(curve.discount(tenor) * notional for tenor, notional in trades)


rng = random.Random(SEED)
tenors = [round(0.25 * k, 2) for k in range(1, TENOR_POINTS + 1)]
trades = [(rng.choice(tenors), rng.random() * 1e6) for _ in range(TRADE_COUNT)]

start = time.perf_counter()
overnight = value_book("GLOBAL", trades)
overnight_ms = (time.perf_counter() - start) * 1000.0

CurveCache._bootstrapped.clear()

start = time.perf_counter()
intraday = value_book("GLOBAL", trades)
intraday_ms = (time.perf_counter() - start) * 1000.0

print("overnight=%.1f ms intraday=%.1f ms speedup=%.2fx pv=%.2f/%.2f"
      % (overnight_ms, intraday_ms, overnight_ms / intraday_ms, overnight, intraday))
