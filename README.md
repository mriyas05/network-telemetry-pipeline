# Network Telemetry Pipeline

A reproducible batch data engineering project that processes synthetic network-monitoring probes into a relational analytics database and a standalone HTML dashboard. It models a common operational workflow: transform raw telemetry into trustworthy availability, latency, and data-quality metrics.

**Stack:** Python 3.10+, SQLite, SQL, JSON Lines, HTML/CSS, unittest. No external services or third-party Python packages are required.

**[Live example dashboard](https://mriyas05.github.io/network-telemetry-pipeline/)** — generated from the synthetic demo dataset.

## Architecture

```mermaid
flowchart LR
    A[Synthetic JSONL / input file] --> B[Validate and normalize]
    B --> C{Event ID}
    C -->|New| D[(SQLite probes)]
    C -->|Identical| E[Duplicate counter]
    C -->|Conflicting| F[Quarantine]
    B -->|Invalid| F
    D --> G[SQL analytics views]
    E --> H[Ingestion audit]
    F --> H
    G --> I[HTML dashboard]
    H --> I
```

## Quick start

```bash
git clone https://github.com/mriyas05/network-telemetry-pipeline.git
cd network-telemetry-pipeline
python -m telemetry demo
```

Open `output/dashboard.html` in a browser, or view the checked-in [example dashboard](docs/index.html) by downloading the file and opening it locally.

The demo generates 14 days of hourly probes across 12 fictional devices at four sites. It then validates and loads the generated JSONL file into `data/telemetry.db` and builds a dashboard. All data is synthetic; no real network or employer data is included.

### Run each stage independently

```bash
python -m telemetry generate --days 14 --seed 42 --output data/probes.jsonl
python -m telemetry ingest data/probes.jsonl --db data/telemetry.db
python -m telemetry report --db data/telemetry.db --output output/dashboard.html
python -m unittest discover -s tests -v
```

The same file can be replayed without inserting further rows. Use a fresh database to compare a different generator seed or experiment with changed observations.

## Example results

A local run of the default seed-42 demo produced:

| Ingestion metric | Observed count |
| --- | ---: |
| Input rows | 4,050 |
| Accepted unique probes | 4,032 |
| Identical duplicates | 12 |
| Rejected/conflicting rows | 6 |
| Down samples | 61 |
| Sample availability | 98.49% |
| Mean successful-probe latency | 31.33 ms |

The six rejected lines include a malformed JSON record, bad timestamp, invalid loss, invalid status, invalid latency, and an event ID conflict. This deliberately noisy dataset tests the pipeline rather than presenting real operational results.

## Input contract

Each UTF-8 JSON Lines record describes one probe sample.

```json
{"event_id":"north-1-0000","observed_at":"2026-01-01T00:00:00Z","site":"north","device":"north-router-1","status":"up","latency_ms":17.5,"packet_loss_pct":0.4}
```

- `event_id` is a unique, stable observation identifier.
- `observed_at` must have a timezone and is normalized to UTC.
- `site` and `device` are bounded identifier strings.
- `status` is either `up` or `down`. Down probes require null latency and 100% packet loss; successful probes require finite latency and loss below 100%.
- Invalid records are quarantined with source line number, reason, and a bounded excerpt.

## Data model and reliability

| Table / view | Purpose |
| --- | --- |
| `ingestion_runs` | File SHA-256, run metadata and accepted/duplicate/rejected counts |
| `probes` | Normalized fact table with event-ID primary key and validation constraints |
| `rejected_rows` | Quarantined invalid and conflicting inputs, linked to their ingestion run |
| `site_metrics` | Per-site samples, devices, down samples, availability, latency and loss |
| `daily_metrics` | Per-day sample counts, availability and latency |

The ingestion transaction records each batch atomically. SHA-256 prevents reprocessing identical files; event IDs deduplicate identical observations across different batches. A conflicting event ID is quarantined instead of silently overwriting a prior observation. A second hash check detects changes to the input during ingestion and rolls back that batch. Indexed timestamps and site/time indexes support common analytical queries.

### Query the database

```sql
SELECT site, samples, down_samples, availability_pct, avg_latency_ms
FROM site_metrics
ORDER BY availability_pct ASC;

SELECT reason, COUNT(*) AS rejected_count
FROM rejected_rows
GROUP BY reason
ORDER BY rejected_count DESC;
```

Run the queries using any SQLite client, or use the generated dashboard.

## Tests

```bash
python -m unittest discover -s tests -v
```

The eight automated tests cover timezone normalization, input validation, down-probe rules, repeatable generation and batch replay, cross-batch duplicate/conflict detection, transaction rollback, SQL constraints, and dashboard aggregation. All eight passed locally using Python 3.12.

## Repository layout

```text
telemetry/
  __main__.py         CLI
  generate.py         deterministic mock data
  ingest.py           validation and transactional ETL
  schema.sql          relational schema, indexes and views
  report.py           HTML report generation
tests/test_pipeline.py
docs/index.html       generated example dashboard
```

## Limitations and next steps

- Availability is the percentage of successful samples, not continuous measured uptime. Mean latency excludes down probes.
- This is a single-machine, local batch prototype, not a production monitoring platform or distributed streaming system. SQLite writes are serialized.
- The file is read twice for integrity verification; very large feeds would benefit from staging immutable files and orchestrating incremental loads.
- Current quarantine excerpts are suitable for synthetic input. Real sensitive telemetry should be redacted and governed by a retention policy.
- Possible extensions: live input adapter, PostgreSQL migration, scheduled orchestration, percentile latency metrics, and alert detection.

This educational portfolio prototype uses synthetic data and was developed with AI assistance; the code and test suite are available for review and independent reproduction.
