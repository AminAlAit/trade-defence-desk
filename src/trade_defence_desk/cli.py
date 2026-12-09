"""
The `tdd` command: one entry point for the team's tools.

    tdd labels check data/evaluation/practice/labels
    tdd practice pick
    tdd backfill --months 24
    tdd daily --days 7
    tdd replay --speed 10
"""

from __future__ import annotations

import argparse
from datetime import UTC, datetime
from pathlib import Path

from trade_defence_desk import ingest, labels, pipeline, practice
from trade_defence_desk.db import database_url


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="tdd")
    groups = parser.add_subparsers(dest="group", required=True)

    label_group = groups.add_parser("labels", help="label files")
    label_commands = label_group.add_subparsers(dest="command", required=True)
    check = label_commands.add_parser("check", help="check the shape of label files")
    check.add_argument("paths", nargs="+", type=Path, help="label files or folders")

    practice_group = groups.add_parser("practice", help="the practice set")
    practice_commands = practice_group.add_subparsers(dest="command", required=True)
    practice_commands.add_parser("pick", help="draw the 40 practice acts (exam keeper only)")

    backfill = groups.add_parser("backfill", help="download N months of acts (download only)")
    backfill.add_argument("--months", type=int, default=24)
    backfill.add_argument("--store", type=Path, default=ingest.STORE_DIR)
    backfill.add_argument("--report", type=Path, default=None)

    daily = groups.add_parser("daily", help="find, download, triage and store new acts")
    daily.add_argument("--days", type=int, default=7, help="how many days to look back")
    daily.add_argument("--store", type=Path, default=ingest.STORE_DIR)

    replay = groups.add_parser("replay", help="play back the stored steps of a run")
    replay.add_argument("--run", default=None, help="run id; the last run if left out")
    replay.add_argument("--speed", type=float, default=10.0, help="0 prints at once")

    args = parser.parse_args(argv)
    if args.group == "backfill":
        ingest.backfill(args.months, args.store, args.report)
        return 0
    if args.group == "daily":
        sink = pipeline.PostgresSink(database_url())
        sink.create_tables()
        with pipeline.client() as http:
            run = pipeline.daily(sink, http, datetime.now(UTC).date(), args.days, args.store)
        events = sink.events(run.run_id)
        print(pipeline.summary(run, events))
        return (
            1
            if any(e.step in ("find", "store_act") and e.status == "failed" for e in events)
            else 0
        )
    if args.group == "replay":
        return pipeline.replay(pipeline.PostgresSink(database_url()).events(args.run), args.speed)
    if args.group == "labels" and args.command == "check":
        return labels.check(args.paths)
    if args.group == "practice" and args.command == "pick":
        return practice.run(practice.ACTS, practice.FINGERPRINTS, practice.PRACTICE_SET)
    return 2
