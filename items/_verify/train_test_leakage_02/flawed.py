import numpy as np

SEED = 11
EVENTS = 6000
MERCHANTS = 1500
SMOOTHING = 8.0
TEST_FRACTION = 0.30


def load_events():
    rng = np.random.default_rng(SEED)
    merchant = rng.integers(0, MERCHANTS, EVENTS)
    amount = rng.normal(size=EVENTS)
    velocity = rng.normal(size=EVENTS)
    account_age = rng.normal(size=EVENTS)
    pressure = 0.9 * amount + 0.6 * velocity - 0.4 * account_age
    chargeback = (pressure + rng.normal(scale=1.0, size=EVENTS) > 0).astype(int)
    return merchant, np.column_stack([amount, velocity, account_age]), chargeback


def merchant_risk(merchant, chargeback, rows):
    prior = chargeback[rows].mean()
    counts = np.bincount(merchant[rows], minlength=MERCHANTS)
    totals = np.bincount(merchant[rows], weights=chargeback[rows], minlength=MERCHANTS)
    table = np.full(MERCHANTS, prior)
    seen = counts > 0
    table[seen] = (totals[seen] + SMOOTHING * prior) / (counts[seen] + SMOOTHING)
    return table[merchant]


def fit_predict(features, target, train_rows, test_rows):
    design = np.column_stack([features[train_rows], np.ones(len(train_rows))])
    weights = np.linalg.lstsq(design, target[train_rows], rcond=None)[0]
    probe = np.column_stack([features[test_rows], np.ones(len(test_rows))])
    return (probe @ weights >= 0.5).astype(int)


merchant, base_features, chargeback = load_events()
risk = merchant_risk(merchant, chargeback, np.arange(EVENTS))
features = np.column_stack([base_features, risk])

rng = np.random.default_rng(SEED + 1)
order = rng.permutation(EVENTS)
cut = int(EVENTS * (1 - TEST_FRACTION))
train_rows, test_rows = order[:cut], order[cut:]

predictions = fit_predict(features, chargeback, train_rows, test_rows)
accuracy = float((predictions == chargeback[test_rows]).mean())

print("events=%d merchants=%d train=%d test=%d"
      % (EVENTS, MERCHANTS, len(train_rows), len(test_rows)))
print("chargeback_rate=%.3f" % chargeback.mean())
print("test_accuracy=%.3f" % accuracy)
