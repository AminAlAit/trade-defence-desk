"""
The `tdd` command: one entry point for the team's tools.

    tdd labels check data/evaluation/practice/labels
    tdd labels draft
    tdd practice pick
    tdd backfill --months 24
    tdd daily --days 7
    tdd replay --speed 10
    tdd model read
    tdd model combine
    tdd model cost
    tdd eval run
    tdd demo
    tdd cn-codes 2026
    tdd study act-type practice
    tdd study act-type exam LABELS.csv OUT_DIR
"""

from __future__ import annotations

import argparse
import subprocess
import sys
from datetime import UTC, date, datetime
from pathlib import Path

from trade_defence_desk import drafts, ingest, labels, pipeline, practice
from trade_defence_desk.db import database_url

PAGES = {"stage": "stage_app.py", "m2": "demo_app.py"}


def _demo(port: int, page_name: str = "stage") -> int:
    """
    The demo page, on this laptop only (localhost): the AI Router is reached over Tailscale.
    The stage page by default; the old M2 page with --page m2.
    """
    from trade_defence_desk import demo

    demo.load_env()
    page = Path(demo.__file__).with_name(PAGES[page_name])  # a page script: never import it
    command = [sys.executable, "-m", "streamlit", "run", str(page)]
    command += ["--server.address", "localhost", "--server.port", str(port)]
    command += ["--browser.gatherUsageStats", "false", "--server.headless", "false"]
    return subprocess.call(command, cwd=demo.REPO)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="tdd")
    groups = parser.add_subparsers(dest="group", required=True)

    label_group = groups.add_parser("labels", help="label files")
    label_commands = label_group.add_subparsers(dest="command", required=True)
    check = label_commands.add_parser("check", help="check the shape of label files")
    check.add_argument("paths", nargs="+", type=Path, help="label files or folders")
    draft = label_commands.add_parser("draft", help="write parser drafts for practice acts")
    draft.add_argument("celexes", nargs="*", help="acts to draft; none means the practice set")
    draft.add_argument("--labeller", choices=labels.LABELLERS, help="who the draft is for")

    practice_group = groups.add_parser("practice", help="the practice set")
    practice_commands = practice_group.add_subparsers(dest="command", required=True)
    practice_commands.add_parser("pick", help="draw the 40 practice acts (exam keeper only)")

    backfill = groups.add_parser("backfill", help="download N months of acts (download only)")
    backfill.add_argument("--months", type=int, default=24)
    backfill.add_argument("--store", type=Path, default=ingest.STORE_DIR)
    backfill.add_argument("--report", type=Path, default=None)
    backfill.add_argument(
        "--end", type=date.fromisoformat, default=None, help="last day, YYYY-MM-DD (default today)"
    )

    daily = groups.add_parser("daily", help="find, download, triage and store new acts")
    daily.add_argument("--days", type=int, default=7, help="how many days to look back")
    daily.add_argument("--store", type=Path, default=ingest.STORE_DIR)

    replay = groups.add_parser("replay", help="play back the stored steps of a run")
    replay.add_argument("--run", default=None, help="run id; the last run if left out")
    replay.add_argument("--speed", type=float, default=10.0, help="0 prints at once")

    model_group = groups.add_parser("model", help="the model's reading of acts")
    model_commands = model_group.add_subparsers(dest="command", required=True)
    model_read = model_commands.add_parser("read", help="ask the model, or its cache")
    model_read.add_argument("celexes", nargs="*", help="acts to read; none means the practice set")
    model_combine = model_commands.add_parser("combine", help="parser rows checked by the model")
    model_combine.add_argument("celexes", nargs="*", help="acts; none means the practice set")
    model_commands.add_parser("cost", help="cost per act and the slow end of the timing")

    eval_group = groups.add_parser("eval", help="score the desk against the labels")
    eval_commands = eval_group.add_subparsers(dest="command", required=True)
    eval_run = eval_commands.add_parser("run", help="the practice set (a dry run)")
    eval_run.add_argument("--labels", type=Path, help="label folder; default: the practice set's")
    eval_run.add_argument("--offline", action="store_true", help="cached model answers only")
    eval_exam = eval_commands.add_parser("exam", help="the sealed exam, once, at holdout-freeze")
    eval_exam.add_argument("--acts", type=Path, required=True, help="file with the exam act ids")
    eval_exam.add_argument("--labels", type=Path, required=True, help="the exam label folder")
    eval_exam.add_argument("--after-failure", help="a second run only after a technical failure")
    eval_exam.add_argument(
        "--dry-run", action="store_true", help="the practice set, before the tag"
    )
    eval_planted = eval_commands.add_parser("planted", help="count the planted errors caught")
    eval_planted.add_argument(
        "folder", nargs="?", type=Path, default=Path("data/evaluation/planted"), help="plant files"
    )
    eval_planted.add_argument(
        "--show", metavar="CELEX", help="list an answer's fields to plant into"
    )
    eval_planted.add_argument("--check", action="store_true", help="check the plant files only")

    demo_group = groups.add_parser("demo", help="the stage page, on this laptop")
    demo_group.add_argument("--port", type=int, default=8501, help="the page's port")
    demo_group.add_argument(
        "--page", choices=sorted(PAGES), default="stage", help="m2 opens the old page"
    )

    cn_group = groups.add_parser("cn-codes", help="download the official CN code list")
    cn_group.add_argument("years", nargs="+", type=int, help="the years, like 2026")

    study_group = groups.add_parser("study", help="studies that are not part of the desk")
    study_commands = study_group.add_subparsers(dest="command", required=True)
    act_type = study_commands.add_parser("act-type", help="B-15: three ways to find the act type")
    act_type_runs = act_type.add_subparsers(dest="run", required=True)
    act_type_runs.add_parser("practice", help="dry run on the practice set, for information")
    act_type_exam = act_type_runs.add_parser("exam", help="the sealed exam, once")
    act_type_exam.add_argument(
        "labels", type=Path, help="celex,act_type by lane C, outside the repo"
    )
    act_type_exam.add_argument(
        "out", type=Path, help="a folder outside the repo for per-act answers"
    )

    args = parser.parse_args(argv)
    if args.group == "cn-codes":
        from trade_defence_desk import cn_codes

        return cn_codes.run(args.years)
    if args.group == "study":
        from trade_defence_desk import act_type_study

        if args.run == "exam":
            return act_type_study.exam(args.labels, args.out)
        return act_type_study.practice()
    if args.group == "backfill":
        ingest.backfill(args.months, args.store, args.report, end=args.end)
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
    if args.group == "demo":
        return _demo(args.port, args.page)
    if args.group == "eval":
        from trade_defence_desk import evaluate, planted

        if args.command == "planted":
            if args.show:
                return planted.show(args.show)
            return planted.run(args.folder, args.check)
        if args.command == "exam":
            return evaluate.exam(args.acts, args.labels, args.after_failure, args.dry_run)
        return evaluate.practice(args.labels or evaluate.LABELS, args.offline)
    if args.group == "model":
        # loads the model library only when needed
        from trade_defence_desk import acts, combine, extract, traces

        if args.command == "cost":
            return traces.report(extract.CACHE)
        celexes = args.celexes or sorted(acts.practice_list())
        return (extract.run if args.command == "read" else combine.run)(celexes)
    if args.group == "labels" and args.command == "check":
        return labels.check(args.paths)
    if args.group == "labels" and args.command == "draft":
        return drafts.run(args.celexes, args.labeller)
    if args.group == "practice" and args.command == "pick":
        return practice.run(practice.ACTS, practice.FINGERPRINTS, practice.PRACTICE_SET)
    return 2
