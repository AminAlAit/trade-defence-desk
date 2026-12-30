"""
The window that shows how the app reads an act.
"""

from __future__ import annotations

import re

from qa.pages import record, saved_examples  # noqa: F401

BOX = "[role=dialog]"
PICKS = {"Thermal paper": "2656", "Furfuryl alcohol": "2647", "Car tyres": "2650"}
OVER = re.compile("Read it again")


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
        result = {"agree": "Accepted.", "reg": "Registered:", "person": "Needs a person."}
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
    Each step opens with a click and with the keyboard and shows what is behind it. It stays open
    when another result is shown, and is closed again for a new read.
    """
    w = bench.window()
    w.open("/")
    w.button("Watch it read an act").click()
    w.show_saved()
    steps = w.find(".steps details:not(.raw)")
    see(steps.count() == 5, f"{steps.count()} of 5 steps can be opened")
    shut = w.find(".steps .behind:visible").count()
    see(shut == 0, f"{shut} steps are open at the start")
    for i in range(steps.count()):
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
    see(w.find(".steps .behind:visible").count() == 0, "a new read starts with open steps")


def check_new_read(bench, see):
    """
    A new read runs to its end within 110 seconds. If the free AI models give no answer, the window
    says so and shows the saved read.
    """
    if not bench.new_read:
        bench.skip("uses the daily limit of the free AI models: add --new-read")
    w = bench.window()
    w.open("/")
    w.button("Watch it read an act").click()
    w.frame.get_by_role("button", name=OVER).wait_for(timeout=110_000)
    text = w.text(BOX)
    fresh = "Read just now, in" in text
    see(fresh or "No new answer from the AI" in text, f"the note is {text[:200]!r}")
    see("can't be reached" not in text, "the app has no connection to the AI models")
    see("Python and AI agree" in text or "Needs a person" in text, "no result")
    if fresh:  # this result and the saved one can both be opened again
        w.find(".past > summary").click()
        lines = w.find(".past button")
        see(lines.count() >= 2, "the new result is not in the list")
        lines.last.click()
        w.frame.get_by_text("This is the saved result of").first.wait_for()
        w.find(".past button").first.click()
        w.frame.get_by_text(re.compile("^Read on ")).first.wait_for()
    print("       " + ("a new answer came" if fresh else "no new answer, the saved read showed"))
