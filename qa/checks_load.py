"""
How fast it opens, what it loads, and whether several visitors get in each other's way.
"""

from __future__ import annotations

from qa.pages import DESK

OWN = ("localhost", "trade-defence-desk.streamlit.app")
# what Streamlit's cloud itself loads around the app
CLOUD = ("streamlit.app", "streamlit.io", "streamlitusercontent.com")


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
    The app loads nothing from other companies: no fonts, no trackers.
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
    windows[0].button("Watch the desk read this act").click()
    windows[1].page.wait_for_timeout(1500)
    others = sum(w.find("[role=dialog]").count() for w in windows[1:])
    see(not others, f"the reading window opened for {others} other visitors")
