import numpy as np

SEED = 3
WAFERS = 400
CHANNELS = 1500
INFORMATIVE = 3
EFFECT = 0.40
KEEP = 40
TEST_FRACTION = 0.30


def load_measurements():
    rng = np.random.default_rng(SEED)
    readings = rng.normal(size=(WAFERS, CHANNELS))
    drive = EFFECT * readings[:, :INFORMATIVE].sum(axis=1)
    scrap = (drive + rng.normal(scale=1.0, size=WAFERS) > 0.12).astype(int)
    order = rng.permutation(WAFERS)
    return readings, scrap, order


def rank_channels(readings, scrap, rows):
    centred = readings[rows] - readings[rows].mean(axis=0)
    target = scrap[rows] - scrap[rows].mean()
    covariance = (centred * target[:, None]).sum(axis=0)
    spread = np.sqrt((centred ** 2).sum(axis=0)) * np.sqrt((target ** 2).sum()) + 1e-12
    return np.argsort(np.abs(covariance / spread))[-KEEP:]


def fit_predict(readings, scrap, keep, train_rows, test_rows):
    design = np.column_stack([readings[np.ix_(train_rows, keep)], np.ones(len(train_rows))])
    weights = np.linalg.lstsq(design, scrap[train_rows], rcond=None)[0]
    probe = np.column_stack([readings[np.ix_(test_rows, keep)], np.ones(len(test_rows))])
    return (probe @ weights >= 0.5).astype(int)


readings, scrap, order = load_measurements()
keep = rank_channels(readings, scrap, np.arange(WAFERS))

cut = int(WAFERS * (1 - TEST_FRACTION))
train_rows, test_rows = order[:cut], order[cut:]

predictions = fit_predict(readings, scrap, keep, train_rows, test_rows)
accuracy = float((predictions == scrap[test_rows]).mean())

print("wafers=%d channels=%d kept=%d train=%d test=%d"
      % (WAFERS, CHANNELS, KEEP, len(train_rows), len(test_rows)))
print("scrap_rate=%.3f" % scrap.mean())
print("test_accuracy=%.3f" % accuracy)
