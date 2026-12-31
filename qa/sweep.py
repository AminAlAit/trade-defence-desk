"""
Checks the running app in a real browser: what it says, every button, all screen sizes,
keyboard use, slow or missing services, and several visitors at once.

    uv run --group qa python -m qa.sweep                       starts the app itself and checks it
    uv run --group qa python -m qa.sweep https://trade-defence-desk.streamlit.app
    uv run --group qa python -m qa.sweep --only words,sizes    some groups only
    uv run --group qa python -m qa.sweep --new-read            also asks the AI models once

The sweep costs none of the day's new reads, except one with --new-read. On the laptop the app
starts without its keys, and online the window shows its saved results.

It needs Chrome or Edge. Each check prints one line. qa/report/ holds the result as a page, with a
picture for every check that failed. The exit code is 0 only when all checks passed.
"""

from __future__ import annotations

import argparse
import html
import shutil
import sys
import time
import traceback
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from playwright.sync_api import Browser, sync_playwright

from qa import (
    checks_access,
    checks_clicks,
    checks_facts,
    checks_load,
    checks_reading,
    checks_sizes,
    checks_trouble,
    checks_words,
)
from qa.browser import Window
from qa.server import App

REPORT = Path(__file__).with_name("report")
GROUPS = {
    "facts": checks_facts,
    "words": checks_words,
    "clicks": checks_clicks,
    "reading": checks_reading,
    "sizes": checks_sizes,
    "access": checks_access,
    "load": checks_load,
    "trouble": checks_trouble,
}


@dataclass
class Result:
    """
    One check: what it looks at, how many things it compared, and what was wrong.
    """

    group: str
    name: str
    what: str
    seen: int = 0
    wrong: list[str] = field(default_factory=list)
    skipped: str = ""
    seconds: float = 0.0
    picture: str = ""

    def see(self, right: object, otherwise: str) -> None:
        """
        One thing to compare. The words say what is wrong if it is not right.
        """
        self.seen += 1
        if not right:
            self.wrong.append(otherwise)

    @property
    def word(self) -> str:
        return "FAIL" if self.wrong else "skip" if self.skipped else "ok"


class Skip(Exception):
    """
    A check that makes no sense here, and why.
    """


class Bench:
    """
    What a check gets: windows on the app, the address, and where it runs.
    """

    def __init__(self, browser: Browser, url: str, new_read: bool):
        self.browser = browser
        self.url = url
        self.local = "localhost" in url
        self.new_read = new_read
        self.windows: list[Window] = []

    def window(self, width: int = 1360, height: int = 850, url: str = "", **more) -> Window:
        more.setdefault("new_reads", self.local)
        window = Window(self.browser, url or self.url, width, height, **more)
        self.windows.append(window)
        return window

    def skip(self, why: str) -> None:
        raise Skip(why)

    def close(self) -> None:
        for window in self.windows:
            window.close()
        self.windows = []


def checks_of(module) -> list:
    """
    The checks of one group, in the order they are written.
    """
    found = [f for name, f in vars(module).items() if name.startswith("check_")]
    return sorted(found, key=lambda f: f.__code__.co_firstlineno)


def run(group: str, check, bench: Bench) -> Result:
    name = check.__name__.removeprefix("check_")
    result = Result(group, name, " ".join(check.__doc__.split()))
    start = time.monotonic()
    try:
        check(bench, result.see)
        if not result.seen:
            result.wrong.append("the check compared nothing")
    except Skip as e:
        result.skipped = str(e)
    except Exception as e:  # a check that crashes has failed
        where = traceback.extract_tb(e.__traceback__)[-1]
        result.wrong.append(f"{type(e).__name__} at line {where.lineno}: {str(e)[:900]}")
    result.seconds = time.monotonic() - start
    if result.wrong and bench.windows:
        result.picture = f"{group}_{name}.png"
        try:
            bench.windows[-1].picture(REPORT / result.picture)
        except Exception:  # the page itself is gone
            result.picture = ""
    bench.close()
    return result


def report(results: list[Result], url: str) -> str:
    rows = []
    for r in results:
        notes = "".join(f"<li>{html.escape(w)}</li>" for w in r.wrong) or html.escape(r.skipped)
        if r.picture:
            notes += f'<li><a href="{r.picture}">picture</a></li>'
        rows.append(
            f'<tr class="{r.word}"><td>{r.word}</td><td>{r.group}</td>'
            f"<td>{html.escape(r.what)}</td><td>{r.seen}</td>"
            f"<td>{r.seconds:.0f} s</td><td><ul>{notes}</ul></td></tr>"
        )
    return f"""<!doctype html><meta charset="utf-8"><title>QA sweep</title><style>
body{{font:16px/1.45 system-ui;margin:32px;color:#0B2C37}}td,th{{padding:6px 12px;text-align:left;
vertical-align:top;border-top:1px solid #C3D2D8}}ul{{margin:0;padding-left:16px}}
.FAIL td:first-child{{background:#FF8421}}.ok td:first-child{{color:#0B7558}}</style>
<h1>QA sweep</h1><p>{html.escape(url)}, {datetime.now():%d %b %Y, %H:%M}. {summary(results)}</p>
<table><tr><th></th><th>Group</th><th>Check</th><th>Compared</th><th>Time</th><th></th></tr>
{"".join(rows)}</table>"""


def summary(results: list[Result]) -> str:
    failed = sum(r.word == "FAIL" for r in results)
    skipped = sum(r.word == "skip" for r in results)
    seen = sum(r.seen for r in results)
    text = (
        f"{len(results) - failed - skipped} of {len(results)} checks passed, {seen} things compared"
    )
    return (
        text
        + (f", {failed} failed" if failed else "")
        + (f", {skipped} skipped" if skipped else "")
    )


def browser_of(p) -> Browser:
    """
    The Chrome or Edge that is already on this computer.
    """
    for channel in ("chrome", "msedge", None):
        try:
            return p.chromium.launch(headless=True, channel=channel)
        except Exception:
            continue
    raise SystemExit("No browser found: install Chrome or Edge.")


def main(argv: list[str]) -> int:
    sys.stdout.reconfigure(encoding="utf-8", line_buffering=True)
    parser = argparse.ArgumentParser(description="Checks the running app in a real browser.")
    parser.add_argument("url", nargs="?", help="without it, the app is started on this laptop")
    parser.add_argument("--only", default=",".join(GROUPS), help="groups: " + ", ".join(GROUPS))
    parser.add_argument("--new-read", action="store_true", help="ask the AI models once")
    args = parser.parse_args(argv)
    groups = args.only.split(",")
    if unknown := set(groups) - set(GROUPS):
        parser.error(f"no such group: {', '.join(sorted(unknown))}")

    shutil.rmtree(REPORT, ignore_errors=True)
    REPORT.mkdir(exist_ok=True)
    server = None if args.url else App(keep_keys=args.new_read)
    url = args.url or server.url
    results: list[Result] = []
    try:
        with sync_playwright() as p:
            browser = browser_of(p)
            bench = Bench(browser, url, args.new_read)
            for group in groups:
                for check in checks_of(GROUPS[group]):
                    result = run(group, check, bench)
                    results.append(result)
                    print(f"{result.word:<5}{group}: {result.what} ({result.seconds:.0f} s)")
                    for wrong in result.wrong or filter(None, [result.skipped]):
                        print(f"       {wrong}")
            browser.close()
    finally:
        if server:
            server.stop()
    (REPORT / "index.html").write_text(report(results, url), encoding="utf-8")
    print(summary(results))
    return 1 if any(r.wrong for r in results) else 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
