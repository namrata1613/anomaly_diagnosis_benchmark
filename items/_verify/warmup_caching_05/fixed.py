import time

SAMPLE_COUNT = 400000


def tail_latency(samples, quantile):
    import numpy as np
    arr = np.asarray(samples, dtype=np.float64)
    return float(np.percentile(arr, quantile)), float(arr.mean())


samples = [((i * 7919) % 100000) / 1000.0 for i in range(SAMPLE_COUNT)]

tail_latency(samples[:8], 50.0)

start = time.perf_counter()
p95, mean95 = tail_latency(samples, 95.0)
p95_ms = (time.perf_counter() - start) * 1000.0

start = time.perf_counter()
p99, mean99 = tail_latency(samples, 99.0)
p99_ms = (time.perf_counter() - start) * 1000.0

print("p95_call=%.1f ms p99_call=%.1f ms speedup=%.2fx q=%.3f/%.3f mean=%.4f"
      % (p95_ms, p99_ms, p95_ms / p99_ms, p95, p99, mean95 + mean99))
