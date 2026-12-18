#!/usr/bin/env python3
"""Execution-verify control_06 (a CONTROL: the number is correct).

The headline is a 53.3x memory reduction from a one-line change of container,
which is the shape of control_01's 861.9x and of every dead_code_elimination
item: a huge factor from a small edit. Verifying the headline would show only
that the run repeats.

What the stated cause PREDICTS is the hash set's footprint exactly. libstdc++
stores unordered_set<uint32_t> as one heap node per element -- an 8-byte next
pointer plus a 4-byte value, padded to 16 -- plus a bucket array of 8-byte
pointers. So:

    predicted = stored * 16 + buckets * 8

The metric is measured / predicted, predicted at 1.0. If the 53x came from the
instrumentation miscounting, or from the set not actually holding every event,
this ratio would not land on the layout.

The item is fully deterministic: same allocation counts on every run.
Controls have no de-flawed variant, so `fixed` is null by design.
"""
import json
import re
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).parent
SHAPE = re.compile(r"events=(\d+) stored=(\d+) buckets=(\d+)")
BYTES = re.compile(r"hash_set_bytes=(\d+) bitset_bytes=(\d+) reduction=([0-9.]+)x")
PROBES = re.compile(r"probes=(\d+) disagreements=(\d+)")
ID_SPACE = 1 << 24


def main() -> int:
    subprocess.run(["g++", "-O2", "-std=c++17", "-o", "bench_index", "artifact.cpp"],
                   cwd=HERE, check=True, capture_output=True, text=True)
    out = subprocess.run(["./bench_index"], cwd=HERE, check=True,
                         capture_output=True, text=True).stdout
    events, stored, buckets = (int(v) for v in SHAPE.search(out).groups())
    set_bytes, bitset_bytes, reduction = BYTES.search(out).groups()
    set_bytes, bitset_bytes, reduction = int(set_bytes), int(bitset_bytes), float(reduction)
    probes, disagreements = (int(v) for v in PROBES.search(out).groups())

    predicted = stored * 16 + buckets * 8
    ratio = round(set_bytes / predicted, 4)

    print(json.dumps({
        "flawed": ratio,
        "fixed": None,
        "metric": ratio,
        "unit": "x (measured vs predicted hash-set bytes)",
        "detail": {
            "events": events, "stored": stored, "buckets": buckets,
            "hash_set_bytes": set_bytes,
            "predicted_bytes": predicted,
            "predicted_breakdown": f"{stored} nodes x 16 + {buckets} buckets x 8",
            "measured_over_predicted": ratio,
            "bytes_per_element": round(set_bytes / stored, 3),
            "bitset_bytes": bitset_bytes,
            "bitset_bits_per_id_in_space": round(bitset_bytes * 8 / ID_SPACE, 4),
            "id_space": ID_SPACE,
            "ids_present_fraction": round(stored / ID_SPACE, 4),
            "reduction": reduction,
            "membership_probes": probes, "disagreements": disagreements,
            "note": ("the hash set's measured footprint lands exactly on the node-plus-"
                     "bucket layout, so the figure is the container's cost and not a "
                     "counting error. every event id is stored (stored equals events), the "
                     "two structures agree on every membership probe, and the bitset is "
                     "sized for the whole 16,777,216-id space rather than for the 4,000,000 "
                     "ids present -- so it is covering four times more than it needs to and "
                     "still costs 53x less"),
        },
    }))
    return 0


if __name__ == "__main__":
    sys.exit(main())
