"""Generate deterministic, explicitly synthetic probe telemetry as JSON Lines."""
import json
import random
from datetime import datetime, timedelta, timezone
from pathlib import Path

SITES = ("north", "south", "east", "west")

def generate(path: Path, days: int = 14, seed: int = 42) -> int:
    if not 1 <= days <= 365:
        raise ValueError("days must be between 1 and 365")
    rng = random.Random(seed)
    start = datetime(2026, 1, 1, tzinfo=timezone.utc)
    path.parent.mkdir(parents=True, exist_ok=True)
    duplicates = []
    count = 0
    with path.open("w", encoding="utf-8", newline="\n") as f:
        for hour in range(days * 24):
            timestamp = (start + timedelta(hours=hour)).isoformat().replace("+00:00", "Z")
            for index, site in enumerate(SITES):
                for device_num in range(1, 4):
                    outage = (site == "west" and 50 <= hour < 55) or rng.random() < (0.007 + index * 0.004)
                    record = {
                        "event_id": f"{site}-{device_num}-{hour:04d}",
                        "observed_at": timestamp,
                        "site": site, "device": f"{site}-router-{device_num}",
                        "status": "down" if outage else "up",
                        "latency_ms": None if outage else round(max(1.0, rng.gauss(18 + index * 9, 5)), 2),
                        "packet_loss_pct": 100.0 if outage else round(rng.random() * 2, 2),
                    }
                    f.write(json.dumps(record, separators=(",", ":")) + "\n")
                    count += 1
                    if count <= 12:
                        duplicates.append(record)
        # Explicitly inject identical duplicates and several bad records.
        for record in duplicates:
            f.write(json.dumps(record) + "\n")
        bad_records = [
            dict(duplicates[0], event_id="invalid-time", observed_at="not a timestamp"),
            dict(duplicates[0], event_id="invalid-loss", packet_loss_pct=101),
            dict(duplicates[0], event_id="invalid-status", status="unknown"),
            dict(duplicates[0], event_id="invalid-latency", latency_ms=-10),
            dict(duplicates[0], device="conflicting-device"),
        ]
        for record in bad_records:
            f.write(json.dumps(record) + "\n")
        f.write("{malformed-json\n")
    return count + len(duplicates) + len(bad_records) + 1
