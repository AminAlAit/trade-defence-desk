"""
The `tdd` command: one entry point for the team's tools.

    tdd labels check data/evaluation/practice/labels
    tdd labels draft
    tdd practice pick
    tdd model read
    tdd model combine
    tdd model cost
"""

from __future__ import annotations

import argparse
from pathlib import Path

from trade_defence_desk import drafts, labels, practice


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

    model_group = groups.add_parser("model", help="the model's reading of acts")
    model_commands = model_group.add_subparsers(dest="command", required=True)
    model_read = model_commands.add_parser("read", help="ask the model, or its cache")
    model_read.add_argument("celexes", nargs="*", help="acts to read; none means the practice set")
    model_combine = model_commands.add_parser("combine", help="parser rows checked by the model")
    model_combine.add_argument("celexes", nargs="*", help="acts; none means the practice set")
    model_commands.add_parser("cost", help="cost per act and the slow end of the timing")

    args = parser.parse_args(argv)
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
