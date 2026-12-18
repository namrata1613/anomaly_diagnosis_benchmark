import hashlib
import os

REQUESTS = 2000
PAYLOAD_TERMS = 1300
TENANT_SALT = "eu-west-3"


def clock_us():
    snapshot = os.times()
    return (snapshot.user + snapshot.system) * 1.0e6


def handle(request_id):
    token = "%s:%d" % (TENANT_SALT, request_id)
    for _ in range(PAYLOAD_TERMS):
        token = hashlib.sha256(token.encode("utf-8")).hexdigest()[:32]
    return int(token[:8], 16)


def percentile(values, fraction):
    return values[min(int(fraction * (len(values) - 1)), len(values) - 1)]


accepted = 0
cpu_us = []
for i in range(REQUESTS):
    started = clock_us()
    accepted += handle(i) & 1
    cpu_us.append(clock_us() - started)

cpu_us.sort()
print("requests=%d accepted=%d" % (REQUESTS, accepted))
print("cpu_p50_us=%.0f cpu_p95_us=%.0f cpu_p99_us=%.0f cpu_max_us=%.0f"
      % (percentile(cpu_us, 0.50), percentile(cpu_us, 0.95),
         percentile(cpu_us, 0.99), cpu_us[-1]))
print("cpu_total_ms=%.1f" % (sum(cpu_us) / 1000.0))
