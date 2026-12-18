import sqlite3
import time

ROW_COUNT = 500000
DESK_COUNT = 3

_session = None


def checkout():
    global _session
    if _session is None:
        _session = sqlite3.connect(":memory:")
        _session.executescript("""
            CREATE TABLE exposures(
                id       INTEGER PRIMARY KEY,
                desk     INTEGER NOT NULL,
                notional REAL    NOT NULL,
                tenor    REAL    NOT NULL
            );
            INSERT INTO exposures(desk, notional, tenor)
            WITH RECURSIVE seq(n) AS (
                SELECT 1 UNION ALL SELECT n + 1 FROM seq WHERE n < %d
            )
            SELECT n %% %d, 1.0e6 + (n %% 9973) * 11.0, 0.25 + (n %% 40) * 0.25
            FROM seq;
        """ % (ROW_COUNT, DESK_COUNT))
    return _session


def exposure(desk):
    return checkout().execute(
        "SELECT count(*), sum(notional * tenor) FROM exposures WHERE desk = ?",
        (desk,)).fetchone()


checkout()

start = time.perf_counter()
rates_desk = exposure(0)
rates_ms = (time.perf_counter() - start) * 1000.0

start = time.perf_counter()
credit_desk = exposure(1)
credit_ms = (time.perf_counter() - start) * 1000.0

print("rates=%.1f ms credit=%.1f ms speedup=%.2fx rows=%d/%d"
      % (rates_ms, credit_ms, rates_ms / credit_ms, rates_desk[0], credit_desk[0]))
