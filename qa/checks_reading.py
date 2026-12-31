"""
The window that shows how the app reads an act.
"""

from __future__ import annotations

import re

from qa.pages import record, saved_answer, saved_examples  # noqa: F401
from qa.server import App, WritingModel

BOX = "[role=dialog]"
PICKS = {"Thermal paper": "2656", "Furfuryl alcohol": "2647", "Car tyres": "2650"}
OVER = re.compile("Read it again")
NOTES = """() => {
  const root = document.querySelector('[data-testid="stBidiComponentIsolated"]').shadowRoot;
  const note = root.querySelector('.note');
  window.notes = [];
  new MutationObserver(() => window.notes.push(note.textContent))
    .observe(note, { childList: true, characterData: true, subtree: true });
}"""


def check_opens_and_closes(bench, see):
    """
    The window opens from the first page and closes with the cross, with Escape and with a click
    beside it. The focus then returns to the button.
    """
    w = bench.window()
    w.open("/")
    for how in ("cross", "Escape", "beside"):
        w.button("Watch it read an act").click()
        see(w.find(BOX).is_visible(), f"{how}: the window does not open")
        see(w.focused() == "Watch the app read an act", f"{how}: the focus is on {w.focused()!r}")
        if how == "cross":
            w.button("Close").click()
        elif how == "Escape":
            w.page.keyboard.press("Escape")
        else:
            box = w.find(".over").bounding_box()
            w.page.mouse.click(box["x"] + 12, box["y"] + box["height"] / 2)
        see(w.find(BOX).count() == 0, f"{how}: the window stays open")
        see(w.focused() == "Watch it read an act", f"{how}: the focus is on {w.focused()!r}")


def check_double_click(bench, see):
    """
    A double click on the button opens the window and leaves it open.
    """
    w = bench.window()
    w.open("/")
    w.button("Watch it read an act").dblclick()
    w.page.wait_for_timeout(500)
    see(w.find(BOX).is_visible(), "the window is shut again")


def check_from_its_own_example(bench, see):
    """
    From the page of an example the button at the end closes the window. It does not offer to open
    the page the visitor is on. A step that opens stays where it was.
    """
    w = bench.window()
    w.open("/#example-2656")
    w.button("Watch the app read this act").click()
    w.show_saved()
    step = w.find(".steps summary").first
    before = step.bounding_box()["y"]
    step.click()
    see(abs(step.bounding_box()["y"] - before) < 2, "the step moved away from the mouse")
    see(w.button("Open the full example").count() == 0, "it offers to open the same page")
    w.find(".pf button").first.click()
    see(w.find(BOX).count() == 0, "the window stays open")
    see(w.hash() == "#example-2656", f"it leads to {w.hash()!r}")


def check_the_note_of_a_saved_result(bench, see):
    """
    In a small window, or a large zoom, the line that says "saved result" is on the screen at the
    end, not above it.
    """
    w = bench.window(width=640, height=512)
    w.open("/")
    w.button("Watch it read an act").click()
    w.show_saved()
    w.page.wait_for_timeout(300)
    note, panel = w.find(".note").bounding_box(), w.find(BOX).bounding_box()
    see("saved result" in w.text(".note"), f"the note is {w.text('.note')!r}")
    see(note["y"] > panel["y"] + 40, "the note is scrolled out of the window")


def check_saved_read(bench, see):
    """
    The saved read shows at once for each act, says so, and gives the result of its example.
    """
    w = bench.window()
    w.open("/")
    w.button("Watch it read an act").click()
    for name, n in PICKS.items():
        w.find(".pick button").filter(has_text=name).click()
        w.show_saved()
        text, example = w.text(BOX), saved_examples()[n]
        see(f"saved result of {example['readOn']}" in text, f"{name}: no date of the saved read")
        see(f"Act {example['act']}" in text, f"{name}: another act is shown")
        result = {"agree": "Accepted", "reg": "Neither found a rate", "person": "Needs a person."}
        see(result[example["kind"]] in text, f"{name}: the result is missing")
    w.button("Open the full example").click()
    see(w.hash() == "#example-2650", f"the full example opens {w.hash()!r}")


def check_quick_changes(bench, see):
    """
    Picking other acts very quickly keeps the window open and ends with the last act picked.
    """
    w = bench.window()
    w.open("/")
    w.button("Watch it read an act").click()
    picks = w.find(".pick button")
    for i in (1, 2, 0, 2, 1, 2):
        picks.nth(i).click(delay=0)
    lost = 0
    for _ in range(300):  # a minute: the act is long, and the EU's server sometimes slow
        w.page.wait_for_timeout(200)
        lost += w.find(BOX).count() == 0
        if "Act 2026/2650" in (w.text(BOX) if w.find(BOX).count() else ""):
            break
    see(not lost, "the window closed by itself")
    see("Act 2026/2650" in w.text(BOX), "the last act picked is not the one that is read")
    see(picks.nth(2).get_attribute("aria-pressed") == "true", "the last act is not marked")


def check_from_example(bench, see):
    """
    The button on an example page starts the read of that act.
    """
    w = bench.window()
    w.open("/#example-2647")
    w.button("Watch the app read this act").click()
    see("Furfuryl alcohol" in w.text(f"{BOX} [aria-pressed=true]"), "another act is picked")
    w.show_saved()
    see("Act 2026/2647" in w.text(BOX), "another act is shown")


def check_steps_open(bench, see):
    """
    Each step opens with a click and with the keyboard and shows what is behind it. At the end of
    a read only the last one is open.
    """
    w = bench.window()
    w.open("/")
    w.button("Watch it read an act").click()
    w.show_saved()
    steps = w.find(".steps details:not(.raw)")
    see(steps.count() == 5, f"{steps.count()} of 5 steps can be opened")

    def only_the_result(what):
        shown = [steps.nth(i).locator(".behind").is_visible() for i in range(steps.count())]
        see(shown == [False] * 4 + [True], f"{what}: these steps are open: {shown}")

    only_the_result("at the start")
    for i in range(steps.count()):
        if i < 4:
            steps.nth(i).locator("summary").first.click()
        see(steps.nth(i).locator(".behind").is_visible(), f"step {i + 1} does not open")
        see(len(steps.nth(i).locator(".behind").inner_text()) > 20, f"step {i + 1} is empty")
    steps.first.locator("summary").first.focus()
    w.page.keyboard.press("Enter")
    see(not steps.first.locator(".behind").is_visible(), "Enter does not close a step")
    w.page.wait_for_timeout(1500)
    see(steps.nth(1).locator(".behind").is_visible(), "a step closes by itself")
    w.button("Read it again").click()
    w.page.wait_for_timeout(300)
    w.show_saved()
    only_the_result("after Read it again")


def check_answer_comes_in(bench, see):
    """
    With a pretend AI model: its text shows while it writes, an open step stays open, and the end
    shows its result. Two results later the older ones open from the list. The list, the open step
    and the focus stay where they are, and nothing claims to be read again.
    """
    if not bench.local:
        bench.skip("only on a laptop")
    model = WritingModel(6, saved_answer("2656")["reading"])
    app = App(keep_keys=False, OMNIROUTE_URL=model.url, OMNIROUTE_KEY="x")
    try:
        w = bench.window(url=app.url)
        w.open("/")
        w.button("Watch it read an act").click()
        w.find(".heard").wait_for(timeout=60_000)
        see("letters so far" in w.text(".steps li.busy"), "the letters are not counted")
        step = w.find(".steps details:not(.raw)").nth(1)
        step.locator("summary").first.click()
        for n in (1, 2):
            w.frame.get_by_role("button", name=OVER).wait_for(timeout=60_000)
            see(
                f"Read just now by pretend-{n}, in" in w.text(BOX), f"read {n}: {w.text('.note')!r}"
            )
            see("13 of 13 are in the act" in w.text(BOX), f"read {n}: the quotes")
            if n == 1:
                see(step.locator(".behind").is_visible(), "the open step closed at the end")
                w.button("Read it again").click()
                w.find(".heard").wait_for(timeout=60_000)
        step.locator("summary").first.click()
        w.find(".past > summary").click()
        w.frame.evaluate(NOTES)
        lines = w.find(".past button")
        see(lines.count() == 3, f"{lines.count()} results in the list, not 3")
        past = (1, "This is the result of", "pretend-1")
        for i, note, by in [(2, "This is the saved result", ""), past]:
            lines.nth(i).click()
            w.frame.get_by_text(re.compile("^" + note)).first.wait_for()
            w.page.wait_for_timeout(1500)
            see(by in w.text(".note"), f"{note}: the result is not by {by}")
            see(lines.nth(i).get_attribute("aria-pressed") == "true", f"{note}: not marked")
            see(lines.nth(i).is_visible(), f"{note}: the list closed")
            see(step.locator(".behind").is_visible(), f"{note}: the open step closed")
            see(w.focused() == lines.nth(i).inner_text(), f"{note}: focus on {w.focused()!r}")
        notes = w.frame.evaluate("window.notes")
        see(not [n for n in notes if "Reading now" in n], f"notes on the way: {notes}")
    finally:
        app.stop()
        model.stop()


def check_a_read_is_kept(bench, see):
    """
    With a pretend AI model: a visitor who closes the window finds the same result again, with the
    button, with Forward and after a reload. Closed too early, the read still ends in the list.
    """
    if not bench.local:
        bench.skip("only on a laptop")
    model = WritingModel(6, saved_answer("2656")["reading"])
    app = App(keep_keys=False, OMNIROUTE_URL=model.url, OMNIROUTE_KEY="x")
    try:
        w = bench.window(url=app.url)
        w.open("/")
        again = w.frame.get_by_role("button", name=OVER)

        def same(how):
            w.frame.get_by_text(re.compile("^(This is the result|Read just now)")).first.wait_for()
            see("by pretend-1" in w.text(".note"), f"{how}: {w.text('.note')!r}")

        w.button("Watch it read an act").click()
        w.find(".heard").wait_for(timeout=60_000)
        w.button("Close").click()
        w.page.wait_for_timeout(8000)  # the read ends while the window is shut
        w.button("Watch it read an act").click()
        same("opened again")
        w.back()
        w.forward()
        same("after Forward")
        w.reload()
        again.wait_for(timeout=60_000)
        same("after a reload")
        w.find(".past > summary").click()
        see("pretend-1" in w.find(".past button").first.inner_text(), "the read is not in the list")
    finally:
        app.stop()
        model.stop()


def check_the_window_keeps_its_act(bench, see):
    """
    Forward opens the window with the act it had, also after the page was loaded again.
    """
    w = bench.window()
    w.open("/#example-2647")
    w.button("Watch the app read this act").click()
    w.show_saved()
    w.button("Close").click()
    w.reload()
    w.page.wait_for_timeout(1000)
    w.forward()
    w.show_saved()
    see("Furfuryl alcohol" in w.text(f"{BOX} [aria-pressed=true]"), "another act is in the window")


def check_new_read(bench, see):
    """
    A new read runs to its end within 110 seconds. If the free AI models give no answer, the window
    says so and shows the saved read.
    """
    if not bench.new_read:
        bench.skip("uses the daily limit of the free AI models: add --new-read")
    w = bench.window(new_reads=True)
    w.open("/")
    w.button("Watch it read an act").click()
    w.frame.get_by_role("button", name=OVER).wait_for(timeout=110_000)
    text = w.text(BOX)
    fresh = "Read just now by" in text
    see(fresh or "No new result: " in text, f"the note is {text[:200]!r}")
    see("can't be reached" not in text, "the app has no connection to the AI models")
    see("Accepted" in text or "Needs a person" in text, "no result")
    if fresh:  # this result and the saved one can both be opened again
        w.find(".past > summary").click()
        lines = w.find(".past button")
        see(lines.count() >= 2, "the new result is not in the list")
        lines.last.click()
        w.frame.get_by_text("This is the saved result of").first.wait_for()
        w.find(".past button").first.click()
        w.frame.get_by_text(re.compile("^This is the result of")).first.wait_for()
    print("       " + ("a new answer came" if fresh else "no new answer, the saved read showed"))
