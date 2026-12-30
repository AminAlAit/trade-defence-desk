"""
Is what the page says true? Compared with the record, with the acts at the EU, and by doing the
sums again.
"""

from __future__ import annotations

import re
from datetime import date
from functools import cache

import httpx

from qa.pages import EXAMPLES, record, saved_examples
from trade_defence_desk import ingest

WORDS = {"agree": "Both reads agree", "person": "Needs a person", "reg": "Registered"}
KINDS = {"agree": "both reads agree on {}", "person": "{} need", "none": "{} set"}


@cache
def act_text(celex: str) -> str:
    """
    The act as the EU publishes it now, as plain text on one line.
    """
    with httpx.Client(timeout=60) as client:
        raw = ingest.download_text(client, celex).decode("utf-8", "replace")
    text = re.sub(r"<(script|style).*?</\1>", " ", raw, flags=re.DOTALL)
    return plain(re.sub(r"<[^>]+>", " ", text))


def plain(text: str) -> str:
    """
    One kind of space and apostrophe, and no space before a comma or point.
    """
    for code, letter in {"&#160;": " ", "&nbsp;": " ", "&amp;": "&", "&#8217;": "'"}.items():
        text = text.replace(code, letter)
    text = " ".join(text.replace("’", "'").replace("‘", "'").split())
    return re.sub(r"\s+([,.;:)])", r"\1", text)


def day(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d.day} {d:%b}"


def number(text: str) -> int:
    return int(text.replace(",", ""))


def check_counts(bench, see):
    """
    The number of checks, new acts and results on the first page are those of the record.
    """
    w = bench.window()
    w.open("/")
    text, acts, checks = w.text(), record()["acts"], record()["checks"]
    see(f"{len(acts)} new acts in {len(checks)} checks" in text, "the count of acts and checks")
    kinds = ["none" if a["kind"] == "reg" else a["kind"] for a in acts]
    for kind, words in KINDS.items():
        if n := kinds.count(kind):
            see(words.format(n) in text, f"the number of acts marked {kind}: {n}")
    last = date.fromisoformat(checks[-1]["day"])
    see(f"{last.year}, " in text and "German time" in text, "the time of the last check")


def check_rows(bench, see):
    """
    Every act of the record is in the list with its date, goods, country, result and reason.
    """
    w = bench.window()
    w.open("/")
    if len(record()["acts"]) > 5:
        w.button(re.compile("^Show all")).click()
    for act in record()["acts"]:
        row = w.find(f"#act-{act['act'].replace('/', '-')}")
        row.locator("button.rowb").click()
        text = " ".join(row.inner_text().split())
        for part in ("goods", "from", "did", "brief", "why"):
            see(" ".join(act[part].split()) in text, f"{act['act']}: {part} is missing")
        see(day(act["published"]) in text, f"{act['act']}: the day it was published")
        for _, line in act["diary"]:
            see(line in text, f"{act['act']}: the diary line {line!r}")


def check_containers(bench, see):
    """
    Each new act has one container, and it stands on the day the act was found.
    """
    w = bench.window()
    w.open("/")
    boxes = w.find(".bays .crate[aria-label]")
    labels = [boxes.nth(i).get_attribute("aria-label") for i in range(boxes.count())]
    more = sum(int(t.split()[0]) for t in w.find(".more-of").all_inner_texts())
    acts = record()["acts"]
    if "Older acts are in the list" not in w.text(".ground"):
        see(len(labels) + more == len(acts), f"{len(labels)} containers for {len(acts)} acts")
    for label in labels:
        when, what = label.split(": ", 1)
        fits = [a for a in acts if day(a["found"]) == when and what.startswith(a["goods"])]
        see(fits, f"no act for the container {label!r}")


def check_quotes(bench, see):
    """
    Every quote on the example pages is in the act that the EU publishes today, word for word.
    """
    w = bench.window()
    for n in EXAMPLES:
        w.open(f"/#example-{n}")
        act = act_text(f"32026R{n}")
        quotes = w.find("p.q")
        see(quotes.count() == len(saved_examples()[n]["quotes"]), f"{n}: a quote is missing")
        for i in range(quotes.count()):
            place = quotes.nth(i).locator("cite").inner_text()
            words = quotes.nth(i).evaluate(
                "q => [...q.childNodes].filter(c => c.nodeName !== 'CITE')"
                ".map(c => c.textContent).join('')"
            )
            for part in words.split("[...]"):
                see(plain(part) in act, f"{n}, {place}: not in the act: {plain(part)[:90]!r}")


def check_rates(bench, see):
    """
    Every rate in the example tables is in the act, next to the name of the producer.
    """
    w = bench.window()
    for n in EXAMPLES:
        w.open(f"/#example-{n}")
        act = act_text(f"32026R{n}")
        for name, rate in saved_examples()[n]["table"]:
            shown = w.find(f'.tb :text-is("{rate}")').count()
            see(shown >= 2, f"{n}: {rate} is not shown for Python and for the AI model")
            see(rate.rstrip("%").replace(".", ",") in act, f"{n}: the act has no rate {rate}")
            see(name.split(" ")[0] in act, f"{n}: the act does not name {name}")


def check_sums(bench, see):
    """
    The euro amounts on the example pages add up when they are worked out again.
    """
    w = bench.window()
    for n in EXAMPLES:
        w.open(f"/#example-{n}")
        if not w.find(".big").first.inner_text().endswith("euros"):
            continue
        low = high = 0
        lines = w.find(".lines li")
        for i in range(lines.count()):
            text = " ".join(lines.nth(i).locator(".m").inner_text().split())
            found = re.match(
                r"([\d,]+)(?: to ([\d,]+))? euros ([\d.]+)%(?: to ([\d.]+)%)? of ([\d,]+) euros",
                text,
            )
            if not found:
                see("0 euros" in text or "not" in text, f"{n}: cannot read the line {text!r}")
                continue
            a, b, rate_a, rate_b, spent = found.groups()
            for shown, rate in ((a, rate_a), (b or a, rate_b or rate_a)):
                due = round(number(spent) * float(rate) / 100)
                see(number(shown) == due, f"{n}: {rate}% of {spent} is {due:,}, not {shown}")
            low, high = low + number(a), high + number(b or a)
        total = f"{low:,} to {high:,} euros" if low != high else f"{low:,} euros"
        see(w.text(".big") == total, f"{n}: the lines add up to {total}, not {w.text('.big')}")


def check_dates(bench, see):
    """
    The day each act was published is the one in its Official Journal header.
    """
    for act in record()["acts"]:
        text = act_text(act.get("celex") or f"32026R{act['act'].split('/')[1]}")
        d = date.fromisoformat(act["published"])
        see(f"{act['act']} {d.day}.{d.month}.{d.year}" in text[:3000], f"{act['act']}: {d}")
        see(act["published"] <= act["found"], f"{act['act']} was found before it was published")


def check_test_result(bench, see):
    """
    What the page says about our own test is what the README reports.
    """
    from qa.server import ROOT

    readme = (ROOT / "README.md").read_text(encoding="utf-8")
    combined = re.search(r"Combined\s+\| (\d+) of (\d+)", readme)
    tables = re.search(r"n = (\d+) with company tables", readme)[1]
    quotes = re.search(r"quote gate (\d+) of \1", readme)[1]
    right, accepted = int(combined[1]), int(combined[2])
    w = bench.window()
    w.open("/")
    text = w.text("#trust")
    for words in (
        f"{tables} acts with company tables",
        f"accepted {accepted}, and {accepted - right} of them were wrong",
        f"other {int(tables) - accepted} went to a person",
        f"all {quotes} quotes",
    ):
        see(words in text, f"missing: {words!r}")
    w.open("/#about")
    see(f"accepted {accepted} acts, and {accepted - right} of them" in w.text(), "the About page")


def check_links(bench, see):
    """
    Every link to another site opens.
    """
    w = bench.window()
    links = set()
    for path in ("/", "/#about", *(f"/#example-{n}" for n in EXAMPLES)):
        w.open(path)
        found = w.find("#app a[href^=http]")
        links |= {found.nth(i).get_attribute("href") for i in range(found.count())}
    with httpx.Client(timeout=40, follow_redirects=True) as client:
        for link in sorted(links):
            try:
                status = client.get(link, headers={"User-Agent": "Mozilla/5.0"}).status_code
            except httpx.HTTPError as e:
                status = type(e).__name__
            see(isinstance(status, int) and status < 400, f"{link} gives {status}")
