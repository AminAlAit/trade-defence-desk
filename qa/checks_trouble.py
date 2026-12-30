"""
What a visitor sees when something behind the app is missing. Only on a laptop: these checks start
the app with broken settings.
"""

from __future__ import annotations

import re

from qa.pages import record
from qa.server import App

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
        see("saved read of" in text, "it does not say that this is a saved read")
        see("Both reads agree. Accepted." in text, "the saved result is missing")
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
        see("saved read of" in text, "it does not say that this is a saved read")
    finally:
        app.stop()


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
        see("saved read of" in text, text[:200])
        w.page.keyboard.press("Escape")
        see("new acts in" in w.text(), "the list of acts is missing")
    finally:
        app.stop()


def check_app_restarts(bench, see):
    """
    When the app stops while a page is open, the page stays readable and its buttons still work.
    """
    _local(bench)
    app = App(keep_keys=False)
    w = bench.window(url=app.url)
    w.open("/")
    app.stop()
    w.page.wait_for_timeout(1500)
    w.find("button.rowb").first.click()
    see(record()["acts"][0]["why"][:40] in w.text(), "the first act does not open")
    w.find("button.exb").first.click()
    see(w.hash() == "#example-2656", "the first example does not open")


def check_reload_during_a_read(bench, see):
    """
    Loading the page anew while the window is open brings the window back with the saved read.
    """
    _local(bench)
    w = bench.window()
    w.open("/")
    w.button("Watch it read an act").click()
    w.show_saved()
    w.open("/")
    see(w.find(BOX).count() == 1 and "saved read of" in w.text(BOX), "the window is gone")
    w.page.keyboard.press("Escape")
    w.open("/")
    see(w.find(BOX).count() == 0, "a closed window comes back")
