"""
Is what the page says true? Compared with the record, with the acts at the EU, and by doing the
sums again.
"""

from __future__ import annotations

import json
import re
from datetime import UTC, date, datetime, timedelta
from functools import cache

import httpx

from qa.pages import DESK, EXAMPLES, WATCH, record, saved_answer, saved_examples
from trade_defence_desk import desk_data, ingest

WORDS = {"agree": "Python and AI agree", "person": "Needs a person", "reg": "Registered"}
WRITTEN = {1: "One", 2: "Two", 3: "Three"}
KINDS = {"agree": "{} where both agree", "person": "{} need", "none": "{} set"}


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


def dashes(text: str) -> str:
    """
    The page writes a short dash where an act has a long one.
    """
    return text.replace(chr(0x2014), "-").replace(chr(0x2013), "-")


def tight(text: str) -> str:
    """
    Without any spaces: a raised 2 or a new line in the act puts one where the quote has none.
    """
    return re.sub(r"\s", "", dashes(plain(text)))


def day(iso: str) -> str:
    d = date.fromisoformat(iso)
    return f"{d.day} {d:%b}"


def number(text: str) -> int:
    return int(text.replace(" ", ""))


def check_counts(bench, see):
    """
    The number of new acts and results on the first page and the last check are those of the record.
    """
    w = bench.window()
    w.open("/")
    text, acts, checks = w.text(), record()["acts"], record()["checks"]
    see(f"{len(acts)} new acts found since" in text, "the count of acts")
    kinds = ["none" if a["kind"] == "reg" else a["kind"] for a in acts]
    for kind, words in KINDS.items():
        if n := kinds.count(kind):
            see(words.format(n) in text, f"the number of acts marked {kind}: {n}")
    at = desk_data.german(checks[-1]["at"])
    last = f"Last check: {at.day} {at:%b, %H:%M}"
    see(last in text, f"it does not say {last!r}")


def check_online_record(bench, see):
    """
    The public app gets its list of acts from the nightly job, and the last check is less than three
    days old.
    """
    if bench.local:
        bench.skip("only online")
    online = desk_data.Record()
    last = datetime.fromisoformat(online.get()["checks"][-1]["at"])
    see(online.reached, "there is no online record, so the page shows the copy in the repository")
    see(datetime.now(UTC) - last < timedelta(days=3), f"the last check was on {last:%d %B %Y}")


def check_rows(bench, see):
    """
    Every act of the record is in the list with its date, goods, country, result and reason, and
    with every rate and code that the record has for it.
    """
    w = bench.window()
    w.open("/")
    if len(record()["acts"]) > 5:
        w.button(re.compile("^Show all")).click()
    for act in record()["acts"]:
        row = w.find(f"#act-{act['act'].replace('/', '-')}")
        row.locator("button.rowb").click()
        w.unfold()
        text = " ".join(row.inner_text().split())
        for part in ("goods", "from", "did", "brief", "why"):
            see(" ".join(act[part].split()) in text, f"{act['act']}: {part} is missing")
        see(day(act["published"]) in text, f"{act['act']}: the day it was published")
        for _, line in act["diary"]:
            see(line in text, f"{act['act']}: the diary line {line!r}")
        for line in act.get("table", []):
            see(" ".join(" ".join(line).split()) in text, f"{act['act']}: the rate line {line}")
        if act.get("start"):
            start = desk_data.long_day(date.fromisoformat(act["start"]))
            see(start in text, f"{act['act']}: in force since {start}")
        for part in [*act.get("codes", []), act.get("counts_from", "")]:
            see(part in text, f"{act['act']}: {part} is missing")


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
        quotes.first.wait_for(state="attached")
        w.unfold()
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
    Every rate in the example tables is the one the act gives for that producer.
    """
    words = {"All imports": "shall be", "Five more": "Other cooperating companies"}
    w = bench.window()
    for n in EXAMPLES:
        w.open(f"/#example-{n}")
        act = act_text(f"32026R{n}")
        for name, rate in saved_examples()[n]["table"]:
            shown = w.find(f'.tb :text-is("{rate}")').count()
            see(shown >= 2, f"{n}: {rate} is not shown for Python and for the AI model")
            start = " ".join(name.split()[:2])
            # the articles come last in an act, so the last rate after the name counts
            found = re.findall(rf"{words.get(start, start)}[^\d]{{0,250}}?(\d+,\d+)", act)
            see(found, f"{n}: the act does not name {name}")
            now = found[-1].replace(",", ".") + "%" if found else "nothing"
            see(now == rate, f"{n}: the act gives {now} for {name}, the page {rate}")


def check_behind_the_steps(bench, see):
    """
    What opens behind the steps of a saved read is true: the AI model's answer is the saved one,
    each quote is in the act word for word, and both tables have the rates of the example.
    """
    w = bench.window()
    for n in EXAMPLES:
        w.open(f"/#example-{n}")
        w.button(WATCH).click()
        w.show_saved()
        w.unfold()
        act, answer = act_text(f"32026R{n}"), saved_answer(n)
        step = w.find(".steps > li")
        raw = json.loads(step.nth(2).locator("pre").inner_text())
        see(
            raw == json.loads(dashes(json.dumps(answer["reading"], ensure_ascii=False))), f"{n}: AI"
        )
        see(answer["model"] in step.nth(2).inner_text(), f"{n}: the name of the AI model")
        found = step.nth(3).locator(".found-q span")
        see(found.count() > 0, f"{n}: no quotes")
        for text in found.evaluate_all("all => all.map(q => q.firstChild.data)"):
            see(tight(text) in tight(act), f"{n}: not in the act: {text[:80]!r}")
        rates = {rate for _, rate in saved_examples()[n]["table"]}
        for i, who in ((1, "Python"), (2, "AI")) if rates else ():
            shown = set(step.nth(i).locator(".rt td.r").all_inner_texts())
            see(shown == rates, f"{n}: {who} has {shown}, the example {rates}")


def check_sums(bench, see):
    """
    The euro amounts on the example pages add up when they are worked out again.
    """
    w = bench.window()
    for n in EXAMPLES:
        w.open(f"/#example-{n}")
        if not w.find(".big").first.inner_text().endswith("euros"):
            continue
        w.unfold()
        low = high = 0
        lines = w.find(".lines li")
        for i in range(lines.count()):
            text = " ".join(lines.nth(i).locator(".m").inner_text().split())
            found = re.match(
                r"([\d ]+?)(?: to ([\d ]+))? euros ([\d.]+)%(?: to ([\d.]+)%)? of ([\d ]+) euros",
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
        total = total.replace(",", " ")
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
    python = re.search(r"Parser only \| (\d+) of", readme)[1]
    model = re.search(r"Model only  \| (\d+) of", readme)[1]
    right, accepted = int(combined[1]), int(combined[2])
    w = bench.window()
    w.open("/")
    w.unfold()
    text = w.text("#trust")
    for words in (
        f"Of {tables} acts it accepted {accepted}, and {right} was right",
        f"It left {int(tables) - accepted} to a person",
        f"Alone, Python read {python} of the {tables} right and the AI model {model}",
    ):
        see(words in text, f"missing: {words!r}")
    w.open("/#about")
    see(
        f"test of {tables} acts, it left {int(tables) - accepted} to a person and accepted "
        f"{accepted}. {WRITTEN[accepted - right]} of those {WRITTEN[accepted].lower()} were wrong"
        in w.text(),
        "the About page",
    )


def check_links(bench, see):
    """
    Every link to another site opens, and every link to an act leads to the act it names.
    """
    w = bench.window()
    links = {}
    for path in DESK:
        w.open(path)
        w.unfold()
        if (more := w.button(re.compile("^Show all"))).count():
            more.click()
        for i in range(w.find("button.rowb").count()):  # a closed row has no link yet
            row = w.find("button.rowb").nth(i)
            if row.get_attribute("aria-expanded") != "true":
                row.click()
        found = w.find("#app a[href^=http]")
        links |= {a.get_attribute("href"): " ".join(a.inner_text().split()) for a in found.all()}
    acts = {link: text for link, text in links.items() if "eur-lex" in link}
    see(len(acts) > len(EXAMPLES), f"only {len(acts)} links to acts")
    for link, text in acts.items():  # EUR-Lex lets no script in, so the EU's catalogue has to say
        year, number = re.search(r"(\d{4})/(\d+)", text).groups()
        celex = link.split("CELEX:")[-1]
        see(re.fullmatch(rf"3{year}[RD]0*{number}", celex), f"{text!r} leads to {celex}")
        see(f"{year}/{number}" in act_text(celex)[:3000], f"{celex} is not act {year}/{number}")
    with httpx.Client(timeout=40, follow_redirects=True) as client:
        for link in sorted(links.keys() - acts.keys()):
            try:
                status = client.get(link, headers={"User-Agent": "Mozilla/5.0"}).status_code
            except httpx.HTTPError as e:
                status = type(e).__name__
            see(isinstance(status, int) and status < 400, f"{link} gives {status}")
