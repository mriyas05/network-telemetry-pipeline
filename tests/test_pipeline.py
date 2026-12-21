import json
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from telemetry.generate import generate
from telemetry.ingest import connect, ingest, normalize
from telemetry.report import build_report

GOOD = {
    "event_id": "test-1", "observed_at": "2026-01-01T02:00:00+02:00",
    "site": "north", "device": "router-1", "status": "up", "latency_ms": 12,
    "packet_loss_pct": 0.5,
}

def line(record):
    return json.dumps(record).encode()

class ValidationTests(unittest.TestCase):
    def test_normalize_timezone(self):
        self.assertEqual(normalize(line(GOOD))[1], "2026-01-01T00:00:00.000000Z")

    def test_invalid_records(self):
        for edits in (
            {"observed_at": "2026-01-01T00:00:00"}, {"site": "<script>"},
            {"latency_ms": True}, {"latency_ms": -1}, {"packet_loss_pct": 101},
            {"packet_loss_pct": float("nan")}, {"latency_ms": 10**400},
            {"status": "down"}, {"status": "up", "packet_loss_pct": 100},
        ):
            with self.subTest(edits=edits), self.assertRaises(ValueError):
                normalize(line({**GOOD, **edits}))
        with self.assertRaises(ValueError):
            normalize(b"not-json")

    def test_valid_down_probe(self):
        self.assertEqual(normalize(line({**GOOD, "status": "down", "latency_ms": None,
                                         "packet_loss_pct": 100}))[5:], (None, 100.0))

class PipelineTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.root = Path(self.temp.name)
        self.source = self.root/"source.jsonl"
        self.db = self.root/"telemetry.db"

    def test_generator_and_idempotent_replay(self):
        self.assertEqual(generate(self.source, days=1), 306)
        run = ingest(self.source, self.db)
        self.assertEqual((run["total_rows"],run["inserted_rows"],run["duplicate_rows"],run["rejected_rows"]),
                         (306,288,12,6))
        replay = ingest(self.source, self.db)
        self.assertTrue(replay["skipped"])
        with connect(self.db) as con:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM probes").fetchone()[0], 288)
            self.assertEqual(con.execute("SELECT COUNT(*) FROM ingestion_runs").fetchone()[0], 1)

    def test_duplicates_and_conflicts_across_batches(self):
        self.source.write_bytes(line(GOOD)+b"\n")
        ingest(self.source,self.db)
        second = self.root/"second.jsonl"
        second.write_bytes(b"\n".join((line(GOOD), line({**GOOD,"latency_ms":20}),
                                       line({**GOOD,"event_id":"test-2"})))+b"\n")
        result = ingest(second,self.db)
        self.assertEqual((result["inserted_rows"],result["duplicate_rows"],result["rejected_rows"]),(1,1,1))
        with connect(self.db) as con:
            self.assertIn("conflicts",con.execute("SELECT reason FROM rejected_rows").fetchone()[0])

    def test_source_mutation_rolls_back(self):
        self.source.write_bytes(line(GOOD)+b"\n")
        with patch("telemetry.ingest.file_hash", return_value="wrong-hash"):
            with self.assertRaisesRegex(RuntimeError,"rolled back"):
                ingest(self.source,self.db)
        with connect(self.db) as con:
            self.assertEqual(con.execute("SELECT COUNT(*) FROM probes").fetchone()[0],0)
            self.assertEqual(con.execute("SELECT COUNT(*) FROM ingestion_runs").fetchone()[0],0)

    def test_database_constraints(self):
        self.source.write_bytes(line(GOOD)+b"\n")
        result=ingest(self.source,self.db)
        with connect(self.db) as con:
            with self.assertRaises(sqlite3.IntegrityError):
                con.execute("INSERT INTO probes VALUES(?,?,?,?,?,?,?,?)",
                            ("bad","2026-01-01","north","router","up",-1,0,result["run_id"]))

    def test_dashboard_aggregation(self):
        down = {**GOOD,"event_id":"test-2","status":"down","latency_ms":None,"packet_loss_pct":100}
        self.source.write_bytes(line(GOOD)+b"\n"+line(down)+b"\n")
        ingest(self.source,self.db)
        html=self.root/"dashboard.html"
        summary=build_report(self.db,html)
        self.assertEqual(summary["overall"]["availability"],50.0)
        self.assertEqual(summary["overall"]["latency"],12.0)
        self.assertEqual(summary["overall"]["down"],1)
        self.assertIn("50.00%",html.read_text())
        self.assertIn("synthetic", html.read_text().lower())

if __name__ == "__main__":
    unittest.main()
