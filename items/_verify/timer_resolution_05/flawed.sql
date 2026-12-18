CREATE TABLE stage_runs (
    run_id      INTEGER PRIMARY KEY,
    stage       TEXT    NOT NULL,
    started_at  INTEGER NOT NULL,
    finished_at INTEGER NOT NULL
);

INSERT INTO stage_runs (stage, started_at, finished_at)
WITH RECURSIVE seq(n) AS (
    SELECT 1 UNION ALL SELECT n + 1 FROM seq WHERE n < 6000
)
SELECT 'enrich',
       (1762000000000 + n * 1700 + ((n * 7919) % 1000)) / 1000,
       (1762000000000 + n * 1700 + ((n * 7919) % 1000)
        + 600 + ((n * 2654435761) % 800)) / 1000
FROM seq;

CREATE INDEX stage_runs_stage ON stage_runs (stage);

WITH durations AS (
    SELECT finished_at - started_at AS seconds FROM stage_runs
)
SELECT count(*)                                                    AS runs,
       sum(CASE WHEN seconds > 1 THEN 1 ELSE 0 END)                AS sla_breaches,
       round(100.0 * sum(CASE WHEN seconds > 1 THEN 1 ELSE 0 END)
             / count(*), 1)                                        AS breach_pct,
       round(avg(seconds), 3)                                      AS mean_duration_s,
       max(seconds)                                                AS max_duration_s
FROM durations;
