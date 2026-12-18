CREATE TABLE fills (
    trade_id INTEGER PRIMARY KEY,
    book     TEXT    NOT NULL,
    notional REAL    NOT NULL,
    tenor    REAL    NOT NULL,
    spread   REAL    NOT NULL
);

INSERT INTO fills (book, notional, tenor, spread)
WITH RECURSIVE seq(n) AS (
    SELECT 1 UNION ALL SELECT n + 1 FROM seq WHERE n < 500000
)
SELECT 'BOOK_' || (n % 17),
       1.0e6 + (n % 9973) * 11.0,
       0.25 + (n % 40) * 0.25,
       0.0001 + (n % 313) * 1.0e-6
FROM seq;

CREATE INDEX fills_by_book ON fills (book);

SELECT count(risk_weight) FROM (
    SELECT trade_id,
           (notional * spread * tenor) / (1.0 + abs(tenor - 5.0))
         + (notional * spread * tenor) / (1.0 + abs(tenor - 10.0))
         + (notional * spread * tenor) / (1.0 + abs(tenor - 15.0))
         + (notional * spread * tenor) / (1.0 + abs(tenor - 20.0))
         + (notional * spread * tenor) / (1.0 + abs(tenor - 25.0))
         + (notional * spread * tenor) / (1.0 + abs(tenor - 30.0))
         + (notional * spread * tenor) / (1.0 + abs(tenor - 35.0))
         + (notional * spread * tenor) / (1.0 + abs(tenor - 40.0))
             AS risk_weight
    FROM fills
    WHERE notional > 0.0
);
