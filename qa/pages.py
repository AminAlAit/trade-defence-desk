"""
The pages a visitor can reach, and the record behind them.
"""

from __future__ import annotations

import json
import re
from functools import cache

from trade_defence_desk import desk_data

EXAMPLES = ["2656", "2393", "2311", "2647", "2650"]
WORDS = {"about": "About this app", "built": "How it's built"}  # pages of text, and their titles
DESK = ["/", *(f"/#{name}" for name in WORDS), *(f"/#example-{n}" for n in EXAMPLES)]
WATCH = re.compile("Watch (the app read this act|where it stops)")  # the button of an example
OLDER = {"/?page=stage": ".tdd-brand", "/?page=classic": '[data-testid="stMetricValue"]'}


@cache
def record() -> dict:
    """
    The checks and acts the first page shows: the online record, or the copy in the repository.
    """
    return desk_data.Record().get()


@cache
def saved_examples() -> dict:
    return json.loads((desk_data.PAGE / "examples.json").read_text(encoding="utf-8"))


def saved_answer(number: str) -> dict:
    path = desk_data.PAGE.parent / "saved_reads" / f"32026R{number}.json"
    return json.loads(path.read_text(encoding="utf-8"))["answer"]
