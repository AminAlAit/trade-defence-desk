"""
What a visitor sees when something behind the app is missing. Only on a laptop: these checks start
the app with broken settings.
"""

from __future__ import annotations

import re

from qa.server import App, SlowModel

BOX = "[role=dialog]"
NOWHERE = "http://localhost:1/v1"  # nothing answers there


def _read(w) -> str:
    w.open("/")
    w.button("Watch it read an act").click()
    w.frame.get_by_role("button", name=re.compile("Read it again")).wait_for(timeout=115_000)
    return w.text(BOX)


def _local(bench) -> None:
    if not bench.local:
        bench.skip("only on a laptop")


def check_no_key(bench, see):
    """
    Without a key for the AI models, the page opens and the window shows the saved read and why.
    """
    _local(bench)
    app = App(keep_keys=False)
    try:
        text = _read(bench.window(url=app.url))
        see("the AI models can't be reached right now" in text, text[:200])
        see("The AI's part is from " in text, "it does not say that this is a saved read")
        see("No new answer. On " in text, "the AI's step looks like a new answer")
        see("Accepted, but it can still be wrong" in text, "the saved result is missing")
    finally:
        app.stop()


def check_ai_down(bench, see):
    """
    When the AI models can't be reached, the window shows the saved read and why.
    """
    _local(bench)
    app = App(keep_keys=False, OMNIROUTE_URL=NOWHERE, OMNIROUTE_KEY="x")
    try:
        text = _read(bench.window(url=app.url))
        see("the AI models can't be reached right now" in text, text[:200])
        see("The AI's part is from " in text, "it does not say that this is a saved read")
    finally:
        app.stop()


def check_stops_while_reading(bench, see):
    """
    When the app stops in the middle of a read, the window shows the saved read after 110 seconds.
    The check turns the clock of the page forward.
    """
    _local(bench)
    model = SlowModel(100)
    app = App(keep_keys=False, OMNIROUTE_URL=model.url, OMNIROUTE_KEY="x")
    try:
        w = bench.window(url=app.url)
        w.page.clock.install()
        w.open("/")
        w.button("Watch it read an act").click()
        w.find(".steps li.busy", has_text="Waiting for the AI model").wait_for(timeout=60_000)
        app.stop()
        w.page.clock.run_for(112_000)
        w.frame.get_by_text("This is the saved result of").first.wait_for()
        see(w.find(".steps li.busy").count() == 0, "a step still looks busy")
    finally:
        app.stop()
        model.stop()


def check_no_internet(bench, see):
    """
    When the app can't reach any other server, it still opens with the record in the repository.
    """
    _local(bench)
    app = App(
        keep_keys=False,
        HTTPS_PROXY="http://localhost:1",
        HTTP_PROXY="http://localhost:1",
        NO_PROXY="localhost",
    )
    try:
        w = bench.window(url=app.url)
        text = _read(w)
        see("saved result of" in text, text[:200])
        w.page.keyboard.press("Escape")
        see("new acts found since" in w.text(), "the list of acts is missing")
    finally:
        app.stop()


def check_app_restarts(bench, see):
    """
    When the app stops while a page is open, the page can still be read, with a note from Streamlit
    over it. When the app is back, the note goes and the visitor is back at the same place.
    """
    _local(bench)
    app = App(keep_keys=False)
    try:
        w = bench.window(url=app.url)
        w.open("/")
        w.find("button.exb").nth(1).click()
        title = w.text("h1")
        app.stop()
        note = w.page.get_by_text("Connection error")
        note.first.wait_for(timeout=15_000)
        see(w.text("h1") == title, f"without the app it shows {w.text('h1')!r}")
        app = App(keep_keys=False, port=app.port)
        note.first.wait_for(state="hidden", timeout=30_000)
        see(w.text("h1") == title, f"when the app is back it shows {w.text('h1')!r}")
        w.button("First page").click()
        see("import duties" in w.text("h1"), "the buttons are dead when the app is back")
    finally:
        app.stop()


def check_reload_during_a_read(bench, see):
    """
    Loading the page anew while the window is open brings the window back with the saved read.
    """
    _local(bench)
    w = bench.window()
    w.open("/")
    w.button("Watch it read an act").click()
    w.show_saved()
    w.reload()
    w.page.wait_for_timeout(1000)
    see(w.find(BOX).count() == 1 and "saved result of" in w.text(BOX), "the window is gone")
    w.page.keyboard.press("Escape")
    w.page.wait_for_timeout(300)
    w.reload()
    w.page.wait_for_timeout(1000)
    see(w.find(BOX).count() == 0, "a closed window comes back")
