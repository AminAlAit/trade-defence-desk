"""
Without a mouse, with a screen reader, with weak eyes, with motion switched off.
"""

from __future__ import annotations

from qa.pages import DESK

ROOT = "document.querySelector('[data-testid=\"stBidiComponentIsolated\"]').shadowRoot"
# contrast of each text with the plain colour behind it (WCAG 2.2: 4.5, or 3 for large text)
CONTRAST = (
    r"""() => {
  const root = """
    + ROOT
    + r""", out = [];
  const rgb = c => (c.match(/[\d.]+/g) || []).map(Number);
  const light = ([r, g, b]) => [r, g, b].map(v => { v /= 255;
    return v <= .04045 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4; })
    .reduce((s, v, i) => s + v * [.2126, .7152, .0722][i], 0);
  const behind = el => { for (let e = el; e; e = e.parentElement || e.getRootNode().host) {
    const s = getComputedStyle(e), c = rgb(s.backgroundColor);
    if (c.length && (c[3] === undefined || c[3] === 1)) return c; } return [255, 255, 255]; };
  let seen = 0;
  for (const el of root.querySelectorAll('#app *')) {
    if (![...el.childNodes].some(c => c.nodeType === 3 && c.textContent.trim())) continue;
    if (el.closest('.vh') || !el.getClientRects().length) continue;
    const s = getComputedStyle(el), size = parseFloat(s.fontSize), bold = +s.fontWeight >= 700;
    const a = light(rgb(s.color)), b = light(behind(el));
    const ratio = (Math.max(a, b) + .05) / (Math.min(a, b) + .05);
    seen++;
    if (ratio < (size >= 24 || (bold && size >= 18.66) ? 3 : 4.5))
      out.push(`${ratio.toFixed(1)}: ${el.innerText.trim().slice(0, 40)}`);
  }
  return [seen, out];
}"""
)
NAMELESS = (
    "() => [..."
    + ROOT
    + """.querySelectorAll('#app button, #app a')].filter(e => e.getClientRects().length
  && !(e.getAttribute('aria-label') || e.innerText).trim()).map(e => e.outerHTML.slice(0, 90))"""
)
HEADINGS = (
    "() => [..." + ROOT + ".querySelectorAll('#app h1, #app h2, #app h3')].map(h => +h.tagName[1])"
)
RING = """() => { let e = document.activeElement;
  while (e && e.shadowRoot && e.shadowRoot.activeElement) e = e.shadowRoot.activeElement;
  const s = getComputedStyle(e), b = e.getBoundingClientRect();
  const name = (e.getAttribute('aria-label') || e.innerText || e.tagName).trim().slice(0, 40);
  return { name, tag: e.tagName,
    ring: s.outlineStyle !== 'none' && parseFloat(s.outlineWidth) >= 2, y: b.y, h: b.height }; }"""


def check_contrast(bench, see):
    """
    All text stands out enough from its background, on every page and in the reading window.
    """
    w = bench.window()
    for path in DESK:
        w.open(path)
        w.settle()
        if path == "/":
            w.find("button.rowb").first.click()
        w.unfold()
        seen, faults = w.frame.evaluate(CONTRAST)
        see(seen > 20 and not faults, f"{path}: {'; '.join(faults[:6])}")
    w.button("Watch the app read this act").click()
    w.show_saved()
    w.unfold()
    _, faults = w.frame.evaluate(CONTRAST)
    see(not faults, f"reading window: {'; '.join(faults[:6])}")


def check_names_and_headings(bench, see):
    """
    Every button and link has a name, each page has one title, and no heading level is skipped.
    """
    w = bench.window()
    for path in DESK:
        w.open(path)
        w.unfold()
        nameless = w.frame.evaluate(NAMELESS)
        see(not nameless, f"{path}: no name on {nameless[:3]}")
        levels = w.frame.evaluate(HEADINGS)
        see(levels.count(1) == 1 and levels[0] == 1, f"{path}: headings {levels}")
        jumps = [b for a, b in zip(levels, levels[1:], strict=False) if b > a + 1]
        see(not jumps, f"{path}: a heading level is skipped in {levels}")
    see(w.frame.evaluate("document.documentElement.lang") == "en", "the page has no language")


def check_keyboard(bench, see):
    """
    The Tab key reaches the menu, the read button, the containers, the acts and the examples in
    this order, always with a visible ring and inside the window.
    """
    w = bench.window()
    w.open("/")
    w.settle()
    crate = w.find(".bays .crate[aria-label]").first.get_attribute("aria-label")
    act, example = (w.find(f"button.{c}").first.inner_text().strip() for c in ("rowb", "exb"))
    w.find("button.brand").focus()
    names = []
    for _ in range(60):
        w.page.keyboard.press("Tab")
        now = w.frame.evaluate(RING)
        if now["tag"] == "BODY" or (names and now["name"] == names[0]):
            break
        names.append(now["name"])
        see(now["ring"], f"no ring around {now['name']!r}")
        see(-2 <= now["y"] <= 850, f"{now['name']!r} is out of view")
    last = -1
    for what in (
        "New acts",
        "About",
        "Watch it read an act",
        crate,
        act,
        example,
        "Code on GitHub",
    ):
        place = names.index(what[:40]) if what[:40] in names else -1
        see(place > last, f"{what[:40]!r} is number {place + 1} for the Tab key, after {last + 1}")
        last = max(last, place)


def check_window_keyboard(bench, see):
    """
    In the reading window the Tab key stays inside, and the page behind does not scroll.
    """
    w = bench.window()
    w.open("/")
    w.button("Watch it read an act").focus()
    w.page.keyboard.press("Enter")
    w.show_saved()
    inside = "() => !!" + ROOT + ".activeElement.closest('[role=dialog]')"
    for key in ["Tab"] * 8 + ["Shift+Tab"] * 9:
        w.page.keyboard.press(key)
        see(w.frame.evaluate(inside), f"{key} leaves the window")
    w.find("#watch-note").click()  # a click on text takes the focus from the buttons
    w.page.keyboard.press("Tab")
    see(w.frame.evaluate(inside), "after a click on text, Tab leaves the window")
    w.find("#watch-note").click()
    w.page.keyboard.press("Escape")
    see(w.find("[role=dialog]").count() == 0, "after a click on text, Escape is dead")
    w.button("Watch it read an act").click()
    w.find(".pf button").last.focus()
    w.page.keyboard.press("Enter")
    w.button("Open the full example").wait_for()
    see(w.focused() == "Open the full example", f"the focus goes to {w.focused()!r}")
    before = w.top()
    w.page.mouse.move(60, 500)
    w.page.mouse.wheel(0, 600)
    w.page.wait_for_timeout(300)
    see(w.top() == before, "the page behind the window scrolls")
    box = w.find("[role=dialog]")
    see(box.get_attribute("aria-modal") == "true", "the window is not marked as one")


def check_no_motion(bench, see):
    """
    With motion switched off, everything is there at once and nothing moves.
    """
    w = bench.window(reduced_motion="reduce")
    w.open("/")
    moving = w.frame.evaluate(
        "() => " + ROOT + ".getAnimations().filter(a => a.playState === 'running').length"
    )
    see(moving == 0, f"{moving} things move")
    see(w.find(".same").is_visible(), "the result is not there")


def check_dark_system(bench, see):
    """
    On a computer set to dark colours the page keeps its own colours and stays readable.
    """
    w = bench.window(color_scheme="dark")
    w.open("/")
    w.settle()
    seen, faults = w.frame.evaluate(CONTRAST)
    see(seen > 20 and not faults, "; ".join(faults[:6]))


def check_large_text(bench, see):
    """
    With a larger text size in the browser the text grows, and nothing scrolls sideways.
    """
    for width in (1360, 390):
        w = bench.window(width)
        w.open("/")
        small = w.find(".lead").first.evaluate("e => parseFloat(getComputedStyle(e).fontSize)")
        w.frame.evaluate(
            "document.documentElement.style.setProperty('font-size', '20px', 'important')"
        )
        large = w.find(".lead").first.evaluate("e => parseFloat(getComputedStyle(e).fontSize)")
        see(large > 1.2 * small, f"{width}: the text stays at {large} pixels")
        wide = w.frame.evaluate(
            "() => { const m = document.querySelector('[data-testid=\"stMain\"]');"
            " return m.scrollWidth - m.clientWidth; }"
        )
        see(wide <= 0, f"{width}: {wide} pixels too wide")


def check_contrast_theme(bench, see):
    """
    In a Windows contrast theme the containers have an edge, and the picked act is marked.
    """
    w = bench.window(forced_colors="active")
    w.open("/")
    edge = "e => parseFloat(getComputedStyle(e).borderTopWidth)"
    see(w.find(".bays .crate").first.evaluate(edge) >= 1, "a container has no edge")
    w.button("Watch it read an act").click()
    mark = "e => parseFloat(getComputedStyle(e).outlineWidth)"
    see(w.find('.pick [aria-pressed="true"]').evaluate(mark) >= 2, "the picked act has no mark")
