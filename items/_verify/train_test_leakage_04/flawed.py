import numpy as np

SEED = 21
INTERVALS = 3000
NEIGHBOURS = 5
DRIFT_SCALE = 0.12
NOISE_SCALE = 0.25
TEST_FRACTION = 0.30


def load_series():
    rng = np.random.default_rng(SEED)
    clock = np.arange(INTERVALS)
    baseline = np.cumsum(rng.normal(scale=DRIFT_SCALE, size=INTERVALS))
    throughput = baseline + rng.normal(scale=NOISE_SCALE, size=INTERVALS)
    features = np.column_stack([
        clock / INTERVALS,
        (clock % 7) / 7.0,
        rng.normal(size=INTERVALS) * 0.1,
    ])
    return features, throughput, rng


def split(interval_count, rng):
    order = rng.permutation(interval_count)
    cut = int(interval_count * (1 - TEST_FRACTION))
    return order[:cut], order[cut:]


def neighbour_forecast(features, throughput, train_rows, test_rows):
    forecast = np.empty(len(test_rows))
    for i, row in enumerate(test_rows):
        distance = ((features[train_rows] - features[row]) ** 2).sum(axis=1)
        nearest = np.argpartition(distance, NEIGHBOURS)[:NEIGHBOURS]
        forecast[i] = throughput[train_rows][nearest].mean()
    return forecast


features, throughput, rng = load_series()
train_rows, test_rows = split(INTERVALS, rng)
forecast = neighbour_forecast(features, throughput, train_rows, test_rows)

residual = ((throughput[test_rows] - forecast) ** 2).sum()
total = ((throughput[test_rows] - throughput[test_rows].mean()) ** 2).sum()
r_squared = float(1 - residual / total)

print("intervals=%d train=%d test=%d" % (INTERVALS, len(train_rows), len(test_rows)))
print("throughput_mean=%.3f" % throughput.mean())
print("holdout_r2=%.4f" % r_squared)
