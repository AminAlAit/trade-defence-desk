"""
One browser window on the app. It works the same on a laptop and on Streamlit Community Cloud,
where the app sits inside a frame.
"""

from __future__ import annotations

import re
import time

from playwright.sync_api import Browser, Error, Frame, Locator, Page

WAKE = re.compile("get this app back up", re.IGNORECASE)
# A copy of what Streamlit's own page around the app does online: it adds a step to the history for
# every new "#" it hears of, and it hands the "#" of its own address to the app.
# A script makes the frame, so the steps inside it are lost when the page is loaded again.
AROUND = """<!doctype html><title>around</title><body><script>
const inside = document.createElement('iframe');
document.body.append(Object.assign(inside, { src: '/', width: 1300, height: 800 }));
let known = location.hash, query = location.search;
const address = () => location.pathname + query + known;
const tell = () => known && frames[0].postMessage(
  { stCommVersion: 1, type: 'UPDATE_HASH', hash: known }, '*');
addEventListener('popstate', () => {
  query = location.search;
  if (known !== location.hash) { known = location.hash; tell(); }
});
addEventListener('message', ({ data: { type, hash, queryParams } }) => {
  if (type === 'GUEST_READY') tell();
  if (type === 'UPDATE_HASH') { known = hash; history.pushState({}, '', address()); tell(); }
  if (type === 'SET_CURRENT_PAGE_NAME') history.replaceState(history.state, '', address());
  if (type === 'SET_QUERY_PARAM') { query = queryParams; history.pushState({}, '', address()); }
})</script>"""
START = 180  # seconds; a page that slept online needs about a minute
START_HERE = 45  # ... and on a laptop
SCROLLER = '[data-testid="stMain"]'
# what a browser reports although nothing is wrong with the app
NOISE = re.compile(r"favicon|streamlitstatus|/_stcore/(health|host-config)", re.IGNORECASE)
# online: requests of Streamlit's own page around the app, for its sign-in and its statistics
HOST_PAGE = re.compile(
    r"heap-api\.com|cdn\.heapanalytics\.com|\.streamlit\.app/api/v\d/", re.IGNORECASE
)


class Window:
    """
    A fresh browser window, with everything that went wrong in it written down.
    """

    def __init__(
        self,
        browser: Browser,
        url: str,
        width: int = 1360,
        height: int = 850,
        new_reads: bool = True,
        **more,
    ):
        self.url = url.rstrip("/")
        self.patience = START_HERE if "localhost" in url else START
        self.context = browser.new_context(viewport={"width": width, "height": height}, **more)
        if not new_reads:  # the visitors share the new reads of a day
            self.context.add_init_script("window.deskSaved = 'saved'")
        self.page: Page = self.context.new_page()
        self.page.set_default_timeout(12_000)
        self.errors: list[str] = []
        self.hosts: set[str] = set()
        self.weight = 0
        self.page.on("console", self._console)
        self.page.on("pageerror", lambda e: self.errors.append(f"script: {e}"))
        self.page.on("response", self._response)
        self.sent = 0  # bytes the app sent over its open connection
        self.page.on("websocket", lambda s: s.on("framereceived", self._frame))
        self.frame: Frame = self.page.main_frame

    def _console(self, message) -> None:
        about = message.text + str(message.location)
        if message.type == "error" and not NOISE.search(about) and not HOST_PAGE.search(about):
            self.errors.append(f"console: {message.text[:200]} {message.location.get('url', '')}")

    def _response(self, response) -> None:
        if response.url.startswith("http"):
            if self._from_the_app(response):
                self.hosts.add(re.sub(r"^https?://([^/:]+).*", r"\1", response.url))
            self.weight += int(response.headers.get("content-length") or 0)

    def _from_the_app(self, response) -> bool:
        """
        Online, Streamlit's page around the app loads things of its own. Those are not ours.
        """
        if "localhost" in self.url:
            return True
        try:
            return "/~/+/" in response.frame.url
        except Error:  # a frame that is just being replaced
            return False

    def _frame(self, data) -> None:
        self.sent += len(data)

    def open(self, path: str = "/", ready: str = "h1") -> float:
        """
        Go to a page and wait until it is drawn. Gives the seconds this took.
        """
        if "localhost" not in self.url:  # online ?show= takes the place of #
            path = path.replace("/#", "/?show=")
            self.page.goto("about:blank")  # a visit of its own, not the same page loaded again
        start = time.monotonic()
        self.page.goto(self.url + path, wait_until="domcontentloaded", timeout=self.patience * 1000)
        return self._drawn(path, ready, start)

    def open_in_a_frame(self, part: str = "") -> None:
        """
        On a laptop: the app inside a page that handles its messages the way Streamlit's does.
        """
        own = self.url + "/around-the-app"
        host = {"allowedOrigins": [self.url], "useExternalAuthToken": False}
        self.page.route(own + "*", lambda r: r.fulfill(content_type="text/html", body=AROUND))
        self.page.route("**/_stcore/host-config", lambda r: r.fulfill(json=host))
        self.page.goto(own + part)
        self._drawn("the app in a frame", "h1", time.monotonic())

    def reload(self) -> None:
        start = time.monotonic()
        self.page.reload(wait_until="domcontentloaded", timeout=self.patience * 1000)
        self._drawn("the page loaded again", "h1", start)

    def _drawn(self, path: str, ready: str, start: float) -> float:
        while time.monotonic() - start < self.patience:
            wake = self.page.get_by_role("button", name=WAKE)
            if wake.count():
                wake.first.click()
            # online there are other frames too, such as the one of Streamlit's status page
            for frame in (f for f in self.page.frames if self._holds_the_app(f)):
                try:
                    if frame.locator(ready).first.is_visible():
                        self.frame = frame
                        return time.monotonic() - start
                except Exception:  # a frame that is just being replaced
                    continue
            self.page.wait_for_timeout(50)
        raise TimeoutError(f"{path} did not show {ready!r} within {self.patience} seconds")

    def _holds_the_app(self, frame: Frame) -> bool:
        return "localhost" in self.url or "/~/+/" in frame.url

    def settle(self) -> None:
        """
        Wait for the entrance of the numbers to end.
        """
        self.page.wait_for_timeout(1300)

    def resize(self, width: int, height: int = 850) -> None:
        self.page.set_viewport_size({"width": width, "height": height})
        self.page.wait_for_timeout(120)

    def find(self, selector: str, **more) -> Locator:
        return self.frame.locator(selector, **more)

    def unfold(self) -> None:
        """
        Open everything that is folded away.
        """
        self.find("details").evaluate_all("all => all.forEach(d => { d.open = true; })")

    def show_saved(self) -> None:
        """
        The saved read in the open window at once, unless the new read has already ended.
        """
        self.frame.locator(".pf button").first.wait_for()
        try:
            self.button("Show the saved result").click(timeout=1500)
        except Error:
            self.button("Read it again").wait_for()
        self.find(".steps details").nth(2).wait_for()  # the details follow

    def button(self, name: str | re.Pattern) -> Locator:
        """
        A button the visitor can press: with the window open, only one inside it.
        """
        usable = self.frame.locator("css=:not([inert] *)")
        return (
            self.frame.get_by_role("button", name=name).and_(usable).locator("visible=true").first
        )

    def text(self, selector: str = "#app") -> str:
        return " ".join(self.find(selector).first.inner_text().split())

    def hash(self) -> str:
        """
        The place in the address the visitor sees: after # on a laptop, after ?show= online.
        """
        return self.page.evaluate(
            "() => { const show = new URLSearchParams(location.search).get('show');"
            " return show ? '#' + show : location.hash; }"
        )

    def top(self) -> float:
        return self.frame.evaluate(f"document.querySelector('{SCROLLER}').scrollTop")

    def scroll(self, to: int) -> None:
        self.frame.evaluate(f"y => document.querySelector('{SCROLLER}').scrollTop = y", to)
        self.page.wait_for_timeout(250)

    def focused(self) -> str:
        """
        The text or label of the element that has the focus.
        """
        return self.frame.evaluate(
            """() => {
              let el = document.activeElement;
              while (el && el.shadowRoot && el.shadowRoot.activeElement)
                el = el.shadowRoot.activeElement;
              return el ? (el.getAttribute('aria-label') || el.innerText || el.tagName).trim() : '';
            }"""
        )

    def back(self) -> None:
        """
        The Back button. Pressed from inside the page, because the app sits in a frame online.
        """
        self.page.evaluate("history.back()")
        self.page.wait_for_timeout(300)

    def forward(self) -> None:
        self.page.evaluate("history.forward()")
        self.page.wait_for_timeout(300)

    def picture(self, path) -> None:
        self.page.screenshot(path=str(path))

    def close(self) -> None:
        self.context.close()
