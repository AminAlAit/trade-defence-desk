"""
Keeps the desk page's record up to date: every daily check, and every new act read twice.
.github/workflows/feed.yaml runs it after the daily job. By hand:
uv run python -m trade_defence_desk.desk_feed feed.json
Without a key for the free AI models it still records the checks and what Python read.
"""

from __future__ import annotations

import json
import os
import re
import sys
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx

from trade_defence_desk import demo, free_reads, ingest, stage
from trade_defence_desk.countries import CODES, codes_in
from trade_defence_desk.desk_data import count, day_name, german
from trade_defence_desk.triage import triage

RUNS = "https://api.github.com/repos/AminAlAit/trade-defence-desk/actions/workflows/daily.yaml/runs"
PLANNED = timedelta(hours=6, minutes=30)  # the daily job is planned for 06:30 UTC
LOOK_BACK = 10  # days; the catalogue sometimes lists an act days after its date
PATIENCE = 240.0  # seconds for one answer of the free AI models
TRIES = 3  # checks in which an act without an AI answer is read again
NO_ANSWER = "No AI answer yet"
ACT = re.compile(r"3\d{4}[RD]\d{4}")
SHORT = {"CN": "China", "KR": "South Korea", "RU": "Russia", "US": "the United States"}

DID = {
    "registration": "Registers imports, no rate yet",
    "initiation": "Opens an investigation",
    "provisional": "Sets a provisional {} duty",
    "definitive": "Sets an {} duty",
    "definitive_expiry_review": "Keeps a duty after a review",
    "extension": "Extends a duty",
    "amendment": "Changes an older duty",
    "correction": "Corrects an older act",
    "repeal": "Ends a duty",
    "termination": "Ends a case without a duty",
    "undertaking": "Accepts a price promise",
    "exemption": "Changes which companies a duty covers",
    "safeguard": "Sets a safeguard measure",
    "other": "Does something else",
}
SORTED = {
    "registration": "a registration",
    "initiation": "a new investigation",
    "provisional": "a provisional duty",
    "definitive": "a new duty",
    "definitive_expiry_review": "a duty kept after a review",
    "amendment": "a change to an older act",
}
# what the parser says when it stops, and the same in plain words
STOPPED = [
    (
        "not all company names",
        "Group in the table",
        "Python found a group of companies where it expects single producers. "
        "It stopped instead of guessing.",
    ),
    (
        "with two rates",
        "Two duties in one act",
        "The act gives the same producer two rates. The desk cannot read such a table yet.",
    ),
    (
        "See Annex",
        "Annex not found",
        "The table points to an annex, a list at the end of the act, and Python could not find it.",
    ),
    (
        "no rate was read",
        "No rate to read",
        "The act names a duty, but Python found no rate in it.",
    ),
    (
        "several origins",
        "Several countries",
        "The act covers several countries, and Python could not tell which rate belongs to which.",
    ),
]
UNREADABLE = (
    "Act not readable",
    "Python could not read how this act is built. It stopped instead of guessing.",
)


# ------------------------------------------------------------------ the checks


def planned_day(started: str) -> str:
    """
    The day a run was planned for. GitHub starts some runs late, even after midnight.
    """
    return (datetime.fromisoformat(started) - PLANNED).date().isoformat()


def new_checks(client: httpx.Client, last_day: str) -> list[dict]:
    """
    The daily job's good runs after the last recorded day, one for each day.
    """
    token = os.environ.get("GITHUB_TOKEN")
    headers = {"Authorization": f"Bearer {token}"} if token else {}
    response = client.get(RUNS, params={"status": "success", "per_page": 100}, headers=headers)
    response.raise_for_status()
    started = sorted(run["run_started_at"] for run in response.json()["workflow_runs"])
    first: dict[str, str] = {}
    for at in started:
        first.setdefault(planned_day(at), at)
    return [{"day": day, "at": at} for day, at in sorted(first.items()) if day > last_day]


# ------------------------------------------------------------------ one act


def act_number(celex: str) -> str:
    return f"{celex[1:5]}/{int(celex[6:])}"


def goods_and_origins(title: str) -> tuple[str, str]:
    """
    What the act is about, from its title: ("Lysine", "China").
    """
    found = re.search(
        r"imports of (?P<goods>.+?) (?:originating in|consigned from) (?P<rest>.+)", title
    )
    if not found:
        return "An act without a product in its title", ""
    goods = re.sub(r"^(certain|some) ", "", found["goods"])
    rest = re.split(
        r" (?:as extended|following|subject|pursuant|with a view|whether)", found["rest"]
    )
    names = sorted(SHORT.get(code, CODES[code][0]) for code in codes_in(rest[0]))
    origins = " and ".join([", ".join(names[:-1]), names[-1]] if len(names) > 1 else names)
    return goods[0].upper() + goods[1:], origins


def plain_rate(rate: str) -> str:
    """
    A rate as the page writes it: "28,8 %" is "28.8%". Any other text stays as it is.
    """
    found = re.fullmatch(r"(\d+)(?:[.,](\d+))?\s*%", rate.strip())
    return f"{found[1]}.{found[2]}%" if found and found[2] else re.sub(r"\s+%", "%", rate)


def rates_in_short(rates: list[str]) -> str:
    """
    One or two rates as they are, more of them as a range.
    """
    different = list(dict.fromkeys(rates))
    if len(different) <= 2:
        return " and ".join(different)
    if all(re.fullmatch(r"[\d.]+%", r) for r in different):
        by_size = sorted(different, key=lambda r: float(r[:-1]))
        return f"{by_size[0]} to {by_size[-1]}"
    return count(len(different), "different rate")


def stopped(refusal: str) -> tuple[str, str]:
    for words, brief, why in STOPPED:
        if words in refusal:
            return brief, why
    return UNREADABLE


def compare(act: demo.Act, act_type: str, rates: list[str], answer: dict | None) -> dict:
    """
    What the page says after both reads: the kind, a short result and the reason.
    """
    outcome = demo.check(act, answer)
    lines = count(len(rates), "line") + " of rates"
    if outcome.extraction is None:
        why = f"Python read {lines}. The free AI models gave no usable answer."
        return {"kind": "person", "brief": NO_ANSWER, "why": why}
    if not outcome.accepted:
        why = "The two reads do not match line by line, so a person reads this act."
        return {"kind": "person", "brief": "The two reads do not match", "why": why}
    if not rates:
        kind = "reg" if act_type == "registration" else "none"
        return {"kind": kind, "brief": "Both found no rate", "why": "Both reads found no rate."}
    brief = rates_in_short(rates)
    why = (
        f"Python and the AI model found the same {lines}: {brief}. No person has checked them yet."
    )
    return {"kind": "agree", "brief": f"{brief}, not yet checked", "why": why}


def read_act(celex: str, raw: bytes, act_type: str, ask=free_reads.read) -> tuple[dict, list[str]]:
    """
    Both reads of one act: the result, and what to write in the desk's diary.
    """
    try:
        fetched = stage.read_act(celex, raw)
        refusal = fetched.refusal
    except Exception as e:  # any crash: a person reads the act
        fetched, refusal = None, str(e)
    if fetched is None or refusal:
        brief, why = stopped(refusal or "")
        return {"kind": "person", "brief": brief, "why": why}, [
            f"Python stopped: {brief[0].lower()}{brief[1:]}",
            "Marked: needs a person",
        ]
    rates = [plain_rate(row["rate"]) for row in stage.python_table(fetched)]
    diary = [
        f"Python read {count(len(rates), 'line')} of rates" if rates else "Python found no rate"
    ]
    try:
        answer = ask(fetched, timeout=PATIENCE)
        seconds = answer["latency_ms"] / 1000
        diary.append(f"The AI model {answer['model']} read the act in {seconds:.0f} seconds")
    except Exception as e:  # the act stays with a person, and the next check asks again
        print(celex, "no AI answer:", type(e).__name__)
        answer = None
        diary.append("The free AI models gave no answer")
    result = compare(fetched.act, act_type, rates, answer)
    last = "Both reads agree" if result["kind"] != "person" else "Marked: needs a person"
    return result, [*diary, last]


def published_on(raw: bytes, number: str, otherwise: date) -> date:
    """
    The day in the act's Official Journal header.
    """
    text = re.sub(r"<[^>]+>|\s+", " ", raw[:20000].decode("utf-8", "replace"))
    found = re.search(rf"{number}\s+(\d\d?)\.(\d\d?)\.(\d{{4}})", text)
    return date(int(found[3]), int(found[2]), int(found[1])) if found else otherwise


def entry(doc: ingest.FoundDocument, raw: bytes, checks: list[dict], ask=free_reads.read) -> dict:
    """
    A new act as the page lists it, at the first of the new checks since its publication.
    Nothing when it is newer than all checks: the next one finds it.
    """
    number = act_number(doc.celex)
    sort = triage(doc.celex, doc.title)
    goods, origins = goods_and_origins(doc.title)
    duty = "anti-subsidy" if "countervailing" in doc.title else "anti-dumping"
    did = DID[sort.act_type].format(duty)
    if sort.rule == "reimposing":
        did = "Sets a duty again after a court ruling"
    published = published_on(raw, number, doc.date_document)
    check = next((c for c in checks if c["day"] >= published.isoformat()), None)
    if check is None:
        return {}
    result, diary = read_act(doc.celex, raw, sort.act_type, ask)
    at, today = german(check["at"]), day_name(german(datetime.now(UTC).isoformat()).date())
    words = SORTED.get(sort.act_type, "another kind of act")
    if sort.confidence == "low":
        words += ", low confidence"
    found = f"{day_name(at.date())}, {at:%H:%M}"
    return {
        "act": number,
        "celex": doc.celex,
        "published": published.isoformat(),
        "found": check["day"],
        "goods": goods,
        "from": origins,
        "did": did,
        **result,
        "diary": [
            [found, "Found and downloaded"],
            [found, f"Sorted as {words}"],
            *([today, line] for line in diary),
        ],
    }


# ------------------------------------------------------------------ the update


def ask_again(act: dict, client: httpx.Client, ask=free_reads.read) -> None:
    """
    Another try for an act the AI models gave no answer for.
    """
    celex = act["celex"]
    act_type = "registration" if act["did"] == DID["registration"] else ""
    result, diary = read_act(celex, ingest.download_text(client, celex), act_type, ask)
    today = day_name(german(datetime.now(UTC).isoformat()).date())
    act.update(result, tries=act.get("tries", 1) + 1)
    act["diary"] += [[today, line] for line in diary[1:]]


def update(feed: dict, client: httpx.Client, ask=free_reads.read) -> str:
    """
    Add the checks and acts since the last update. One line on what is new.
    """
    since = date.fromisoformat(feed["checks"][-1]["day"]) - timedelta(days=LOOK_BACK)
    start = max(since, date.fromisoformat(feed["checks"][0]["day"]))
    checks = new_checks(client, feed["checks"][-1]["day"])
    feed["checks"] += checks
    for act in feed["acts"]:
        if act["brief"] == NO_ANSWER and act.get("tries", 1) < TRIES:
            try:
                ask_again(act, client, ask)
            except httpx.HTTPError as e:
                print(act["celex"], "not read again:", type(e).__name__)
    known = {act["act"] for act in feed["acts"]}
    end = german(feed["checks"][-1]["at"]).date()
    added = 0
    for doc in ingest.find_documents(client, start, end):
        # acts only: a notice or a correction of an act has another kind of number
        if not ACT.fullmatch(doc.celex) or act_number(doc.celex) in known:
            continue
        try:
            raw = ingest.download_text(client, doc.celex)
        except Exception as e:  # the next check asks for it again
            print(doc.celex, "not downloaded:", type(e).__name__)
            continue
        if new := entry(doc, raw, checks or feed["checks"][-1:], ask):
            feed["acts"].append(new)
            added += 1
    feed["acts"].sort(key=lambda a: (a["published"], a["act"]), reverse=True)
    return f"{count(len(checks), 'new check')}, {count(added, 'new act')}"


def main(argv: list[str]) -> int:
    path = Path(argv[0])
    feed = json.loads(path.read_text(encoding="utf-8"))
    with httpx.Client(timeout=60) as client:
        print(update(feed, client))
    text = json.dumps(feed, indent=1, ensure_ascii=False) + "\n"
    path.write_text(text, encoding="utf-8", newline="\n")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
