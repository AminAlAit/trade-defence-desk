"""
From a small phone to a wide screen.
"""

from __future__ import annotations

import re

from qa.pages import DESK, WORDS
from qa.server import ROOT, App

SIZES = {320: 640, 375: 812, 414: 896, 768: 1024, 1024: 768, 1360: 850, 1920: 1080}
# text or buttons that stick out of the window, and text cut off by its own box
FAULTS = r"""() => {
  const root = document.querySelector('[data-testid="stBidiComponentIsolated"]').shadowRoot;
  const wide = document.documentElement.clientWidth, out = [];
  for (const el of root.querySelectorAll('#app *')) {
    const own = [...el.childNodes].some(c => c.nodeType === 3 && c.textContent.trim());
    if (!own || el.closest('.vh, svg')) continue;
    const style = getComputedStyle(el), box = el.getBoundingClientRect();
    if (!box.width || style.visibility === 'hidden') continue;
    const words = el.innerText.trim().slice(0, 40);
    if (box.right > wide + 1 || box.left < -1) out.push('outside the window: ' + words);
    if (style.overflowX !== 'visible' && el.scrollWidth > el.clientWidth + 1)
      out.push('cut off: ' + words);
  }
  const pane = root.querySelector('.panel');
  if (pane && pane.scrollWidth > pane.clientWidth + 1)
    out.push('the reading window scrolls sideways');
  return out;
}"""
SMALL = r"""() => {
  const root = document.querySelector('[data-testid="stBidiComponentIsolated"]').shadowRoot;
  const all = root.querySelectorAll('#app button, #app summary, #app nav a, #app .foot a');
  return [...all].map(el => {
    const b = el.getBoundingClientRect();
    return [el.innerText.trim().slice(0, 40) || el.getAttribute('aria-label'), b.width, b.height];
  }).filter(([, w, h]) => w && (w < 24 || h < 24)).map(([t, w, h]) => `${t}: ${w | 0} by ${h | 0}`);
}"""
RUNS_OUT = r"""all => all.filter(b => {
  const text = document.createRange(); text.selectNodeContents(b);
  const words = b.getBoundingClientRect(), box = b.parentElement.getBoundingClientRect();
  const icon = b.parentElement.querySelector('svg').getBoundingClientRect();
  const onIcon = r => r.top < words.bottom - 2 && r.right > icon.left + 1
    && r.bottom > icon.top + 3 && r.top < icon.bottom - 3;
  return words.right > box.right + 1 || words.bottom > box.bottom + 1
    || b.scrollWidth > b.clientWidth + 1 || [...text.getClientRects()].some(onIcon);
}).map(b => b.innerText)"""
WIDER = """() => { const m = document.querySelector('[data-testid="stMain"]');
  return m.scrollWidth - m.clientWidth; }"""


def _look(w, see, where):
    see(w.frame.evaluate(WIDER) <= 1, f"{where}: scrolls sideways")
    for fault in w.frame.evaluate(FAULTS):
        see(False, f"{where}: {fault}")
    for small in w.frame.evaluate(SMALL):
        see(False, f"{where}: too small to tap, {small}")


def check_widths(bench, see):
    """
    On seven screen sizes, no page scrolls sideways, no text is cut off and every button is large
    enough to tap.
    """
    w = bench.window()
    for path in DESK:
        w.open(path)
        w.settle()
        w.unfold()
        for width, height in SIZES.items():
            w.resize(width, height)
            _look(w, see, f"{width} wide, {path}")


def check_open_row_and_window(bench, see):
    """
    An open act and the reading window fit on a small phone, a tablet and a laptop.
    """
    for width in (320, 375, 768, 1360):
        w = bench.window(width, SIZES[width])
        w.open("/")
        w.find("button.rowb").first.click()
        _look(w, see, f"{width} wide, open act")
        w.button("Watch it read an act").click()
        w.show_saved()
        w.unfold()
        _look(w, see, f"{width} wide, reading window")
        box = w.find("[role=dialog]").bounding_box()
        see(box["x"] >= 0 and box["x"] + box["width"] <= width, f"{width} wide: window too wide")
        w.button("Read it again").scroll_into_view_if_needed()
        see(w.button("Read it again").is_visible(), f"{width} wide: the last button is hidden")


def check_large_text(bench, see):
    """
    The first page and the pages of text still work when the browser is zoomed to 200%.
    """
    w = bench.window(680, 425, device_scale_factor=2)
    for path in ("/", *(f"/#{name}" for name in WORDS)):
        w.open(path)
        w.settle()
        _look(w, see, f"200%, {path}")


def check_first_view(bench, see):
    """
    On a laptop, the title, the example and the button to watch a read are visible at once.
    """
    w = bench.window(1360, 768)
    w.open("/")
    w.settle()
    for name, spot in (
        ("title", w.find("h1")),
        ("example", w.find(".open").first),
        ("button", w.button(re.compile("Watch it read"))),
    ):
        box = spot.bounding_box()
        see(box and box["y"] >= 0 and box["y"] + box["height"] <= 768, f"the {name} is not in view")


def check_digits_in_one_row(bench, see):
    """
    The big digits of both readers stand in one row on every screen.
    """
    w = bench.window()
    w.open("/")
    w.settle()
    for width in (320, 344, 360, 366, 375, 414, 701, 821, 1024, 1241, 1360, 1920):
        w.resize(width)
        tops = w.find(".pair").evaluate_all("all => all.map(e => e.getBoundingClientRect().top)")
        see(max(tops) - min(tops) < 2, f"{width}: the digits break into rows")


def check_a_longer_record(bench, see):
    """
    With two acts a week for three months, the quay still fits: no name runs into its icon or out
    of its box, a phone shows acts and not only quiet days, and nothing scrolls sideways.
    """
    if not bench.local:
        bench.skip("only on a laptop")
    app = App(keep_keys=False, script=ROOT / "qa" / "longer_app.py")
    try:
        for width in (320, 375, 768, 1024, 1366, 1920):
            w = bench.window(width, url=app.url)
            w.open("/")
            w.settle()
            see(w.frame.evaluate(WIDER) <= 0, f"{width}: the page scrolls sideways")
            see(w.find(".bays .full:visible").count() >= 2, f"{width}: almost no act on the quay")
            faults = w.find(".bays .crate b:visible").evaluate_all(RUNS_OUT)
            see(not faults, f"{width}: out of its box: {faults[:3]}")
    finally:
        app.stop()
