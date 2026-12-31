"""
Every button and link inside the app, clicked with a real mouse.
"""

from __future__ import annotations

import re

from qa.pages import EXAMPLES, OLDER, WORDS, record, saved_examples


def check_menu(bench, see):
    """
    The menu jumps to the right part, and Back returns to the place the visitor came from.
    """
    w = bench.window()
    w.open("/")
    for name, part in (
        ("New acts", "found"),
        ("Examples", "examples"),
        ("Can I trust it?", "trust"),
    ):
        w.scroll(0)
        w.find(
            "nav a",
        ).filter(has_text=name).click()
        w.page.wait_for_timeout(250)
        box = w.find(f"#{part}").bounding_box()
        see(box and -5 <= box["y"] < 400, f"{name}: the part is at {box and round(box['y'])}")
        w.back()
        see(w.top() < 5, f"{name}: Back goes to {w.top():.0f}, not to the top")
        w.open("/#built")  # from another page
        w.find("nav a").filter(has_text=name).click()
        w.page.wait_for_timeout(250)
        y = w.find(f"#{part}").bounding_box()["y"]
        see(w.hash() == f"#{part}" and -5 <= y < 400, f"{name} on another page: {y:.0f}")
        w.back()
        see(w.text("h1") == WORDS["built"], f"{name}: Back shows {w.text('h1')!r}")
        w.open("/")


def check_rows(bench, see):
    """
    Each act in the list opens and closes, and the list shows all acts or five.
    """
    w = bench.window()
    w.open("/")
    acts = len(record()["acts"])
    rows = w.find("button.rowb")
    see(rows.count() == min(5, acts), f"{rows.count()} rows at first")
    if acts > 5:
        w.button(f"Show all {acts}").click()
        see(rows.count() == acts, f"{rows.count()} rows after Show all")
    for i in range(rows.count()):
        rows.nth(i).click()
        see(rows.nth(i).get_attribute("aria-expanded") == "true", f"row {i + 1} stays closed")
        rows.nth(i).click()
        see(rows.nth(i).get_attribute("aria-expanded") == "false", f"row {i + 1} stays open")
    if acts > 5:
        w.button("Show fewer").click()
        see(rows.count() == 5, f"{rows.count()} rows after Show fewer")


def check_containers(bench, see):
    """
    A click on a container opens the row of that act and brings it into view.
    """
    w = bench.window()
    w.open("/")
    boxes = w.find(".bays .crate[aria-label]")
    for i in range(boxes.count()):
        w.scroll(0)
        label = boxes.nth(i).get_attribute("aria-label").split(": ", 1)[1]
        boxes.nth(i).click()
        w.page.wait_for_timeout(200)
        row = w.find('button.rowb[aria-expanded="true"]')
        see(row.count() == 1, f"{label}: {row.count()} rows are open")
        goods = row.first.locator(".g").inner_text()
        see(label.startswith(goods), f"{label} opened {goods}")
        box = row.first.bounding_box()
        see(0 <= box["y"] < 800, f"{label}: the row is out of view")


def check_examples(bench, see):
    """
    Each example opens at its top with its own address, Back returns to the same place in the list,
    and Forward opens it again.
    """
    w = bench.window()
    w.open("/")
    buttons = w.find("button.exb")
    see(buttons.count() == len(EXAMPLES), f"{buttons.count()} examples")
    for i, n in enumerate(EXAMPLES):
        buttons.nth(i).scroll_into_view_if_needed()
        w.page.wait_for_timeout(250)
        before = w.top()
        buttons.nth(i).click()
        w.page.wait_for_timeout(250)
        title = w.text("h1")
        see(title.startswith(saved_examples()[n]["goods"]), f"example {n} opened {title!r}")
        see(w.hash() == f"#example-{n}", f"example {n} has the address {w.hash()!r}")
        see(w.top() < 5, f"example {n} opens at {w.top():.0f}")
        w.back()
        see(buttons.count() == len(EXAMPLES), f"example {n}: Back does not show the list")
        see(abs(w.top() - before) < 6, f"example {n}: Back goes to {w.top():.0f}, not {before:.0f}")
        w.forward()
        see(w.text("h1") == title, f"example {n}: Forward shows {w.text('h1')!r}")
        w.button("First page").click()
        see(w.top() < 5 and not w.hash(), f"example {n}: the way back goes to {w.hash()!r}")


def check_about(bench, see):
    """
    The About page and "How it's built" open from the menu and from the footer, and lead back.
    """
    w = bench.window()
    w.open("/")
    for name, title in WORDS.items():
        for place in ("nav", ".foot"):
            w.find(f'{place} a[href="#{name}"]').click()
            w.page.wait_for_timeout(300)
            see(w.text("h1") == title, f"{place}: shows {w.text('h1')!r}")
            see(w.hash() == f"#{name}" and w.top() < 5, f"{place}: {w.hash()!r} at {w.top():.0f}")
            w.back()
            see("import duties" in w.text("h1"), f"{place}: Back shows {w.text('h1')!r}")
    w.find('nav a[href="#about"]').click()
    w.find('.foot a[href="#about"]').click()
    w.find('#app .two a[href="#built"]').click()
    see(w.text("h1") == WORDS["built"], f"from the About page: {w.text('h1')!r}")
    w.find("button.brand").click()
    w.page.wait_for_timeout(300)
    see("import duties" in w.text("h1"), "the name of the app does not lead to the first page")


def check_own_address(bench, see):
    """
    A link to an example or to a page of text opens it at once. An unknown one opens the first page.
    """
    for path, title in (
        *((f"/#{name}", title) for name, title in WORDS.items()),
        *((f"/#example-{n}", saved_examples()[n]["goods"]) for n in EXAMPLES),
        ("/#example-9999", "This app looks"),
        ("/#nothing", "This app looks"),
        ("/?page=nothing", "This app looks"),
    ):
        w = bench.window()  # a new one each time, like a visitor who follows a link
        w.open(path)
        see(w.text("h1").startswith(title), f"{path} shows {w.text('h1')!r}")
        lost = path in ("/#example-9999", "/#nothing")
        see(w.find(".lost").count() == lost, f"{path}: does it say that the page does not exist?")


def check_reload(bench, see):
    """
    Loading the page again keeps the visitor on the example that was open.
    """
    w = bench.window()
    w.open("/")
    w.find("button.exb").nth(1).click()
    before = w.text("h1")
    see("import duties" not in before, "the example does not open")
    w.reload()
    see(w.text("h1") == before, f"after loading again: {w.text('h1')!r}")
    w.page.wait_for_timeout(500)
    w.back()
    w.page.wait_for_timeout(1000)
    see("import duties" in w.text("h1"), f"then Back shows {w.text('h1')!r}")


def check_older_pages(bench, see):
    """
    The two older pages still open without an error, each with its first numbers or button.
    """
    w = bench.window()
    w.open("/?page=stage", OLDER["/?page=stage"])
    # all visitors share its reads, so after the first one the button has another name
    w.button(re.compile("(Read|Back to) the five acts")).wait_for(timeout=60_000)
    see(w.find('[data-testid="stException"]').count() == 0, "an error box on the stage page")
    w.open("/?page=classic", OLDER["/?page=classic"])
    w.page.wait_for_timeout(1500)
    see("8 of 8" in w.find('[data-testid="stMetricValue"]').all_inner_texts(), "8 of 8 is missing")
    w.frame.get_by_role("tab", name=re.compile("What is at stake")).click()
    w.find(".tdd-big").first.wait_for(timeout=60_000)
    euros = " ".join(w.find(".tdd-big").first.inner_text().split())
    see(euros == "215,720 to 250,120 euros", f"the amount is {euros!r}")
    see(w.find('[data-testid="stException"]').count() == 0, "an error box on the older demo")


def check_steps_back(bench, see):
    """
    After a click on a container, Back returns to the containers. With the reading window open, Back
    closes only the window. The focus returns to the button that was pressed.
    """
    w = bench.window()
    w.open("/")
    crate = w.find(".bays .crate[aria-label]").first
    name = crate.get_attribute("aria-label")
    crate.click()
    see(w.top() > 300, "the click on a container does not lead to the list")
    w.back()
    see(w.top() < 50, f"Back ends {w.top()} pixels down")
    see(w.focused() == name, f"after Back the focus is on {w.focused()!r}")
    w.button("Watch it read an act").click()
    w.back()
    see(w.find("[role=dialog]").count() == 0, "Back does not close the window")
    see(w.find("h1").is_visible() and w.hash() == "", f"Back also leaves the page: {w.hash()!r}")
    see(w.focused() == "Watch it read an act", f"after Back the focus is on {w.focused()!r}")
    w.button("Watch it read an act").click()
    w.show_saved()
    w.button("Open the full example").click()
    see(w.hash() == "#example-2656", f"the full example is at {w.hash()!r}")
    w.back()
    see(w.hash() == "" and w.find("[role=dialog]").count() == 0, "Back from there is not the start")


def check_inside_a_frame(bench, see):
    """
    Inside Streamlit's page, as online, every page and the reading window are one step in the
    history. Back and Forward go through all of them, and the visitor sees the right address.
    """
    w = bench.window()
    if bench.local:
        w.open_in_a_frame()
    else:
        w.open("/")
    start, about, act = "This app looks", "About this app", "Lightweight thermal paper"
    before = w.page.evaluate("history.length")

    def look(what, title, address, window=False):
        w.page.wait_for_timeout(1000)
        see(w.text("h1").startswith(title), f"{what}: shows {w.text('h1')[:40]!r}")
        see(w.hash() == address, f"{what}: the address is {w.hash()!r}")
        see(w.find("[role=dialog]").count() == window, f"{what}: the window is wrong")

    w.find("nav a", has_text="About").click()
    look("About", about, "#about")
    w.button("First page").click()
    look("First page", start, "")
    w.find("button.exb").first.click()
    look("the example", act, "#example-2656")
    w.button("Watch the app read this act").click()
    look("the window", act, "#example-2656", window=True)
    more = w.page.evaluate("history.length") - before
    see(more == 4, f"four clicks make {more} steps in the history")
    steps = [(start, ""), (about, "#about"), (start, ""), (act, "#example-2656")]
    for i in (3, 2, 1, 0):
        w.back()
        look(f"Back to {i}", *steps[i])
    for i in (1, 2, 3):
        w.forward()
        look(f"Forward to {i}", *steps[i])


def check_way_out(bench, see):
    """
    Inside Streamlit's page, Back leads out of the app: after a link to one page with the second
    press, and after a reload too. An older link with "#" opens the right page.
    """
    w = bench.window()

    def visit(part=""):
        w.page.goto("about:blank")
        if bench.local:
            w.open_in_a_frame(part)
        else:
            w.open("/" + part)
        w.page.wait_for_timeout(1000)

    def back(title, what):
        w.back()
        w.page.wait_for_timeout(1000)
        shown = w.text("h1") if w.page.url.startswith("http") else "nothing of the app"
        see(shown.startswith(title), f"{what}: Back shows {shown[:40]!r}")

    visit("?show=about")
    see(w.text("h1") == "About this app", f"the link shows {w.text('h1')[:40]!r}")
    w.button("First page").click()
    see(w.hash() == "", f"the first page is at {w.hash()!r}")
    # after a lost connection Streamlit writes the first address again
    w.page.evaluate("history.replaceState(history.state, '', '?show=about')")
    w.button(re.compile("^Show all")).click()
    see(w.hash() == "", f"an old address stays: {w.hash()!r}")
    back("About this app", "after a link")
    back("nothing", "after a link, the second time")

    visit()
    w.find("button.exb").first.click()
    w.page.wait_for_timeout(500)
    w.reload()
    w.page.wait_for_timeout(1000)
    see(w.text("h1").startswith("Lightweight thermal paper"), "the example is gone after a reload")
    back("This app looks", "after a reload")
    back("nothing", "after a reload, the second time")

    visit("#about")
    see(w.text("h1") == "About this app", f"the link with # shows {w.text('h1')[:40]!r}")
    see(w.hash() == "#about", f"the link with # ends at {w.hash()!r}")


def check_window_stays_with_its_page(bench, see):
    """
    The window opens again when its own page is loaded again, and not on another page.
    """
    w = bench.window()
    w.open("/#example-2656")
    w.button("Watch the app read this act").click()
    w.page.wait_for_timeout(500)
    w.reload()
    w.page.wait_for_timeout(1000)
    see(w.find("[role=dialog]").count() == 1, "the window is gone after the page loads again")
    w.page.goto("about:blank")
    w.open("/#example-2650")
    w.page.wait_for_timeout(1000)
    see(w.find("[role=dialog]").count() == 0, "the window opens on the page of another act")


# Streamlit's frame and our font come 0.9 seconds after the page, as on a slow connection
LATE = """let watched;
const watch = () => {
  if (document === watched) return;
  watched = document;
  new MutationObserver(() => document.querySelectorAll('style').forEach((s) => {
    if (s.late || !s.textContent.includes('font-family: Archivo')) return;
    s.late = s.textContent;
    s.textContent = '';
    setTimeout(() => { s.textContent = s.late; window.isLate = true; }, 900);
  })).observe(document, { childList: true, subtree: true });
};
watch();
// online the frame gets another document after this script has started
setInterval(watch, 5);"""


def check_part_with_a_late_font(bench, see):
    """
    A link to one part of the first page also ends there when the font comes late. A visitor who has
    scrolled in the meantime is left alone.
    """
    for scrolls in (False, True):
        w = bench.window()
        w.page.add_init_script(LATE)
        w.open("/#found")
        see(not w.frame.evaluate("!!window.isLate"), "the font is not late, so this tests nothing")
        if scrolls:
            w.page.mouse.move(600, 400)
            w.page.mouse.wheel(0, 500)
        w.frame.wait_for_function("window.isLate")
        w.page.wait_for_timeout(500)
        y = w.find("#found").bounding_box()["y"]
        if scrolls:
            see(y < -300, f"the visitor scrolled on and is taken back: {y:.0f}")
        else:
            see(-5 <= y <= 5, f"#found is {y:.0f} pixels down")


def check_addresses_of_parts(bench, see):
    """
    A link to one part of the first page opens there, an odd address opens the first page, and the
    browser tab names the page.
    """
    w = bench.window()
    for part in ("found", "examples", "trust"):
        w.open(f"/#{part}")
        w.page.wait_for_timeout(200)
        y = w.find(f"#{part}").bounding_box()["y"]
        left = w.frame.evaluate(
            "() => { const m = document.querySelector('[data-testid=\"stMain\"]');"
            " return m.scrollHeight - m.clientHeight - m.scrollTop; }"
        )
        see(-5 <= y <= 200 or left < 2, f"#{part} is {y:.0f} pixels down")
    for odd in ("constructor", "example-", "about/x", "example-2656x"):
        w.open(f"/#{odd}")
        see(w.text("h1").startswith("This app looks"), f"#{odd} shows {w.text('h1')[:60]!r}")
    if bench.local:  # online, Streamlit names the tab
        for path, name in [("/", "Trade Defence Desk"), ("/#about", "About | Trade Defence Desk")]:
            w.open(path)
            see(w.page.title() == name, f"{path}: the tab says {w.page.title()!r}")


def check_show_fewer(bench, see):
    """
    After "Show fewer" the button is still in view.
    """
    w = bench.window(height=600)
    w.open("/")
    show = w.button(re.compile("^Show all"))
    if not show.count():
        bench.skip("the list is short")
    show.click()
    fewer = w.button("Show fewer")
    fewer.scroll_into_view_if_needed()
    fewer.click()
    y = w.button(re.compile("^Show all")).bounding_box()["y"]
    see(0 <= y <= 600, f"the button ends {y:.0f} pixels down")
