"""Validate, normalize, deduplicate, quarantine, and load JSON Lines into SQLite."""
import hashlib
import json
import math
import re
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = Path(__file__).with_name("schema.sql")
IDENTIFIER = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,119}$")
FIELDS = ("event_id", "observed_at", "site", "device", "status", "latency_ms", "packet_loss_pct")

def connect(database: Path) -> sqlite3.Connection:
    database.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(database, timeout=30)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys=ON")
    connection.execute("PRAGMA journal_mode=WAL")
    connection.executescript(SCHEMA.read_text(encoding="utf-8"))
    return connection

def number(value, label: str, upper: float) -> float:
    if isinstance(value, bool) or not isinstance(value, (float, int)):
        raise ValueError(f"{label} must be a finite number")
    if not 0 <= value <= upper or not math.isfinite(value):
        raise ValueError(f"{label} outside allowed range")
    return float(value)

def normalize(raw: bytes) -> tuple:
    try:
        obj = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError("invalid JSON or UTF-8") from error
    if not isinstance(obj, dict) or not set(FIELDS).issubset(obj):
        raise ValueError("missing required fields")
    for field in ("event_id", "site", "device"):
        if not isinstance(obj[field], str) or not IDENTIFIER.fullmatch(obj[field]):
            raise ValueError(f"invalid {field}")
    try:
        stamp = datetime.fromisoformat(obj["observed_at"].replace("Z", "+00:00"))
        if stamp.tzinfo is None:
            raise ValueError("timezone missing")
        timestamp = stamp.astimezone(timezone.utc).isoformat(timespec="microseconds").replace("+00:00", "Z")
    except (ValueError, TypeError, AttributeError, OverflowError) as error:
        raise ValueError("invalid timestamp; timezone required") from error
    status = obj["status"]
    if status not in ("up", "down"):
        raise ValueError("invalid status")
    loss = number(obj["packet_loss_pct"], "packet_loss_pct", 100)
    latency = obj["latency_ms"]
    if status == "down":
        if latency is not None or loss != 100:
            raise ValueError("down probes require null latency and 100% loss")
    else:
        latency = number(latency, "latency_ms", 60000)
        if loss == 100:
            raise ValueError("up probe cannot have 100% loss")
    return (obj["event_id"], timestamp, obj["site"], obj["device"], status, latency, loss)

def file_hash(source: Path) -> str:
    digest = hashlib.sha256()
    with source.open("rb") as f:
        for chunk in iter(lambda: f.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()

def ingest(source: Path, database: Path) -> dict:
    fingerprint = file_hash(source)
    con = connect(database)
    try:
        con.execute("BEGIN IMMEDIATE")
        previous = con.execute("SELECT * FROM ingestion_runs WHERE sha256=?", (fingerprint,)).fetchone()
        if previous:
            con.rollback()
            return {**dict(previous), "skipped": True}
        now = datetime.now(timezone.utc).isoformat()
        cur = con.execute("INSERT INTO ingestion_runs(source_name,sha256,ingested_at) VALUES(?,?,?)",
                          (source.name, fingerprint, now))
        run_id = cur.lastrowid
        total = inserted = duplicate = rejected = 0
        replay_hash = hashlib.sha256()
        with source.open("rb") as f:
            for line_number, raw in enumerate(f, 1):
                replay_hash.update(raw)
                total += 1
                try:
                    row = normalize(raw)
                    existing = con.execute(
                        "SELECT event_id, observed_at, site, device, status, latency_ms, packet_loss_pct "
                        "FROM probes WHERE event_id=?", (row[0],)).fetchone()
                    if existing is not None:
                        if tuple(existing) == row:
                            duplicate += 1
                            continue
                        raise ValueError("event_id conflicts with an existing record")
                    con.execute("INSERT INTO probes VALUES(?,?,?,?,?,?,?,?)", (*row, run_id))
                    inserted += 1
                except ValueError as error:
                    rejected += 1
                    con.execute("INSERT INTO rejected_rows VALUES(?,?,?,?)",
                                (run_id, line_number, str(error), raw[:2000].decode("utf-8", errors="replace").rstrip()))
        if replay_hash.hexdigest() != fingerprint:
            raise RuntimeError("source file changed during ingestion; transaction rolled back")
        con.execute("""UPDATE ingestion_runs SET total_rows=?, inserted_rows=?, duplicate_rows=?,
                       rejected_rows=? WHERE run_id=?""",
                    (total, inserted, duplicate, rejected, run_id))
        result = dict(con.execute("SELECT * FROM ingestion_runs WHERE run_id=?", (run_id,)).fetchone())
        con.commit()
        return {**result, "skipped": False}
    except BaseException:
        con.rollback()
        raise
    finally:
        con.close()
