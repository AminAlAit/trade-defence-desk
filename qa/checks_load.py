"""
How fast it opens, what it loads, and whether several visitors get in each other's way.
"""

from __future__ import annotations

from qa.pages import DESK
from qa.server import App, SlowModel

OWN = ("localhost", "trade-defence-desk.streamlit.app")
# what Streamlit's cloud itself loads around the app
CLOUD = ("streamlit.app", "streamlit.io", "streamlitusercontent.com", "webhooks.fivetran.com")


def check_speed(bench, see):
    """
    A second visit shows the first page within 5 seconds on a laptop, and 8 seconds online.
    """
    bench.window().open("/")
    limit = 5 if bench.local else 8
    times = [bench.window().open("/") for _ in range(3)]
    middle = sorted(times)[1]
    see(middle <= limit, f"it takes {middle:.1f} seconds, the limit is {limit}")
    print(f"       {middle:.1f} seconds in the middle of three visits")


def check_nothing_foreign(bench, see):
    """
    The app loads nothing from other companies: no fonts, no trackers. Streamlit's own page around
    it, and Streamlit's usage statistics, are not counted online.
    """
    w = bench.window()
    for path in DESK[:3]:
        w.open(path)
        w.settle()
    allowed = OWN if bench.local else (*OWN, *CLOUD)
    foreign = sorted(h for h in w.hosts if not h.endswith(allowed))
    see(not foreign, f"loads from {', '.join(foreign)}")
    fonts = w.frame.evaluate(
        "[...document.fonts].filter(f => f.family.includes('Archivo')).map(f => f.status)"
    )
    see(fonts == ["loaded"], f"the font is {fonts or 'missing'}")


def check_no_errors(bench, see):
    """
    No page writes an error to the browser's console.
    """
    for path in DESK:
        w = bench.window()
        w.open(path)
        w.settle()
        see(not w.errors, f"{path}: {'; '.join(w.errors[:3])}")


def check_five_visitors(bench, see):
    """
    Five visitors at once each see their own page: what one opens does not change the others.
    """
    windows = [bench.window() for _ in range(5)]
    for w in windows:
        w.open("/")
    for w, n in zip(windows, ["2656", "2393", "2311", "2647", "2650"], strict=True):
        w.find("button.exb").nth(["2656", "2393", "2311", "2647", "2650"].index(n)).click()
    for w, n in zip(windows, ["2656", "2393", "2311", "2647", "2650"], strict=True):
        w.page.wait_for_timeout(200)
        see(w.hash() == f"#example-{n}", f"the visitor of {n} sees {w.hash()!r}")
    windows[0].button("Watch the app read this act").click()
    windows[1].page.wait_for_timeout(1500)
    others = sum(w.find("[role=dialog]").count() for w in windows[1:])
    see(not others, f"the reading window opened for {others} other visitors")


def check_a_long_read(bench, see):
    """
    While an AI model takes its time, the seconds go on, screen readers hear one sentence for each
    step, and the app sends less than 5 KB a second.
    """
    if not bench.local:
        bench.skip("only on a laptop")
    model = SlowModel(14)
    app = App(keep_keys=False, OMNIROUTE_URL=model.url, OMNIROUTE_KEY="x")
    try:
        w = bench.window(390, 844, url=app.url)
        w.open("/")
        w.button("Watch it read an act").click()
        seconds, said, start = w.find(".busy .tm"), w.find("[role=status]"), 0
        w.frame.get_by_text("Step 3 of 5").first.wait_for(state="attached", timeout=12_000)
        start, first, words = w.sent, seconds.inner_text(), said.inner_text()
        w.page.wait_for_timeout(8000)
        see(int(seconds.inner_text()[:-2]) >= int(first[:-2]) + 6, "the seconds stand still")
        see(said.inner_text() == words, f"the sentence changes: {said.inner_text()!r}")
        rate = (w.sent - start) / 8 / 1024
        see(rate < 5, f"{rate:.1f} KB a second")
        w.button("Read it again").wait_for(timeout=20_000)
        see(
            "The AI's part is from " in w.text("[role=dialog]"),
            "the saved read is missing at the end",
        )
    finally:
        app.stop()
        model.stop()
