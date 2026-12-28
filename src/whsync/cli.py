import argparse
import os
import sys

from . import demo
from .config import load
from .engine import sync
from .http import ApiError
from .hubspot import HubSpot
from .sources import BigQuerySource, SQLiteSource
from .state import State


def main(argv=None):
    parser = argparse.ArgumentParser(prog="whsync", description="Sync a warehouse to HubSpot.")
    parser.add_argument("--config", default="sync.toml")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("demo", help="three runs on made-up data, offline")
    run = sub.add_parser("run", help="sync once; put this on a schedule")
    where = run.add_mutually_exclusive_group(required=True)
    where.add_argument("--bigquery", metavar="PROJECT.DATASET")
    where.add_argument("--sqlite", metavar="FILE")
    run.add_argument("--state", default="sync_state.db")
    run.add_argument("--commit", action="store_true", help="without this, nothing is sent")
    args = parser.parse_args(argv)
    config = load(args.config)
    if args.command == "demo":
        demo.run(config)
        return

    token = os.environ.get("HUBSPOT_TOKEN", "").strip()
    if args.commit and not token:
        sys.exit("Set HUBSPOT_TOKEN first. See .env.example.")
    source = BigQuerySource(args.bigquery) if args.bigquery else SQLiteSource(args.sqlite)
    state = State(args.state)
    try:
        results = sync(source, HubSpot(token), state, config, args.commit)
    except ApiError as err:
        sys.exit(f"Stopped: {err}. Progress is saved, so the next run carries on.")
    for name, r in results.items():
        verb = "sent" if args.commit else "would send"
        print(f"{name}: read {r.read}, unchanged {r.unchanged}, {verb} {r.sent}", end="")
        print(f", rejected {r.rejected}")
        for key, (_, reason) in state.rejected(name).items():
            print(f"  rejected {key}: {reason}")
    if not args.commit:
        print("Dry run. Add --commit to send.")
    elif any(r.rejected for r in results.values()):
        sys.exit(1)  # so a scheduler can raise an alert


if __name__ == "__main__":
    main()
