import numpy as np

SEED = 9
UNITS = 3000
SIGNALS = 6
FAILURE_RATE = 0.10
JITTER = 0.03
NEIGHBOURS = 3
SEPARATION = 0.50
TEST_FRACTION = 0.30


def load_fleet():
    rng = np.random.default_rng(SEED)
    failed = (rng.random(UNITS) < FAILURE_RATE).astype(int)
    telemetry = rng.normal(size=(UNITS, SIGNALS))
    telemetry[failed == 1] += SEPARATION
    return telemetry, failed


def balance(telemetry, failed, rows, rng):
    positives = rows[failed[rows] == 1]
    negatives = rows[failed[rows] == 0]
    repeats = len(negatives) // len(positives) - 1
    source = np.repeat(positives, repeats)
    extra = telemetry[source] + rng.normal(scale=JITTER, size=(len(source), SIGNALS))
    return np.vstack([telemetry[rows], extra]), np.concatenate([failed[rows], failed[source]])


def neighbour_vote(train_x, train_y, test_x):
    votes = np.empty(len(test_x), dtype=int)
    for i in range(len(test_x)):
        distance = ((train_x - test_x[i]) ** 2).sum(axis=1)
        nearest = np.argpartition(distance, NEIGHBOURS)[:NEIGHBOURS]
        votes[i] = int(train_y[nearest].mean() >= 0.5)
    return votes


telemetry, failed = load_fleet()
rng = np.random.default_rng(SEED + 1)

pool_x, pool_y = balance(telemetry, failed, np.arange(UNITS), rng)
order = rng.permutation(len(pool_y))
cut = int(len(pool_y) * (1 - TEST_FRACTION))
train_x, train_y = pool_x[order[:cut]], pool_y[order[:cut]]
test_x, test_y = pool_x[order[cut:]], pool_y[order[cut:]]

votes = neighbour_vote(train_x, train_y, test_x)
recall = float((votes[test_y == 1] == 1).mean())
accuracy = float((votes == test_y).mean())

print("units=%d pool=%d train=%d test=%d" % (UNITS, len(pool_y), len(train_y), len(test_y)))
print("raw_failure_rate=%.3f balanced_rate=%.3f" % (failed.mean(), pool_y.mean()))
print("test_recall=%.4f test_accuracy=%.4f" % (recall, accuracy))
