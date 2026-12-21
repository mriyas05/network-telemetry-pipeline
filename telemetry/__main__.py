"""Command-line entry point: python -m telemetry."""
import argparse
import json
from pathlib import Path

from .generate import generate
from .ingest import ingest
from .report import build_report

def main():
    parser = argparse.ArgumentParser(description="Network telemetry batch ETL")
    sub = parser.add_subparsers(dest="command", required=True)
    gen = sub.add_parser("generate", help="Generate deterministic synthetic JSONL")
    gen.add_argument("--output", type=Path, default=Path("data/probes.jsonl"))
    gen.add_argument("--days", type=int, default=14)
    gen.add_argument("--seed", type=int, default=42)
    load = sub.add_parser("ingest", help="Validate and load a JSONL batch")
    load.add_argument("source", type=Path)
    load.add_argument("--db", type=Path, default=Path("data/telemetry.db"))
    report = sub.add_parser("report", help="Build a standalone HTML dashboard")
    report.add_argument("--db", type=Path, default=Path("data/telemetry.db"))
    report.add_argument("--output", type=Path, default=Path("output/dashboard.html"))
    sub.add_parser("demo", help="Generate, load, and build the example dashboard")
    args = parser.parse_args()
    if args.command == "generate":
        print(json.dumps({"generated_rows": generate(args.output, args.days, args.seed), "output": str(args.output)}))
    elif args.command == "ingest":
        print(json.dumps(ingest(args.source, args.db), indent=2))
    elif args.command == "report":
        print(json.dumps(build_report(args.db, args.output), indent=2))
    else:
        source, db, output = Path("data/probes.jsonl"), Path("data/telemetry.db"), Path("output/dashboard.html")
        generate(source)
        print(json.dumps(ingest(source, db), indent=2))
        print(json.dumps(build_report(db, output), indent=2))
        print(f"Dashboard: {output}")
if __name__ == "__main__":
    main()
