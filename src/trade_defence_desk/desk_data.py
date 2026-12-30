"""
What the desk page shows, worked out from the record of daily checks (feed.json) and the five
examples (examples.json). No Streamlit here. The words of the examples are written by hand;
tests/test_desk_data.py checks their numbers against the saved reads.
"""

from __future__ import annotations

import json
import threading
import time
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

import httpx

if TYPE_CHECKING:  # the page shows before the AI libraries behind this are loaded
    from trade_defence_desk import stage_reads

PAGE = Path(__file__).with_name("desk_page")
FEED = PAGE / "feed.json"  # the copy in the repository, if the newer one cannot be reached
ONLINE = "https://raw.githubusercontent.com/AminAlAit/trade-defence-desk/desk-data/feed.json"
REAL_NAMES = False  # True: the importers of the examples carry their "brand" name
FRESH, RETRY = 600, 30  # seconds until the online record is asked for again; after a failure
PAUSED = timedelta(days=3)  # without a check for this long, the page says checking has paused
BERLIN = ZoneInfo("Europe/Berlin")
QUIET = 14  # days without a new act that get a place of their own on the quay
FULL = 6  # days with new acts on the quay; older ones are only in the list
STACK = 4  # containers on top of each other
PHONE = {"full": 1, "none": 0.25, "none rest": 0, "tail": 1.5, "tail on": 1.5}  # width of a place
PHONE_FULL = 7.5
NUMBERS = "No One Two Three Four Five Six Seven Eight Nine".split()


# ------------------------------------------------------------------ the record


def _online() -> dict | None:
    """
    The record the nightly job wrote. None when it can't be reached or the page can't show it.
    """
    try:
        response = httpx.get(ONLINE, timeout=4)
        response.raise_for_status()
        record = response.json()
        page(record)
        return record
    except Exception as e:  # any fault in it: the page has another record to show
        print("no online record:", type(e).__name__)
        return None


class Record:
    """
    The newest record this server has seen. It starts with the copy in the repository, asks for
    the online one every ten minutes, and keeps the last good one when that fails.
    """

    def __init__(self) -> None:
        self.feed = json.loads(FEED.read_text(encoding="utf-8"))
        self.reached = False  # the online record was there at least once
        self._next = 0.0
        self._lock = threading.Lock()

    def get(self) -> dict:
        with self._lock:
            if time.monotonic() >= self._next:
                online = _online()
                if online is not None:
                    self.reached = True
                    self.feed = max(online, self.feed, key=lambda feed: feed["checks"][-1]["at"])
                self._next = time.monotonic() + (RETRY if online is None else FRESH)
            return self.feed


def examples() -> dict[str, dict]:
    return json.loads((PAGE / "examples.json").read_text(encoding="utf-8"))


def german(at: str) -> datetime:
    return datetime.fromisoformat(at).astimezone(BERLIN)


def day_name(day: date) -> str:
    return f"{day.day} {day:%b}"


def long_day(day: date) -> str:
    return f"{day.day} {day:%B %Y}"


def count(n: int, word: str) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


# ------------------------------------------------------------------ the quay


def _runs(days: list[dict]) -> list[list[dict]]:
    """
    The checks in order: each day with new acts alone, quiet days in a row together.
    """
    runs: list[list[dict]] = []
    for day in days:
        if runs and not day["acts"] and not runs[-1][-1]["acts"]:
            runs[-1].append(day)
        else:
            runs.append([day])
    return runs


def quay(checks: list[dict], acts: list[dict]) -> tuple[list[dict], str]:
    """
    One place for each daily check, the newest on the right. Long quiet times share one place
    when space runs out. The second value is the first day that is shown.
    """
    days: list[dict] = [
        {"day": date.fromisoformat(c["day"]), "ran": german(c["at"]).date(), "acts": []}
        for c in checks
    ]
    by_day = {d["day"].isoformat(): d for d in days}
    for act in acts:
        by_day[act["found"]]["acts"].append(act["act"])
    runs = _runs(days)
    full = [i for i, run in enumerate(runs) if run[0]["acts"]]
    first = full[-FULL] if len(full) > FULL else 0
    runs = runs[first:]
    together: set[int] = set()  # quiet times that share one place
    while sum(len(r) for i, r in enumerate(runs) if not r[0]["acts"] and i not in together) > QUIET:
        together.add(
            max(
                (i for i, r in enumerate(runs) if not r[0]["acts"] and i not in together),
                key=lambda i: len(runs[i]),
            )
        )

    bays: list[dict] = []
    for i, run in enumerate(runs):
        last = i == len(runs) - 1
        for d in run if i not in together else []:
            n = len(d["acts"])
            title = f"{day_name(d['day'])}: " + (f"{n} new" if n else "nothing new")
            if d["ran"] > d["day"]:
                title += f", ran after midnight on {day_name(d['ran'])}"
            bays.append(
                {
                    "cls": "full" if n else "none rest" if last and len(run) > 3 else "none",
                    "day": str(d["day"].day),
                    "month": f" {d['day']:%b}",
                    "title": title,
                    "quiet": not n,
                    "acts": d["acts"][:STACK],
                    "more": max(0, n - STACK),
                }
            )
        if i in together or (last and not run[0]["acts"] and len(run) > 3):
            start, end = run[0]["day"], run[-1]["day"]
            words = str(start.day) if start.month == end.month else day_name(start)
            words += f" to {end.day}" if start.month == end.month else f" to {day_name(end)}"
            title = f"{day_name(start)} to {day_name(end)}: nothing new"
            cls = "tail on" if i in together else "tail"
            bays.append({"cls": cls, "day": words, "title": title, "quiet": True, "acts": []})
    width = 0.0  # a phone has no space for all: page.css hides the old ones there
    for bay in reversed(bays):
        width += PHONE[bay["cls"]]
        if width > PHONE_FULL:
            bay["cls"] += " old"
    return bays, runs[0][0]["day"].isoformat()


# ------------------------------------------------------------------ the page


def _legend(acts: list[dict]) -> list[dict]:
    kinds = [a["kind"] for a in acts]
    agree, person = kinds.count("agree"), kinds.count("person")
    none = len(acts) - agree - person
    parts = [
        ("agree", agree, f"both reads agree on {agree}"),
        ("person", person, f"{person} {'needs' if person == 1 else 'need'} a person"),
        ("none", none, f"{none} {'sets' if none == 1 else 'set'} no rate yet"),
    ]
    return [{"kind": kind, "text": text} for kind, n, text in parts if n]


def _lead(acts: list[dict], same_day: int) -> str:
    """
    How many acts were found on their first day. Nothing to say without acts.
    """
    if len(acts) > 1:
        return (
            f"{same_day} of the {len(acts)} new acts were found on the day the EU published them."
        )
    return "It was found on the day the EU published it." if same_day else ""


def page(feed: dict, now: datetime | None = None, reached: bool = True) -> dict:
    """
    Everything the page draws, as plain data. `reached` is False when only the copy in the
    repository is there: then nobody knows if the checks go on.
    """
    now = now or datetime.now(UTC)
    checks, acts = feed["checks"], feed["acts"]
    last = checks[-1]
    at = german(last["at"])
    old = now - at > PAUSED
    paused = old and reached
    today = sum(a["found"] == last["day"] for a in acts)
    ran = {c["day"]: german(c["at"]).date().isoformat() for c in checks}
    same_day = sum(ran[a["found"]] == a["published"] for a in acts)
    bays, start = quay(checks, acts)
    late = sum(at > day for day, at in ran.items() if day >= start)

    ground = "One place for each daily check."
    if any(bay["cls"].startswith("tail on") for bay in bays):
        ground += " A long quiet time shares one."
    if late:
        ground += f" {NUMBERS[late] if late < 10 else late} ran late, after midnight."
    if start > checks[0]["day"]:
        ground += " Older acts are in the list below."
    when = f"Last check: {long_day(at.date())}, {at:%H:%M} German time."
    news = f"{count(today, 'new act')} that day." if today else "Nothing new that day."
    shown = []
    kept = examples()
    for act in acts:
        published = date.fromisoformat(act["published"])
        number = act["act"].split("/")[1]
        example = number if number in kept and kept[number]["act"] == act["act"] else ""
        shown.append(act | {"published": day_name(published), "example": example})
    for example in kept.values():
        if REAL_NAMES:
            example["who"] = example["brand"]
        example["steps"] = saved_steps(example)
    first = date.fromisoformat(checks[0]["day"])
    if paused:
        said = f"Daily checking has paused. {when}"
    elif old:
        said = f"This list ends on {long_day(at.date())}. The newer part can't be loaded right now."
    else:
        said = f"{when} {news}"
    return {
        "looks": f"This desk looks for new EU import duties{'' if paused else ' every day'}.",
        "count": f"{count(len(acts), 'new act')} in {count(len(checks), 'check')}",
        "since": f"since {first.day} {first:%B}",
        "legend": _legend(acts),
        "last": said,
        "board": f"Found up to {long_day(at.date())}" if old else "New from the EU",
        "lead": _lead(acts, same_day),
        "ground": ground,
        "bays": bays,
        "acts": shown,
        "examples": kept,
        "real": REAL_NAMES,
    }


# ------------------------------------------------------------------ one read, step by step

STEPS = [
    "Fetch the act from the EU catalogue",
    "Python reads the duty table",
    "An AI model reads the same act on its own",
    "Every quote is looked up in the act",
    "Compare the two reads",
]
RESULT = {
    "agree": "Both reads agree. Accepted.",
    "reg": "Both found no rate. Registered: duty may be collected later.",
    "person": "Python has no result, so there is nothing to compare. Needs a person.",
}
KIND = {"accepted": "agree", "registered": "reg", "to_person": "person"}
AT_STEP = {"waiting": 0, "fetched": 1, "python_read": 2, "ai_reading": 2}


def _plan(act: str, said: list[str], took: str, ends: list[str]) -> list[dict]:
    said = [f"Act {act}, in English", *said]
    times = ["", "", took, "", ""]
    return [
        {"name": name, "said": words, "took": time, "end": end}
        for name, words, time, end in zip(STEPS, said, times, ends, strict=True)
    ]


def saved_steps(example: dict) -> list[dict]:
    """
    The five steps of the saved read of one example.
    """
    n, kind = example["quotesFound"], example["kind"]
    said = [example["py"], example["ai"], f"{n} of {n} found, word for word", RESULT[kind]]
    end = "warn" if kind == "person" else "done"
    return _plan(example["act"], said, f"{example['secs']} s", ["done", end, "done", "done", end])


def new_steps(read: stage_reads.Read, example: dict) -> dict:
    """
    A read a visitor asked for: how far it is, and what each step found.
    """
    stopped = read.fetched is not None and read.fetched.refusal is not None
    if read.verdict is None:
        # no seconds here: the page counts them, so nothing is sent while nothing changes
        steps = _plan(example["act"], [example["py"], "", "", ""], "", ["done"] * 5)
        steps[1]["end"] = "warn" if stopped else "done"
        done, failed = AT_STEP.get(read.stage, 0), read.stage == "failed"
        return {"done": done, "steps": steps, "failed": read.reason if failed else ""}

    if read.saved:
        steps = saved_steps(example)
        done = {"done": 5, "steps": steps, "kind": example["kind"], "failed": ""}
        return done | {"saved": True, "why": read.reason or "the free AI models gave no answer"}

    v, kind = read.verdict, KIND[read.verdict.status]
    quotes = f"{v.tally.quotes_found} of {v.tally.quotes} found, word for word"
    ai, result = example["ai"], RESULT[kind]
    if kind == "person" and not stopped:
        no_answer = v.outcome.extraction is None
        ai = "Gave no usable answer" if no_answer else "Did not find the same rates as Python"
        result = "The two reads differ. Needs a person."
    end = "warn" if kind == "person" else "done"
    ends = ["done", "warn" if stopped else "done", "done", "done", end]
    return {
        "done": 5,
        "steps": _plan(
            example["act"], [example["py"], ai, quotes, result], f"{read.seconds:.0f} s", ends
        ),
        "kind": kind,
        "model": getattr(v.outcome.extraction, "model", None) or "",
        "saved": False,
        "failed": "",
    }
