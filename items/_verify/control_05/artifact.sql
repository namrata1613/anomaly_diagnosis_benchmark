CREATE TABLE fills (
    fill_id  INTEGER PRIMARY KEY,
    book     TEXT    NOT NULL,
    notional REAL    NOT NULL,
    tenor    REAL    NOT NULL,
    spread   REAL    NOT NULL
);

INSERT INTO fills (book, notional, tenor, spread)
WITH RECURSIVE seq(n) AS (
    SELECT 1 UNION ALL SELECT n + 1 FROM seq WHERE n < 2000000
)
SELECT 'BOOK_' || (n % 20000),
       1.0e6 + (n % 997) * 11.0,
       0.25 + (n % 40) * 0.25,
       0.0001 + (n % 313) * 1.0e-6
FROM seq;

CREATE INDEX fills_book_cover ON fills (book, notional, tenor, spread);

SELECT count(*) AS fills_in_book,
       sum((notional * spread * tenor) / (1.0 + abs(tenor - 5.0))
         + (notional * spread * tenor) / (1.0 + abs(tenor - 10.0))
         + (notional * spread * tenor) / (1.0 + abs(tenor - 15.0))
         + (notional * spread * tenor) / (1.0 + abs(tenor - 20.0))
         + (notional * spread * tenor) / (1.0 + abs(tenor - 25.0))
         + (notional * spread * tenor) / (1.0 + abs(tenor - 30.0))
         + (notional * spread * tenor) / (1.0 + abs(tenor - 35.0))
         + (notional * spread * tenor) / (1.0 + abs(tenor - 40.0))) AS risk_weight
FROM fills
WHERE book = 'BOOK_42';
