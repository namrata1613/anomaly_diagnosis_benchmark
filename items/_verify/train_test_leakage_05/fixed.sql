CREATE TABLE requests (
    request_id  INTEGER PRIMARY KEY,
    fingerprint TEXT    NOT NULL,
    segment     TEXT    NOT NULL,
    blocked     INTEGER NOT NULL
);

INSERT INTO requests (fingerprint, segment, blocked)
WITH RECURSIVE seq(n) AS (
    SELECT 1 UNION ALL SELECT n + 1 FROM seq WHERE n < 40000
)
SELECT 'FP-' || n,
       'SEG-' || (n % 12),
       CASE WHEN ((n % 12) * 7919) % 100 < 50
            THEN CASE WHEN (n * 2654435761) % 100 < 72 THEN 1 ELSE 0 END
            ELSE CASE WHEN (n * 2654435761) % 100 < 28 THEN 1 ELSE 0 END
       END
FROM seq;

CREATE TABLE assignment AS
    SELECT request_id, abs(random()) % 10 AS fold FROM requests;

CREATE TABLE train_set AS
    SELECT r.* FROM requests r JOIN assignment a USING (request_id) WHERE a.fold < 7;

CREATE TABLE holdout AS
    SELECT r.* FROM requests r JOIN assignment a USING (request_id) WHERE a.fold >= 7;

CREATE TABLE rule_table AS
    SELECT fingerprint, AVG(blocked) AS block_rate
    FROM train_set
    GROUP BY fingerprint;

CREATE TABLE segment_rate AS
    SELECT segment, AVG(blocked) AS seg_rate
    FROM train_set
    GROUP BY segment;

SELECT (SELECT count(*) FROM train_set)  AS train_rows,
       (SELECT count(*) FROM holdout)    AS holdout_rows,
       (SELECT count(*) FROM rule_table) AS rules,
       (SELECT round(max(p, 1.0 - p), 3) FROM (SELECT AVG(blocked) AS p FROM requests))
                                         AS majority_class_rate,
       round(AVG(CASE WHEN (COALESCE(r.block_rate, s.seg_rate) >= 0.5)
                       = (h.blocked = 1) THEN 1.0 ELSE 0.0 END), 4)
                                         AS holdout_accuracy
FROM holdout h
LEFT JOIN rule_table r ON r.fingerprint = h.fingerprint
JOIN segment_rate s ON s.segment = h.segment;
