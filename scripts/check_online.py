"""Check the online desk after a deploy: it opens, every part loads, the numbers are right.

Run from the repository root, once Streamlit Cloud has rebuilt the page:

    uv run --with playwright python scripts/check_online.py
    uv run --with playwright python scripts/check_online.py https://trade-defence-desk.streamlit.app

It uses Playwright's own browser if installed, else Chrome or Edge from the laptop.
Exit code 0 when every check passes, 1 when one fails. Each check prints one line.
"""

import re
import sys

from playwright.sync_api import FrameLocator, Page, sync_playwright

URL = "https://trade-defence-desk.streamlit.app"
WAIT_MS = 180_000  # a page that slept needs about a minute to wake up

# What the page must show on the sample act. Change these together with the page.
FIRST_TAB = ["8 of 8", "11 of 11", "Accepted"]
EURO_RANGE = re.compile(r"[\d,]+\s+to\s+[\d,]+\s+euros")  # \s: the page puts a no-break space
PARTS = ["Reading and checks", "Purchase lines", "Name matcher", "Row check", "Product check"]


def browser_of(p):
    """Playwright's own browser, else the Chrome or Edge already on the laptop."""
    for channel in (None, "chrome", "msedge"):
        try:
            return p.chromium.launch(headless=True, channel=channel)
        except Exception:
            continue
    raise SystemExit("no browser: run `uv run --with playwright playwright install chromium`")


def wake(page: Page) -> None:
    """Click the wake-up button of a sleeping page, if there is one."""
    button = page.get_by_role("button", name=re.compile("get this app back up", re.I))
    if button.count():
        print("the page was asleep: waking it up")
        button.first.click()


def checks(app: FrameLocator) -> list[tuple[str, bool, str]]:
    results = []
    metrics = app.locator('[data-testid="stMetricValue"]').all_inner_texts()
    for value in FIRST_TAB:
        results.append((f"first tab shows {value}", value in metrics, f"metrics: {metrics}"))

    sidebar = app.locator('[data-testid="stSidebar"]').inner_text()
    for part in PARTS:
        line = next((x for x in sidebar.splitlines() if f"{part}:" in x), "")
        results.append((f"sidebar says what ran for {part}", bool(line), line.strip() or "missing"))
    crashed = [x.strip() for x in sidebar.splitlines() if "failed" in x]
    results.append(("no part failed to load", not crashed, "; ".join(crashed) or "none"))

    app.get_by_role("tab", name=re.compile("What is at stake")).click()
    app.locator(".tdd-big").first.wait_for(timeout=30_000)
    big = " ".join(app.locator(".tdd-big").first.inner_text().split())
    results.append(("fourth tab shows a euro range", bool(EURO_RANGE.search(big)), big))

    errors = app.locator('[data-testid="stException"]').count()
    results.append(("no error box on the page", errors == 0, f"{errors} error boxes"))
    return results


def main(url: str = URL) -> int:
    with sync_playwright() as p:
        browser = browser_of(p)
        page = browser.new_page(viewport={"width": 1440, "height": 900})
        page.goto(url, timeout=WAIT_MS)
        page.wait_for_timeout(5000)
        wake(page)
        app = page.frame_locator('iframe[title="streamlitApp"]')  # the desk sits in a frame
        app.locator('[data-testid="stMetricValue"]').first.wait_for(timeout=WAIT_MS)
        sidebar = app.locator('[data-testid="stSidebar"]')
        sidebar.get_by_text(f"{PARTS[-1]}:").wait_for(timeout=60_000)  # the list fills in last
        results = checks(app)
        browser.close()
    for name, ok, detail in results:
        print(f"{'ok  ' if ok else 'FAIL'} {name}: {detail}")
    failed = sum(not ok for _, ok, _ in results)
    print("all checks passed" if not failed else f"{failed} checks failed")
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main(*sys.argv[1:]))
