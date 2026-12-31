"""
One read of an act as the reading window shows it: five steps, and behind each step what it is
based on. It all comes from the read itself. No Streamlit here.
After new saved reads: uv run python -m trade_defence_desk.desk_runs
"""

from __future__ import annotations

import json
import threading
from collections import deque
from datetime import UTC, date, datetime

from trade_defence_desk import (
    demo,
    desk_data,
    desk_feed,
    extract,
    free_reads,
    stage,
    stage_reads,
    verify,
)

KEPT = 5  # new reads of each act that can be opened again
ONLY_REGISTERS = "Neither found a rate. A duty set later can also be charged on these imports."
# why a quote did not pass: part of the message of verify.quote_gate, and what the page says
NOT_PASSED = [
    ("is empty", "The value or its quote is empty"),
    ("not word for word", "Not word for word in the part of the act it names"),
    ("was not given", "It names a part the act does not have"),
    ("not inside its quote", "The value is not in this quote"),
    ("does not look like", "The value has the wrong form"),
    ("is not in the CN", "The code is not in the EU's list of goods codes"),
]


def details(**what) -> dict:
    """
    What opens behind a step: facts, a table, quotes and a text as it came.
    """
    return {"facts": [], "head": [], "rows": [], "quotes": [], "raw": "", "link": ""} | what


def step(name: str, said: str = "", took: str = "", end: str = "done", more=None) -> dict:
    return {"name": name, "said": said, "took": took, "end": end, "more": more}


def rate_of(row) -> str:
    return desk_feed.plain_rate(demo.rate_label(row).replace("\u00a0", " "))


def producer(row) -> str:
    if row.category == "country_wide":
        return "All imports"
    if row.names:
        return " / ".join(row.names)
    return "All other imports" if row.category == "residual" else "Other producers"


def words(sections) -> int:
    return sum(len(s.text.split()) for s in sections)


# ------------------------------------------------------------------ the five steps


def _which(f: stage.Fetched, rates: list[str]) -> str:
    """
    The duty that rates of an act with two duties belong to: the article that has them all.
    """
    for s in f.act.sections:
        if s.kind == "article" and all(r.strip(" %").replace(".", ",") in s.text for r in rates):
            return "Anti-subsidy" if "countervailing" in s.text else "Anti-dumping"
    return ""


def _fetch(act: str, f: stage.Fetched) -> dict:
    size = len(f.act.raw) / 1024
    took = f"{f.seconds:.1f} s" if f.seconds >= 0.05 else ""
    facts = [
        ["Title", f.title],
        ["Length", f"{desk_data.count(words(f.act.sections), 'word')}, {size:.0f} KB"],
    ]
    if not took:
        facts.append(["Download", "Kept from a read less than ten minutes ago"])
    said = f"Act {act}, {desk_data.count(words(f.act.sections), 'word')}"
    return step(desk_data.STEPS[0], said, took, more=details(facts=facts, link=act))


def _python(f: stage.Fetched) -> dict:
    name = desk_data.STEPS[1]
    if f.refusal is not None:
        short, why = next(
            ((short, why) for part, short, why in desk_feed.STOPPED if part in f.refusal),
            ("The table has a form it can't read", ""),
        )
        facts = [["Why", why]] if why else []
        facts.append(["Python's message", f.refusal])
        return step(
            name, f"Stopped: {short[0].lower()}{short[1:]}", "", "warn", details(facts=facts)
        )
    rows = [[producer(r), rate_of(r)] for r in f.rows]
    if not rows:
        facts = [["Result", "The act has no table with rates"]]
        return step(name, "No duty table in this act", more=details(facts=facts))
    return step(
        name,
        f"{desk_data.count(len(rows), 'rate')} found",
        more=details(head=["Producer", "Rate"], rows=rows),
    )


def _ai(f: stage.Fetched, answer: dict, day: str) -> dict:
    name = desk_data.STEPS[2]
    given, whole = len(extract.act_text(f.act.sections).split()), words(f.act.sections)
    text = f"{given:,} of the {whole:,} words".replace(",", desk_data.GAP)
    parts = "the title, the articles and the annexes"
    facts = [["AI model", answer["model"]], ["Text it got", f"{text}: {parts}"]]
    if answer.get("requests", 1) > 1:
        facts.append(["Tries", str(answer["requests"])])
    raw = json.dumps(answer.get("reading"), indent=1, ensure_ascii=False)
    try:
        found = [[producer(r), rate_of(r)] for r in extract.to_extraction(answer).duty_rows]
    except ValueError:
        return step(name, "No usable answer", "", "warn", details(facts=facts, raw=raw))
    half = "with two rates" in (f.refusal or "") and 0 < len({n for n, _ in found}) == len(found)
    head = ["Producer", "Rate"] if found else []
    if half:
        why = "The act sets two duties for each producer. The AI model gave only one rate for each."
        facts.append(["Missing", why])
        if duty := _which(f, [rate for _, rate in found]):
            head = ["Producer", f"{duty} rate only"]
    more = details(facts=facts, head=head, rows=found, raw=raw)
    rates = desk_data.count(len(found), "rate") if found else "no rate"
    if day:  # the AI models gave no new answer, so this part is an older one
        said = f"No new answer. On {day}, {answer['model']} found {rates}."
        return step(name, said, "", "warn", more)
    said = f"{rates[0].upper()}{rates[1:]} found"
    said += ", one of two for each producer" if half else f". It got {text}."
    took = f"{answer['latency_ms'] / 1000:.0f} s"
    return step(name, said, took, "warn" if half else "done", more)


def _quotes(f: stage.Fetched, v: stage.Verdict) -> dict:
    name = desk_data.STEPS[3]
    if not v.tally.quotes:
        return step(name, "No quotes to look up", "", "warn")
    seen: dict[tuple, int] = {}
    for c in v.outcome.checks:
        if c.quote:
            place = f.act.place(c.section_id) if c.section_id else ""
            why = next((why for part, why in NOT_PASSED if part in c.detail), c.detail)
            key = (c.status == "quote_found", c.quote, place, why)
            seen[key] = seen.get(key, 0) + 1
    quotes = [
        {
            "ok": ok,
            "text": text,
            "why": why,
            "place": place[:1].upper() + place[1:] + (f", used {n} times" if n > 1 else ""),
        }
        for (ok, text, place, why), n in seen.items()
    ]
    all_there = v.tally.quotes_found == v.tally.quotes
    said = f"{v.tally.quotes_found} of {v.tally.quotes} "
    left = v.tally.quotes - v.tally.quotes_found
    said += "are in the act, word for word" if all_there else f"passed, {left} did not"
    if f.rows or f.refusal is not None:
        said += ". They don't cover the rates."
    return step(name, said, "", "done" if all_there else "warn", details(quotes=quotes))


def _ai_side(mine, twins: list, same: bool) -> list[str]:
    """
    What the AI model has for one row of Python's table, and whether it is the same.
    """
    if not twins:
        return ["None", "Differs"]
    rates = " and ".join(rate_of(t) for t in twins)
    if same:
        return [rates, "Same"]
    if len(twins) > 1:
        return [rates, "Listed twice"]
    if rates != rate_of(mine):
        return [rates, "Differs"]
    if not verify.same_names(mine.names, twins[0].names):
        return [f"{rates} for {producer(twins[0])}", "Other name"]
    return [rates, "Not a plain rate"]


def _result(f: stage.Fetched, v: stage.Verdict, answer: dict, kind: str) -> dict:
    name = desk_data.STEPS[4]
    try:
        theirs = extract.to_extraction(answer).duty_rows
    except ValueError:
        return step(name, "Nothing to compare. Needs a person.", "", "warn")
    if f.refusal is not None or v.outcome.extraction is None:
        said = (
            f"Python has no result to compare with the AI's {desk_data.count(len(theirs), 'rate')}."
        )
        return step(name, f"{said} Needs a person.", "", "warn")
    if kind == "reg":
        return step(name, ONLY_REGISTERS)
    by_key: dict[str, list] = {}
    for r in theirs:
        by_key.setdefault(verify._key(r), []).append(r)
    rows = []
    for view, mine in zip(v.rows, v.outcome.extraction.duty_rows, strict=True):
        side = _ai_side(mine, by_key.pop(verify._key(mine), []), view.accepted)
        rows.append([producer(mine), rate_of(mine), *side])
    rows += [[producer(r), "None", rate_of(r), "Differs"] for left in by_key.values() for r in left]
    more = details(head=["Producer", "Python", "AI", "Result"], rows=rows)
    if kind == "person":
        passed = sum(r[3] == "Same" for r in rows)
        said = f"{passed} of {desk_data.count(len(rows), 'row')} passed. Needs a person."
        return step(name, said, "", "warn", more)
    found = [r[1] for r in rows]
    same = desk_feed.rates_in_short(found) if len(found) < 3 else f"the same {len(found)} rates"
    said = f"Both read {same}. Accepted, but it can still be wrong."
    return step(name, said, more=more)


# ------------------------------------------------------------------ one read


def _no_long_dashes(run: dict) -> dict:
    """
    The acts use long dashes, the page never shows one.
    """
    text = json.dumps(run, ensure_ascii=False)
    return json.loads(text.replace("\N{EM DASH}", "-").replace("\N{EN DASH}", "-"))


def run(read: stage_reads.Read, act: str) -> dict:
    """
    How far a read is, and what each step found.
    """
    at = desk_data.german(datetime.fromtimestamp(read.finished or read.started, UTC).isoformat())
    out = {
        "id": str(read.attempt),
        "at": f"{desk_data.day_name(at.date())}, {at:%H:%M}",
        "done": desk_data.AT_STEP.get(read.stage, 0),
        "steps": [step(name) for name in desk_data.STEPS],
        "failed": read.reason if read.stage == "failed" else "",
        "saved": read.saved,  # the day of an older answer, if there was no new one
        "why": read.reason if read.saved else "",
        "secs": round(read.seconds),
    }
    if out["done"] > 0:
        out["steps"][0]["said"] = f"Act {act}"
    if f := read.fetched:
        out["steps"][:2] = [_fetch(act, f), _python(f)]
    if read.heard and read.verdict is None:
        out["heard"] = read.heard
    if read.verdict is None or f is None or read.answer is None:
        return out
    v, kind = read.verdict, desk_data.KIND[read.verdict.status]
    out["steps"][2:] = [
        _ai(f, read.answer, read.saved),
        _quotes(f, v),
        _result(f, v, read.answer, kind),
    ]
    return _no_long_dashes(out | {"done": 5, "kind": kind, "model": read.answer["model"]})


def _line(run: dict) -> dict:
    """
    One line in the list of earlier results.
    """
    how = f"{run.get('model')}, {run['secs']} s"
    if run["saved"] or run["failed"]:
        how = f"No answer after {run['secs']} s"
    return {"id": run["id"], "at": run["at"], "how": how, "kind": run.get("kind", "")} | (
        {"kind": ""} if run["saved"] else {}
    )


class Runs:
    """
    The last new reads of each act, so a visitor can open one again. A restart empties it.
    """

    def __init__(self) -> None:
        self._runs: dict[str, deque] = {}
        self._lock = threading.Lock()

    def of(self, read: stage_reads.Read, number: str, act: str) -> dict:
        """
        The read as the page shows it. A finished one is worked out once, then kept.
        """
        with self._lock:
            kept = self._runs.setdefault(number, deque(maxlen=KEPT))
            for one in kept:
                if one["id"] == str(read.attempt):
                    return one
            new = run(read, act)
            # with no new reads left today, nobody asked an AI model
            if (new["done"] >= 5 or new["failed"]) and new["why"] != stage_reads.USED_UP:
                kept.appendleft(new)
            return new

    def get(self, number: str, run_id: str) -> dict | None:
        with self._lock:
            return next((r for r in self._runs.get(number, ()) if r["id"] == run_id), None)

    def newest(self, number: str) -> str:
        """
        The newest read with an answer of its own, or the saved one.
        """
        with self._lock:
            good = (r["id"] for r in self._runs.get(number, ()) if "kind" in r and not r["saved"])
            return next(good, "saved")

    def past(self, number: str) -> list[dict]:
        """
        One line for each kept read, the newest first.
        """
        with self._lock:
            return [_line(r) for r in self._runs.get(number, ())]


def saved_run(celex: str, raw: bytes) -> dict:
    """
    The saved read of one act, worked out from its saved answer and the text of the act.
    """
    number = celex[-4:]
    example = desk_data.examples()[number]
    kept = json.loads((free_reads.SAVED / f"{celex}.json").read_text(encoding="utf-8"))
    answer = kept["answer"]
    f = stage.prepare(celex, raw)
    company = stage.guard(celex).company
    seconds = answer["latency_ms"] / 1000
    verdict = stage.verdict(company, f, answer)
    read = stage_reads.Read(
        celex, company, "done", 0.0, 0, f, verdict, finished=seconds, answer=answer
    )
    done = run(read, example["act"])
    day = date.fromisoformat(kept["read_on"])
    done["steps"][0]["more"]["facts"] = done["steps"][0]["more"]["facts"][:2]  # no download here
    at = desk_data.day_name(day)
    return done | {"id": "saved", "at": at, "how": _line(done)["how"]}


def main() -> int:
    runs = {celex[-4:]: saved_run(celex, stage.fetch(celex)) for celex in stage.all_acts()}
    text = json.dumps(runs, indent=1, ensure_ascii=False) + "\n"
    desk_data.SAVED_RUNS.write_text(text, encoding="utf-8", newline="\n")
    print("\n".join(f"{n}: {r['steps'][4]['said']}" for n, r in runs.items()))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
