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
import time
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from pathlib import Path

import httpx

from trade_defence_desk import demo, extract, free_reads, ingest, stage, stage_reads
from trade_defence_desk.countries import CODES, codes_in
from trade_defence_desk.desk_data import count, day_name, german, long_day, page
from trade_defence_desk.drafts import cn_codes
from trade_defence_desk.triage import triage

RUNS = "https://api.github.com/repos/AminAlAit/trade-defence-desk/actions/workflows/daily.yaml/runs"
OUR_RUNS = ("schedule", "workflow_dispatch")
PLANNED = timedelta(hours=6, minutes=30)  # the daily job is planned for 06:30 UTC
LOOK_BACK = 45  # days; the catalogue goes by the day of signing, and 2025/4 came out 23 days later
SINCE = date(2026, 12, 4)  # the first check looked back to here; older acts are not news
PAUSES = (60, 240)  # seconds before the catalogue is asked again
PATIENCE = 240.0  # seconds for one answer of the free AI models
AI_TIME = 25 * 60.0  # seconds for all AI reads of one update; the job has 35 minutes
TRIES = 7  # checks in which an act without an AI answer is read again
NO_ANSWER = "No AI answer yet"
NOT_ASKED = "Not read by the AI yet"
CORRECTED = "Corrected by the EU"
SEVERAL = "Several countries"
# from when and until when the EU's catalogue has an act in force
IN_FORCE = """PREFIX cdm: <http://publications.europa.eu/ontology/cdm#>
SELECT ?celex ?start ?end WHERE {
  VALUES ?celex { $acts }
  ?work cdm:resource_legal_id_celex ?celex .
  OPTIONAL { ?work cdm:resource_legal_date_entry-into-force ?start }
  OPTIONAL { ?work cdm:resource_legal_date_end-of-validity ?end }
}"""
NO_END = "9999"  # the catalogue's year for an act without an end
DAY = r"(\d{1,2} \w+ \d{4})"
COUNTS_FROM = re.compile(rf"as follows,? as of {DAY}")
REGISTERED = re.compile(rf"which were registered under .+?applicable as of {DAY}")
EXTENDED = re.compile(
    r"consigned from (?P<land>[^,]+), whether.+?extended duty is the anti-\w+ duty of "
    r"(?P<rate>[\d,]+ ?%).+?TARIC additional code (?P<code>\w{4})",
    re.DOTALL,
)
REFUND = "shall be repaid or remitted"
INVOICE = "valid commercial invoice"
NO_RATE = "no rate was read"  # the parser's words when an act names no rate
ACT = re.compile(r"3\d{4}[RD]\d{4}")
CORRECTION = re.compile(r"(3\d{4}[RD]\d{4})R\(\d+\)")
GOODS = re.compile(
    r"imports of (?P<goods>.+?)"
    r"(?: (?:originating in|consigned from|from(?= the People)) (?P<rest>.+)|$)"
)
UNKNOWN = "Goods not recognised"
SHORT = {"CN": "China", "KR": "South Korea", "RU": "Russia", "US": "the United States"}

DID = {
    "registration": "Registers imports, sets no rate",
    "initiation": "Opens an investigation",
    "provisional": "Sets a provisional {} duty",
    "definitive": "Sets an {} duty",
    "collecting": "Makes the provisional {} duty definitive",
    "definitive_expiry_review": "Keeps a duty after a review",
    "extension": "Extends a duty to more goods or countries",
    "amendment": "Changes an older duty",
    "correction": "Corrects an older act",
    "repeal": "Ends a duty",
    "termination": "Ends an investigation",
    "undertaking": "Accepts a price promise",
    "exemption": "Changes which companies a duty covers",
    "safeguard": "Sets or changes a safeguard measure",
    "other": "Another kind of act",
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
        "Companies listed as a group",
        "Python expects one producer in each row, but found a group of companies. So it stopped.",
    ),
    (
        "with two rates",
        "Two duties in one act",
        "The act gives the same producer two rates. The app can't read such a table yet.",
    ),
    (
        "See Annex",
        "Annex not found",
        "The table points to an annex, a separate list of companies, and Python could not find it. "
        "If the act changes an older act, the list can be in the older one.",
    ),
    (
        NO_RATE,
        "No rate to read",
        "The act mentions a duty, but Python found no rate. Some acts set none.",
    ),
    (
        "several origins",
        SEVERAL,
        "The act covers several countries, and Python could not tell which rate belongs to which.",
    ),
]
ONLY_REGISTERS = {
    "kind": "reg",
    "brief": "Both found no rate",
    "why": "The act only registers imports, so there is no rate yet. "
    "A duty set later can also be charged on these imports.",
}
UNREADABLE = (
    "Act not readable",
    "Python could not read this act, so it stopped.",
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
    runs = response.json()["workflow_runs"]
    # a pull request can bring its own workflow with the same name: its runs do not count
    started = sorted(r["run_started_at"] for r in runs if r["event"] in OUR_RUNS)
    first: dict[str, str] = {}
    for at in started:
        first.setdefault(planned_day(at), at)
    return [{"day": day, "at": at} for day, at in sorted(first.items()) if day > last_day]


# ------------------------------------------------------------------ one act


def _short(day: str) -> str:
    return day_name(date.fromisoformat(day))


def act_number(celex: str) -> str:
    return f"{celex[1:5]}/{int(celex[6:])}"


def countries(text: str) -> str:
    """
    The countries a text names, as a list in words: "China, Indonesia and Taiwan".
    """
    names = [SHORT.get(code, CODES[code][0]) for code in codes_in(text)]
    if "Kosovo" in text:  # the parser does not know it
        names.append("Kosovo")
    names.sort()
    return " and ".join([", ".join(names[:-1]), names[-1]] if len(names) > 1 else names)


def what_the_eu_did(act_type: str, rule: str, title: str) -> str:
    """
    One short sentence on the act, from its kind and its title.
    """
    if rule == "reimposing":
        return "Sets a duty again for some companies, after a court ruling"
    if act_type == "initiation" and "subject to registration" in title:
        return "Opens an investigation and registers imports"
    if act_type == "termination" and re.search("review|circumvent|re-?open", title):
        return "Ends a review. An older duty can still apply"
    if act_type == "definitive" and "definitively collecting the provisional" in title:
        act_type = "collecting"
    return DID[act_type].format("anti-subsidy" if "countervailing" in title else "anti-dumping")


def goods_and_origins(title: str) -> tuple[str, str]:
    """
    What the act is about, from its title: ("Lysine", "China").
    """
    found = GOODS.search(title)
    if not found or "exempted party" in found["goods"]:
        return UNKNOWN, ""
    goods = re.sub(r"^(certain|some) | (following|covered by) .*", "", found["goods"])
    # a country after "and terminating" got no duty: its case ended
    end = r",? (?:as extended|and terminat|following|subject|pursuant|with a view|whether)"
    origins = countries(re.split(end, found["rest"] or "")[0])
    also = re.search(r"as extended to .*?consigned from (.+?),? (?:whether|following)", title)
    if also and (more := countries(also[1])):
        origins += f", or shipped from {more}"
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


def rates_found(rates: list[str]) -> str:
    return "1 rate" if len(rates) == 1 else f"{len(rates)} lines of rates"


def stopped(refusal: str) -> tuple[str, str]:
    for words, brief, why in STOPPED:
        if words in refusal:
            return brief, why
    return UNREADABLE


def _no_match(rows: list, lines: str) -> tuple[str, str]:
    """
    Why two answers do not count as the same: the act can be of a kind the app can't compare.
    """
    if len({row.origin_country for row in rows}) > 1:
        return SEVERAL, (
            f"Python read {lines}. The act covers several countries, and the app can't compare "
            "the two results country by country yet."
        )
    if any(row.rate_pct is None for row in rows):
        return "Not a plain percentage", (
            f"Python read {lines}. Some of them are not percentages, and the app can only "
            "compare percentages."
        )
    return "The two results do not match", "Python and the AI model did not find the same."


def compare(act: demo.Act, act_type: str, rates: list[str], answer: dict | None) -> dict:
    """
    What the page says after both reads: the kind, a short result and the reason.
    """
    outcome = demo.check(act, answer)
    lines = rates_found(rates)
    if outcome.extraction is None:
        why = f"Python read {lines}. The free AI models gave no usable answer."
        return {"kind": "person", "brief": NO_ANSWER, "why": why}
    if not outcome.accepted:
        brief, why = _no_match(outcome.extraction.duty_rows, lines)
        return {"kind": "person", "brief": brief, "why": why}
    if not rates:
        if act_type == "registration":
            return ONLY_REGISTERS
        why = "Python and the AI model both found no rate."
        return {"kind": "none", "brief": "Both found no rate", "why": why}
    same = "rate" if len(rates) == 1 else lines
    return {
        "kind": "agree",
        "brief": f"{rates_in_short(rates)}, not checked by a person",
        "why": f"Python and the AI model found the same {same}.",
    }


def found_no_rate(answer: dict | None) -> bool:
    """
    If the AI model read the act to the end and names no rate.
    """
    try:
        return bool(answer) and not extract.to_extraction(answer).duty_rows
    except ValueError:
        return False


def goods_codes(sections: list) -> list[str]:
    """
    The customs codes of the goods: the CN codes in the first article that names some. "ex" says
    that only a part of the goods under the code is meant.
    """
    lists = (cn_codes(s.text) for s in sections if s.kind == "article")
    found = next(filter(None, lists), [])
    return list(dict.fromkeys(("ex " if c["ex"] else "") + c["code"] for c in found))


def counts_from(sections: list) -> str:
    """
    The day the rates count from, if the act names one. After a court ruling it can be years ago,
    and for imports that customs had registered it can be before the act.
    """
    text = articles(sections)
    if found := COUNTS_FROM.search(text):
        return found[1]
    found = REGISTERED.search(text)
    return f"{found[1]}, for registered imports" if found else ""


def articles(sections: list) -> str:
    return " ".join(s.text for s in sections if s.kind == "article")


def rate_table(fetched: stage.Fetched) -> list[list[str]]:
    """
    Python's lines for the page: producer, rate and TARIC additional code.
    """
    rows, table = fetched.rows, stage.python_table(fetched)
    several = len({row.origin_country for row in rows}) > 1
    lines = []
    for row, line in zip(rows, table, strict=True):
        country = CODES[row.origin_country][0] if several and row.origin_country in CODES else ""
        name = f"{SHORT.get(str(row.origin_country), country)}: " if country else ""
        code = "" if line["code"] == "none" else line["code"]
        lines.append([name + line["company"], plain_rate(line["rate"]), code])
    if lines and (more := EXTENDED.search(articles(fetched.act.sections))):
        lines.append([f"Shipped from {more['land']}", plain_rate(more["rate"]), more["code"]])
    return lines


def read_act(celex: str, raw: bytes, act_type: str, ask=free_reads.read) -> tuple[dict, list[str]]:
    """
    Both reads of one act: the result, and what to write in its diary.
    """
    try:
        fetched = stage.read_act(celex, raw)
        refusal = fetched.refusal
    except Exception as e:  # any crash: a person reads the act
        fetched, refusal = None, str(e)
    result, diary = _both_reads(celex, fetched, refusal, act_type, ask)
    if fetched is None:
        return result, diary
    more = {
        "codes": goods_codes(fetched.act.sections),
        "counts_from": counts_from(fetched.act.sections),
        "table": [] if refusal else rate_table(fetched),
        "refund": REFUND in articles(fetched.act.sections),
        "invoice": INVOICE in articles(fetched.act.sections),
    }
    return result | more, diary


def _both_reads(
    celex: str, fetched: stage.Fetched | None, refusal: str | None, act_type: str, ask: Callable
) -> tuple[dict, list[str]]:
    # a registration names the duty that may come, and the parser looks for a rate in vain
    registers = act_type == "registration" and NO_RATE in (refusal or "")
    if fetched is None or (refusal and not registers):
        brief, why = stopped(refusal or "")
        return {"kind": "person", "brief": brief, "why": why}, [
            f"Python stopped: {brief[0].lower()}{brief[1:]}",
            "Marked: needs a person",
        ]
    rates = [plain_rate(row["rate"]) for row in stage.python_table(fetched)]
    diary = [f"Python read {rates_found(rates)}" if rates else "Python found no rate"]
    result = None
    try:
        answer = ask(fetched, timeout=PATIENCE)
        seconds = answer["latency_ms"] / 1000
        diary.append(f"The AI model {answer['model']} read the act in {seconds:.0f} seconds")
    except stage_reads.NotReached:  # nobody was asked, so the next check asks for the first time
        answer = None
        why = f"Python read {rates_found(rates)}. The AI model has not read the act yet."
        result = {"kind": "person", "brief": NOT_ASKED, "why": why}
        diary.append("The AI model could not be reached")
    except Exception as e:  # the act stays with a person, and the next check asks again
        print(celex, "no AI answer:", type(e).__name__)
        answer = None
        diary.append("The free AI models gave no answer")
    if registers and found_no_rate(answer):
        result = ONLY_REGISTERS
    result = result or compare(fetched.act, act_type, rates, answer)
    last = "Python and AI agree" if result["kind"] != "person" else "Marked: needs a person"
    return result, [*diary, last]


def published_on(raw: bytes, number: str, otherwise: date) -> date:
    """
    The day in the act's Official Journal header.
    """
    text = re.sub(r"<[^>]+>|\s+", " ", raw[:20000].decode("utf-8", "replace"))
    found = re.search(rf"{number}\s+(\d\d?)\.(\d\d?)\.(\d{{4}})", text)
    try:
        return date(int(found[3]), int(found[2]), int(found[1])) if found else otherwise
    except ValueError:  # a misprint such as 31.2.2027
        return otherwise


def entry(doc: ingest.FoundDocument, raw: bytes, checks: list[dict], ask=free_reads.read) -> dict:
    """
    A new act as the page lists it, at the first of the new checks since its publication.
    Nothing when it is newer than all checks: the next one finds it.
    """
    number = act_number(doc.celex)
    sort = triage(doc.celex, doc.title)
    goods, origins = goods_and_origins(doc.title)
    published = published_on(raw, number, doc.date_document)
    check = next((c for c in checks if c["day"] >= published.isoformat()), None)
    if check is None:
        return {}
    result, diary = read_act(doc.celex, raw, sort.act_type, ask)
    at = german(check["at"])
    late = at.date().isoformat() > check["day"]
    words = SORTED.get(sort.act_type, "another kind of act")
    if sort.confidence == "low":
        words += " (not sure)"
    found = f"{day_name(at.date())}, {at:%H:%M}"
    return {
        "act": number,
        "celex": doc.celex,
        "published": published.isoformat(),
        "found": check["day"],
        "goods": goods,
        "from": origins,
        "did": what_the_eu_did(sort.act_type, sort.rule, doc.title),
        **result,
        "tries": int(result["brief"] != NOT_ASKED),
        "diary": [
            [found, "Found" + (f" by the late check of {_short(check['day'])}" if late else "")],
            [found, f"Sorted as {words}"],
            *([today(), line] for line in diary),
        ],
    }


# ------------------------------------------------------------------ the update


def within_reason(ask: Callable) -> Callable:
    """
    The same question to the AI models, but no more of them after a failed connection or when the
    time for one update is over.
    """
    end, down = time.monotonic() + AI_TIME, []

    def asked(fetched: stage.Fetched, timeout: float) -> dict:
        if down or time.monotonic() > end:
            raise stage_reads.NotReached("no more questions in this update")
        try:
            return ask(fetched, timeout=timeout)
        except stage_reads.NotReached:
            down.append(fetched.celex)
            raise

    return asked


def in_force(client: httpx.Client, acts: list[str]) -> dict[str, dict[str, str]]:
    """
    For each act the first and the last day it is in force, as far as the catalogue knows them.
    """
    names = " ".join(f'"{celex}"^^<http://www.w3.org/2001/XMLSchema#string>' for celex in acts)
    response = client.post(
        ingest.SPARQL_URL,
        data={"query": IN_FORCE.replace("$acts", names)},
        headers={"Accept": "application/sparql-results+json"},
        timeout=120,
    )
    response.raise_for_status()
    days: dict[str, dict[str, str]] = {}
    for row in response.json()["results"]["bindings"]:
        act = days.setdefault(row["celex"]["value"], {})
        if start := row.get("start", {}).get("value", "")[:10]:
            act["start"] = min(start, act.get("start", start))
        end = row.get("end", {}).get("value", "")[:10]
        if end and not end.startswith(NO_END):
            act["end"] = max(end, act.get("end", end))
    return days


def today() -> str:
    return day_name(german(datetime.now(UTC).isoformat()).date())


def ask_again(act: dict, client: httpx.Client, ask=free_reads.read) -> None:
    """
    Another try for an act the AI models gave no answer for.
    """
    celex = act["celex"]
    act_type = "registration" if act["did"].startswith("Registers imports") else ""
    result, diary = read_act(celex, ingest.download_text(client, celex), act_type, ask)
    if result["brief"] == NOT_ASKED:  # still no connection: nothing new to say
        return
    act.update(result, tries=act.get("tries", 1) + 1)
    act["diary"] += [[today(), line] for line in diary[1:]]


def correct(act: dict, correction: str, on: date) -> None:
    """
    The EU corrected an act the list already has: what the app read may be wrong now.
    """
    if correction in act.get("corrections", []):
        return
    act["corrections"] = [*act.get("corrections", []), correction]
    act["kind"], act["brief"] = "person", CORRECTED
    act["why"] = (
        f"The EU corrected this act on {long_day(on)}. "
        "A person has to check if that changes the rates."
    )
    act["diary"] += [[today(), "Found a correction by the EU"], [today(), "Marked: needs a person"]]


def unsorted(doc: ingest.FoundDocument, checks: list[dict]) -> dict:
    """
    A new act the program could not handle at all. It is listed, so that nobody misses it.
    """
    published, brief_why = doc.date_document.isoformat(), stopped("")
    check = next((c for c in checks if c["day"] >= published), checks[-1])
    return {
        "act": act_number(doc.celex),
        "celex": doc.celex,
        "published": published,
        "found": check["day"],
        "goods": UNKNOWN,
        "from": "",
        "did": "Not recognised",
        "kind": "person",
        "brief": brief_why[0],
        "why": brief_why[1],
        "diary": [[today(), "Found"], [today(), "Marked: needs a person"]],
    }


def ask_catalogue(client: httpx.Client, start: date, end: date) -> list[ingest.FoundDocument]:
    """
    The EU catalogue gives no answer for minutes at times, so there are three tries.
    """
    for pause in PAUSES:
        try:
            return ingest.find_documents(client, start, end)
        except httpx.HTTPError as e:
            print(f"No answer from the EU catalogue ({type(e).__name__}), again in {pause} seconds")
            time.sleep(pause)
    return ingest.find_documents(client, start, end)


def update(
    feed: dict, client: httpx.Client, ask=free_reads.read, save: Callable = lambda: None
) -> str:
    """
    Add the checks and acts since the last update, and save after each act. One line on what is new.
    """
    ask = within_reason(ask)
    for act in feed["acts"]:
        left = act["brief"] == NO_ANSWER and act.get("tries", 1) < TRIES
        if left or act["brief"] == NOT_ASKED:
            try:
                ask_again(act, client, ask)
                save()
            except Exception as e:  # one old act never stops the new ones
                print(f"::warning::{act['celex']} not read again: {type(e).__name__}")

    start = date.fromisoformat(feed["checks"][-1]["day"]) - timedelta(days=LOOK_BACK)
    checks = new_checks(client, feed["checks"][-1]["day"])
    end = german((checks or feed["checks"])[-1]["at"]).date()
    found = ask_catalogue(client, start, end)  # first: no check without its acts
    feed["checks"] += checks
    known = {act["celex"]: act for act in feed["acts"]}
    added = 0
    for doc in found:
        # acts only: a notice has another kind of number
        if not ACT.fullmatch(doc.celex) or doc.celex in known:
            continue
        since_last = checks or feed["checks"][-1:]
        try:
            raw = ingest.download_text(client, doc.celex)
        except Exception as e:  # the next check asks for it again
            print(f"::warning::{doc.celex} not downloaded: {type(e).__name__}")
            continue
        if published_on(raw, act_number(doc.celex), doc.date_document) < SINCE:
            continue
        try:
            new = entry(doc, raw, since_last, ask)
        except Exception as e:
            print(f"::warning::{doc.celex} not sorted: {type(e).__name__}")
            new = unsorted(doc, since_last)
        if new:
            feed["acts"].append(new)
            known[doc.celex] = new
            added += 1
            feed["acts"].sort(key=lambda a: (a["published"], a["act"]), reverse=True)
            save()
    try:  # each time for all acts: a later act can end an older one
        for celex, days in in_force(client, list(known)).items():
            known[celex].update(days)
    except (httpx.HTTPError, ValueError, KeyError) as e:
        print(f"::warning::no dates from the EU catalogue: {type(e).__name__}")
    for doc in found:
        corrected = CORRECTION.fullmatch(doc.celex)
        if corrected and corrected[1] in known:
            correct(known[corrected[1]], doc.celex, doc.date_document)
    save()
    return f"{count(len(checks), 'new check')}, {count(added, 'new act')}"


def main(argv: list[str]) -> int:
    path = Path(argv[0])
    feed = json.loads(path.read_text(encoding="utf-8"))

    def save() -> None:
        page(feed)  # a record the page can't show is not kept
        new = path.with_suffix(".new")
        text = json.dumps(feed, indent=1, ensure_ascii=False) + "\n"
        new.write_text(text, encoding="utf-8", newline="\n")
        new.replace(path)  # so the file is never half written

    with httpx.Client(timeout=60) as client:
        print(update(feed, client, save=save))
    if waiting := sum(act["brief"] == NOT_ASKED for act in feed["acts"]):
        print(f"::warning::{count(waiting, 'act')} not read by the AI yet: it can't be reached")
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
