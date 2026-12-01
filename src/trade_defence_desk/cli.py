"""
The `tdd` command: one entry point for the team's tools.

    tdd labels check data/evaluation/practice/labels
    tdd labels draft
    tdd practice pick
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

    args = parser.parse_args(argv)
    if args.group == "labels" and args.command == "check":
        return labels.check(args.paths)
    if args.group == "labels" and args.command == "draft":
        return drafts.run(args.celexes, args.labeller)
    if args.group == "practice" and args.command == "pick":
        return practice.run(practice.ACTS, practice.FINGERPRINTS, practice.PRACTICE_SET)
    return 2
