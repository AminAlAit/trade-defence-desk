"""
Opens an act for lane A's tools, but only an act on the practice list.

Every lane A tool reads acts through `open_act`. Any act not on the list gets the same
answer, whether it exists or not: "not on the practice list". The guard reads the committed
practice list only, never the fingerprint file, so it cannot tell anyone what is in the exam.
"""

from __future__ import annotations

import csv
import gzip

from trade_defence_desk.normalise import SAMPLE_ACTS
from trade_defence_desk.practice import ACTS, PRACTICE_SET


class NotOnPracticeList(Exception):
    def __init__(self) -> None:
        super().__init__("not on the practice list")


def practice_list() -> set[str]:
    """
    The sample acts (the cases of 2026/2393 and 2026/2311), plus the committed practice set.
    """
    allowed = {path.name.removesuffix(".xhtml.gz") for path in SAMPLE_ACTS.glob("*.xhtml.gz")}
    if PRACTICE_SET.exists():
        with PRACTICE_SET.open(encoding="utf-8", newline="") as f:
            allowed |= {row["celex"] for row in csv.DictReader(f)}
    return allowed


def open_act(celex: str, allowed: set[str] | None = None) -> bytes:
    """
    The raw XHTML of one act. `allowed` replaces the practice list, for the exam run only.
    """
    if celex not in (practice_list() if allowed is None else allowed):
        raise NotOnPracticeList
    sample = SAMPLE_ACTS / f"{celex}.xhtml.gz"
    path = sample if sample.exists() else ACTS / f"{celex}.xhtml.gz"
    return gzip.decompress(path.read_bytes())
