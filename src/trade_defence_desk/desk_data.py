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
from functools import cache
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx

PAGE = Path(__file__).with_name("desk_page")
SAVED_RUNS = PAGE / "saved_runs.json"
FEED = PAGE / "feed.json"  # the copy in the repository, if the newer one cannot be reached
ONLINE = "https://raw.githubusercontent.com/AminAlAit/trade-defence-desk/desk-data/feed.json"
REAL_NAMES = False  # True: the importers of the examples carry their "brand" name
FRESH, RETRY = 600, 30  # seconds until the online record is asked for again; after a failure
PAUSED = timedelta(days=3)  # without a check for this long, the page says checking has paused
BERLIN = ZoneInfo("Europe/Berlin")
QUIET = 14  # days without a new act that get a place of their own on the quay
FULL = 6  # days with new acts on the quay; older ones are only in the list
STACK = 4  # containers on top of each other
GAP = "\N{NO-BREAK SPACE}"  # 66 360: a comma there looks like cents to some readers
TEST = {"right": 1, "wrong": 2, "person": 16}  # acts in our test, docs/10_EVALUATION.md
PHONE = {"full": 1, "none": 0.25, "none rest": 0, "tail": 1.5, "tail on": 1.5}  # width of a place
PHONE_FULL = 7.5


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
    the online one every ten minutes, and keeps the last good one when that fails. Only the first
    visitor waits for the online one. Later it is asked for behind the page.
    """

    def __init__(self) -> None:
        self.feed = json.loads(FEED.read_text(encoding="utf-8"))
        self.reached = False  # the online record was there at least once
        self._next = 0.0
        self._lock = threading.Lock()

    def get(self) -> dict:
        if time.monotonic() >= self._next:
            if self._next == 0.0:
                self._ask()
            elif not self._lock.locked():
                threading.Thread(target=self._ask, daemon=True).start()
        return self.feed

    def _ask(self) -> None:
        with self._lock:
            if time.monotonic() < self._next:  # another visitor was faster
                return
            online = _online()
            if online is not None:
                self.reached = True
                self.feed = max(online, self.feed, key=lambda feed: feed["checks"][-1]["at"])
            self._next = time.monotonic() + (RETRY if online is None else FRESH)


def examples() -> dict[str, dict]:
    return json.loads((PAGE / "examples.json").read_text(encoding="utf-8"))


def german(at: str) -> datetime:
    return datetime.fromisoformat(at).astimezone(BERLIN)


def day_name(day: date) -> str:
    return f"{day.day} {day:%b}"


def long_day(day: date) -> str:
    return f"{day.day} {day:%B %Y}"


def count(n: int, word: str) -> str:
    return f"{n:,} {word}".replace(",", GAP) + ("" if n == 1 else "s")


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
        ("agree", agree, f"{agree} where both agree, not checked by a person"),
        ("person", person, f"{person} {'needs' if person == 1 else 'need'} a person"),
        ("none", none, f"{none} {'sets' if none == 1 else 'set'} no rate"),
    ]
    return [{"kind": kind, "text": text} for kind, n, text in parts if n]


def is_over(act: dict, today: date) -> bool:
    return bool(act.get("end")) and date.fromisoformat(act["end"]) < today


def over(act: dict, today: date) -> str:
    """
    The line in the list for an act that is over. Its refunds can still matter.
    """
    if not is_over(act, today):
        return ""
    return "No longer in force" + (", but refunds are possible" if act.get("refund") else "")


def in_force(act: dict, today: date) -> list[str]:
    """
    From when an act is in force, and until when if that is over.
    """
    if not act.get("start"):
        return ["In force", ""]
    start = date.fromisoformat(act["start"])
    if is_over(act, today):
        return ["Was in force", f"{long_day(start)} to {long_day(date.fromisoformat(act['end']))}"]
    return ["In force", f"{'From' if start > today else 'Since'} {long_day(start)}"]


def _facts(act: dict, today: date) -> list[list[str]]:
    """
    The facts of an opened act. The record has them only for acts Python could split.
    """
    codes = act.get("codes") or []
    part = " (ex = only part of the code)" if any(c.startswith("ex ") for c in codes) else ""
    facts = [
        in_force(act, today),
        ["Rates count from", act.get("counts_from", "")],
        [
            "Refund",
            "Customs pays back what was paid too much, on request" if act.get("refund") else "",
        ],
        ["Customs codes", ", ".join(codes) + part],
    ]
    return [[name, value] for name, value in facts if value]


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
    bays, start = quay(checks, acts)

    ground = "Each box is one new act, above the day the app found it. "
    ground += "Notices of new investigations are not listed."
    if start > checks[0]["day"]:
        ground += " Older acts are in the list below."
    when = f"Last check: {day_name(at.date())}, {at:%H:%M}"
    shown = []
    today = german(now.isoformat()).date()
    kept = examples()
    for act in acts:
        published = date.fromisoformat(act["published"])
        number = act["act"].split("/")[1]
        example = number if number in kept and kept[number]["act"] == act["act"] else ""
        shown.append(
            act
            | {"published": day_name(published), "example": example, "over": over(act, today)}
            | {"facts": _facts(act, today), "table": act.get("table", [])}
        )
    for number, example in kept.items():
        if REAL_NAMES:
            example["who"] = example["brand"]
        example["run"] = in_short(saved_runs()[number])
    first = date.fromisoformat(checks[0]["day"])
    if paused:
        said = f"Daily checking has paused. {when}"
    elif old:
        said = f"This list ends on {long_day(at.date())}. The newer part can't be loaded right now."
    else:
        said = when
    return {
        "looks": f"This app looks for new EU import duties{'' if paused else ' every day'}.",
        "count": count(len(acts), "new act"),
        "since": f"found since {first.day} {first:%B}",
        "legend": _legend(acts),
        "last": said,
        "board": f"Found up to {long_day(at.date())}" if old else "New acts",
        "ground": ground,
        "bays": bays,
        "acts": shown,
        "examples": kept,
        "real": REAL_NAMES,
        "test": TEST,
    }


# ------------------------------------------------------------------ one read, step by step

STEPS = [
    "Get the act from the EU",
    "Python reads the duty table",
    "An AI model reads the act on its own",
    "Check if the AI's quotes are in the act",
    "Compare the two results",
]
KIND = {"accepted": "agree", "registered": "reg", "to_person": "person"}
AT_STEP = {"waiting": 0, "fetched": 1, "python_read": 2, "ai_reading": 2}


@cache
def saved_runs() -> dict[str, dict]:
    """
    The saved read of each example, with what is behind each step. desk_runs.py writes the file.
    """
    return json.loads(SAVED_RUNS.read_text(encoding="utf-8"))


def in_short(run: dict) -> dict:
    """
    A read without the details, for the case that the app stops answering.
    """
    return run | {"steps": [s | {"more": None} for s in run["steps"]]}
