"""
How the app is written: plain words, no leftovers, no claims we can't stand behind.
"""

from __future__ import annotations

import re

from qa.pages import DESK, OLDER, WORDS

# words nobody uses when they explain something to a friend
STIFF = """seamless leverage robust cutting-edge state-of-the-art unlock empower delve journey
game-changer effortless holistic innovative revolutionary passionate streamline elevate showcase
harness synergy next-generation world-class best-in-class comprehensive actionable landscape
testament realm tapestry pivotal boost supercharge transformative solution insights ecosystem
stakeholders deliverables utilise utilize facilitate plethora myriad crucial""".split()
# claims about duties the project never makes
CLAIMS = ["tax", "exempt", "final duty", "will cost", "legal advice from", "checked against TARIC"]
LEFTOVERS = ["undefined", "NaN", "null", "[object", "{{", "}}", "lorem", "TODO", "None", "nan%"]
DASHES = [chr(0x2014), chr(0x2013), " -" + "- "]
NAMES = re.compile(r"\b(Amin|Suma|Shiar)\b")
CREDIT = re.compile(
    r"\b(Amin|Suma|Shiar)'s\b|\blane [ABC]\b|\b[ABC]-\d\d\b|teammate", re.IGNORECASE
)


def _texts(bench) -> dict[str, str]:
    """
    All text of every page and of the reading window, with everything open. Without the words of
    the acts and of the AI model.
    """
    theirs = "pre, .found-q span, .behind dd"
    w = bench.window()
    texts = {}
    for path in DESK:
        w.open(path)
        if path == "/":
            w.unfold()
            show = w.button(re.compile("^Show all"))
            if show.count():
                show.click()
            parts = []
            rows = w.find("button.rowb")
            for i in range(rows.count()):
                rows.nth(i).click()
                parts.append(w.text())
            w.button("Watch it read an act").click()
            w.show_saved()
            w.unfold()
            w.find(theirs).evaluate_all("all => all.forEach(e => { e.hidden = true; })")
            parts.append(w.text("[role=dialog]"))
            texts[path] = " ".join(parts)
        else:
            w.unfold()
            texts[path] = w.text()
    return texts


def check_plain_words(bench, see):
    """
    No stiff, inflated or salesy words, no forbidden claims and no long dashes on any page.
    """
    for path, text in _texts(bench).items():
        for word in STIFF:
            see(not re.search(rf"\b{re.escape(word)}\b", text, re.I), f"{path}: {word!r}")
        for claim in CLAIMS:
            hit = re.search(rf"(.{{0,40}})\b{re.escape(claim)}\b", text, re.I)
            see(not hit, f"{path}: {hit and hit[0]!r}")
        for dash in DASHES:
            see(dash not in text, f"{path}: a long dash")


def check_leftovers(bench, see):
    """
    No holes, code or placeholder text on any page.
    """
    for path, text in _texts(bench).items():
        for word in LEFTOVERS:
            see(not re.search(rf"(?<!\w){re.escape(word)}(?!\w)", text), f"{path}: {word!r}")


def check_credits(bench, see):
    """
    The three names appear together: on the first page, on the About page and in the footer. No
    page says who made which part.
    """
    w = bench.window()
    for path in DESK:
        w.open(path)
        names = NAMES.findall(w.text())
        see(len(names) == (6 if path in ("/", "/#about") else 3), f"{path}: the names {names}")
        see(not CREDIT.search(w.text()), f"{path}: a credit for one part")
    for path, ready in OLDER.items():
        w.open(path, ready)
        w.page.wait_for_timeout(1500)
        text = " ".join(w.find('[data-testid="stApp"]').inner_text().split())
        see(not NAMES.search(text), f"{path}: a name")
        see(not CREDIT.search(text), f"{path}: a credit for one part")


def check_short_sentences(bench, see):
    """
    No sentence on the first page or a page of text has more than 30 words.
    """
    w = bench.window()
    for path in ("/", *(f"/#{name}" for name in WORDS)):
        w.open(path)
        w.unfold()
        blocks = w.find("#app p, #app li").all_inner_texts()
        for sentence in re.split(r"(?<=[.?!])\s+", "\n".join(blocks).replace("\n", " . ")):
            see(len(sentence.split()) <= 30, f"{path}: {sentence[:120]!r}")
