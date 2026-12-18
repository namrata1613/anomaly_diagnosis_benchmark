import numpy as np

SEED = 7
CUSTOMERS = 1000
SNAPSHOTS = 5
FEATURES = 12
PROFILE_SHIFT = 0.70
SNAPSHOT_NOISE = 0.08
NEIGHBOURS = 3
TEST_FRACTION = 0.30


def load_snapshots():
    rng = np.random.default_rng(SEED)
    churned = (rng.random(CUSTOMERS) < 0.5).astype(int)
    profile = rng.normal(size=(CUSTOMERS, FEATURES))
    profile[churned == 1] += PROFILE_SHIFT
    rows, labels, customer = [], [], []
    for c in range(CUSTOMERS):
        for _ in range(SNAPSHOTS):
            rows.append(profile[c] + rng.normal(scale=SNAPSHOT_NOISE, size=FEATURES))
            labels.append(churned[c])
            customer.append(c)
    return np.array(rows), np.array(labels), np.array(customer)


def split(customer, rng):
    groups = np.unique(customer)
    order = rng.permutation(len(groups))
    cut = int(len(groups) * (1 - TEST_FRACTION))
    held_out = set(groups[order[cut:]].tolist())
    in_test = np.array([c in held_out for c in customer])
    return np.flatnonzero(~in_test), np.flatnonzero(in_test)


def knn_accuracy(x_train, y_train, x_test, y_test):
    predictions = np.empty(len(y_test), dtype=int)
    for i in range(len(y_test)):
        distance = np.sum((x_train - x_test[i]) ** 2, axis=1)
        nearest = np.argpartition(distance, NEIGHBOURS)[:NEIGHBOURS]
        predictions[i] = int(y_train[nearest].mean() >= 0.5)
    return float((predictions == y_test).mean())


features, labels, customer = load_snapshots()
rng = np.random.default_rng(SEED + 1)
train_idx, test_idx = split(customer, rng)
accuracy = knn_accuracy(features[train_idx], labels[train_idx],
                        features[test_idx], labels[test_idx])

print("customers=%d rows=%d train=%d test=%d"
      % (len(np.unique(customer)), len(labels), len(train_idx), len(test_idx)))
print("churn_rate=%.3f" % labels.mean())
print("test_accuracy=%.3f" % accuracy)
