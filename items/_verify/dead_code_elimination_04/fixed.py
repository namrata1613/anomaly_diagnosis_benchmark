import random
import time

SEED = 20260411
RECORDS = 1_500_000
SLOTS = 4096


def synth_events(n):
    rng = random.Random(SEED)
    return [(rng.randrange(1 << 20), rng.random()) for _ in range(n)]


def rollup(events):
    buckets = [0.0] * SLOTS
    for key, weight in events:
        buckets[(key * 0x9E3779B1) & (SLOTS - 1)] += weight
    return buckets


t0 = time.perf_counter()
events = synth_events(RECORDS)
gen_ms = (time.perf_counter() - t0) * 1e3

t0 = time.perf_counter()
peak = max(rollup(events))
roll_ms = (time.perf_counter() - t0) * 1e3
assert peak > 0.0

print("records=%d generate=%.1f ms rollup=%.4f ms %.1f Mrec/s"
      % (RECORDS, gen_ms, roll_ms, RECORDS / 1e6 / (roll_ms / 1e3)))
