PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS ingestion_runs (
    run_id INTEGER PRIMARY KEY,
    source_name TEXT NOT NULL,
    sha256 TEXT NOT NULL UNIQUE,
    ingested_at TEXT NOT NULL,
    total_rows INTEGER NOT NULL DEFAULT 0,
    inserted_rows INTEGER NOT NULL DEFAULT 0,
    duplicate_rows INTEGER NOT NULL DEFAULT 0,
    rejected_rows INTEGER NOT NULL DEFAULT 0,
    CHECK (total_rows = inserted_rows + duplicate_rows + rejected_rows)
);

CREATE TABLE IF NOT EXISTS probes (
    event_id TEXT PRIMARY KEY,
    observed_at TEXT NOT NULL,
    site TEXT NOT NULL,
    device TEXT NOT NULL,
    status TEXT NOT NULL CHECK (status IN ('up', 'down')),
    latency_ms REAL,
    packet_loss_pct REAL NOT NULL CHECK (packet_loss_pct BETWEEN 0 AND 100),
    source_run_id INTEGER NOT NULL REFERENCES ingestion_runs(run_id),
    CHECK ((status = 'up' AND latency_ms IS NOT NULL AND latency_ms >= 0 AND latency_ms <= 60000 AND packet_loss_pct < 100)
        OR (status = 'down' AND latency_ms IS NULL AND packet_loss_pct = 100))
);
CREATE INDEX IF NOT EXISTS probes_site_time ON probes(site, observed_at);
CREATE INDEX IF NOT EXISTS probes_time ON probes(observed_at);

CREATE TABLE IF NOT EXISTS rejected_rows (
    run_id INTEGER NOT NULL REFERENCES ingestion_runs(run_id),
    line_number INTEGER NOT NULL,
    reason TEXT NOT NULL,
    raw_excerpt TEXT NOT NULL,
    PRIMARY KEY (run_id, line_number)
);

CREATE VIEW IF NOT EXISTS site_metrics AS
SELECT site, COUNT(*) AS samples, COUNT(DISTINCT device) AS devices,
       SUM(CASE WHEN status='down' THEN 1 ELSE 0 END) AS down_samples,
       ROUND(100.0 * SUM(CASE WHEN status='up' THEN 1 ELSE 0 END)/COUNT(*), 2) AS availability_pct,
       ROUND(AVG(latency_ms), 2) AS avg_latency_ms,
       ROUND(AVG(packet_loss_pct), 2) AS avg_loss_pct
FROM probes GROUP BY site;

CREATE VIEW IF NOT EXISTS daily_metrics AS
SELECT SUBSTR(observed_at, 1, 10) AS day,
       COUNT(*) AS samples,
       SUM(CASE WHEN status='down' THEN 1 ELSE 0 END) AS down_samples,
       ROUND(100.0 * SUM(CASE WHEN status='up' THEN 1 ELSE 0 END)/COUNT(*), 2) AS availability_pct,
       ROUND(AVG(latency_ms), 2) AS avg_latency_ms
FROM probes GROUP BY SUBSTR(observed_at, 1, 10);
