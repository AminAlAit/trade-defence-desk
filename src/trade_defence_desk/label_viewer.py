"""
X-18: the labelling viewer. One page per act: the act's text on the left, the empty answer
file on the right. Nothing else: no parser rows, no model output, no network. The text is
read straight from the stored act, not through lane A's normaliser, so a label never
depends on the code it will grade.

    uv run python -m trade_defence_desk.label_viewer 32026R2393 32026R2311
    uv run python -m trade_defence_desk.label_viewer --out ~/tdd-labelling 32026R2393

The page is one self-contained HTML file. Open it in a browser, fill in the answer file,
and press "Download YAML". The draft is kept in the browser while you work.

Sealed exam acts (data/sealed_exam_fingerprints.txt) are written only outside the
repository, so the list of exam acts never reaches git (docs/10_EVALUATION.md, rule 3).
"""

from __future__ import annotations

import argparse
import gzip
import hashlib
import hmac
import html
import json
import os
import re
import sys
from pathlib import Path

from lxml import etree  # ty: ignore[missing-module-member]

ROOT = Path(__file__).resolve().parents[2]
ACT_DIRS = (ROOT / "data" / "sample_acts", ROOT / "data" / "acts")
FINGERPRINTS = ROOT / "data" / "sealed_exam_fingerprints.txt"
TEMPLATE = ROOT / "docs" / "examples" / "label_template.yaml"
DEFAULT_OUT = Path.home() / "tdd-labelling"
LABELLERS = ("lane_a", "lane_b", "lane_c")


class ViewerError(Exception):
    """A problem the person running the command can fix."""


def find_act(celex: str, dirs: tuple[Path, ...] = ACT_DIRS) -> Path:
    """
    The stored raw act. Lane B names files `<celex>.xhtml.gz` (ingest.file_name).
    """
    if not re.fullmatch(r"[0-9A-Z()]+", celex):
        raise ViewerError(f"{celex!r} does not look like a CELEX number")
    for folder in dirs:
        path = folder / f"{celex}.xhtml.gz"
        if path.exists():
            return path
    raise ViewerError(f"no stored act {celex} in " + ", ".join(str(d) for d in dirs))


def exam_fingerprints(path: Path = FINGERPRINTS) -> set[str]:
    if not path.exists():
        return set()
    lines = path.read_text(encoding="utf-8").splitlines()
    return {line.strip() for line in lines if line.strip() and not line.startswith("#")}


KEY_ENV = "TDD_EXAM_KEY"
KEY_FILE = Path.home() / ".tdd" / "exam_key"


def exam_key() -> bytes | None:
    """
    The exam key, read the same way as lane B's exam.py: TDD_EXAM_KEY, else ~/.tdd/exam_key,
    64 hex characters decoded to bytes. None when this laptop has no key (lane A).
    """
    value = os.environ.get(KEY_ENV, "").strip()
    if not value and KEY_FILE.exists():
        # utf-8-sig: Notepad and some PowerShell versions put an invisible mark first
        value = KEY_FILE.read_text(encoding="utf-8-sig").strip()
    if not value:
        return None
    if not re.fullmatch(r"[0-9a-fA-F]{64}", value):
        raise ViewerError(
            f"the exam key must be 64 hex characters (found {len(value)} characters); "
            f"check {KEY_FILE} or {KEY_ENV}"
        )
    return bytes.fromhex(value)


def is_exam_act(celex: str, fingerprints: set[str], key: bytes | None) -> bool:
    """
    HMAC-SHA256 of the CELEX number with the exam key, as in data/sealed_exam_fingerprints.txt.
    Without a key the exam cannot be recognised, so this returns False.
    """
    if key is None:
        return False
    return hmac.new(key, celex.encode("utf-8"), hashlib.sha256).hexdigest() in fingerprints


def practice_acts() -> set[str]:
    """
    Acts anyone may open without the exam key. Lane A's practice list (acts.practice_list,
    #92) when it is in this checkout, else the sample acts in data/sample_acts.
    """
    try:
        from trade_defence_desk.acts import practice_list  # ty: ignore[import-not-found]
    except ImportError:
        folder = ROOT / "data" / "sample_acts"
        return {p.name.removesuffix(".xhtml.gz") for p in folder.glob("*.xhtml.gz")}
    return set(practice_list())


def _clean(text: str) -> str:
    return " ".join(text.split())


def plain_sections(raw: bytes) -> list[tuple[str, str]]:
    """
    Every paragraph and every table row of the act, in reading order. No interpretation:
    table cells are joined with " | ".

    On purpose this does not use lane A's normaliser: the labeller must see the whole act,
    and the labels must not depend on the code they are used to grade.
    """
    root = etree.fromstring(raw, etree.HTMLParser())
    out: list[tuple[str, str]] = []
    for el in root.iter("p", "tr"):
        inside_table = any(a.tag == "table" for a in el.iterancestors())
        if el.tag == "p" and inside_table:
            continue
        if el.tag == "tr":
            if any(a.tag == "td" for a in el.iterancestors()):
                continue  # a table inside a cell: its text is already in the outer row
            cells = [c for c in el if c.tag in ("td", "th")]
            text = " | ".join(_clean("".join(c.itertext())) for c in cells)
        else:
            text = _clean("".join(el.itertext()))
        if text.strip(" |"):
            out.append((f"p_{len(out) + 1}", text))
    return out


def blank_label(celex: str, by: str = "lane_c", template: Path = TEMPLATE) -> str:
    return (
        template.read_text(encoding="utf-8")
        .replace("CELEX_HERE", celex)
        .replace("LABELLER_HERE", by)
    )


def render(
    celex: str, sections: list[tuple[str, str]], label: str, exam: bool, by: str = "lane_c"
) -> str:
    """
    The whole page. Only the act text and the blank label go in; both are escaped.
    """
    rows = "\n".join(
        f'<section id="{html.escape(sid)}"><a class="sid" href="#{html.escape(sid)}">'
        f"{html.escape(sid)}</a><p>{html.escape(text)}</p></section>"
        for sid, text in sections
    )
    banner = (
        '<p class="exam">Sealed exam act. Label from the act text only. '
        "Save your file outside the repository.</p>"
        if exam
        else ""
    )

    page = _PAGE.replace("__CELEX__", html.escape(celex))
    page = page.replace("__BANNER__", banner)
    page = page.replace("__SECTIONS__", rows)
    page = page.replace("__COUNT__", str(len(sections)))
    # JSON inside a script: escape "<" so the text can never close the script tag.
    page = page.replace("__LABEL_JSON__", json.dumps(label).replace("<", "\\u003c"))
    page = page.replace("__FILE_JSON__", json.dumps(f"{celex}.{by}.yaml"))
    return page.replace("__CELEX_JSON__", json.dumps(celex))


def _inside(path: Path, folder: Path) -> bool:
    try:
        path.resolve().relative_to(folder.resolve())
        return True
    except ValueError:
        return False


_READ_KEY: bytes = b"<read the key>"


def build(
    celex: str,
    out_dir: Path,
    fingerprints: set[str] | None = None,
    key: bytes | None = _READ_KEY,
    by: str = "lane_c",
) -> Path:
    """
    Write `<out_dir>/<celex>.html` and return its path.
    """
    fingerprints = exam_fingerprints() if fingerprints is None else fingerprints
    key = exam_key() if key is _READ_KEY else key
    if key is None and celex not in practice_acts():
        # Without the key an exam act cannot be recognised, so only practice acts open.
        raise ViewerError(f"{celex} is not on the practice list (without the exam key)")
    exam = is_exam_act(celex, fingerprints, key)
    if exam and _inside(out_dir, ROOT):
        raise ViewerError(
            f"{celex} is a sealed exam act: write it outside the repository "
            f"(for example --out {DEFAULT_OUT})"
        )
    raw = gzip.decompress(find_act(celex).read_bytes())
    page = render(celex, plain_sections(raw), blank_label(celex, by), exam, by)
    out_dir.mkdir(parents=True, exist_ok=True)
    target = out_dir / f"{celex}.html"
    target.write_text(page, encoding="utf-8")
    return target


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Labelling viewer: act text next to a blank label")
    parser.add_argument("celex", nargs="+", help="one or more CELEX numbers, e.g. 32026R2393")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT, help=f"default {DEFAULT_OUT}")
    parser.add_argument("--by", choices=LABELLERS, default="lane_c", help="who labels")
    args = parser.parse_args(argv)
    failed = 0
    for celex in args.celex:
        try:
            print(build(celex, args.out.expanduser(), by=args.by))
        except ViewerError as exc:
            print(f"error: {exc}", file=sys.stderr)
            failed += 1
    return 1 if failed else 0


_PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta http-equiv="Content-Security-Policy"
      content="default-src 'none'; style-src 'unsafe-inline'; script-src 'unsafe-inline'">
<title>Label __CELEX__</title>
<style>
:root { --bg: #fbfaf7; --fg: #1d1d1b; --muted: #6b6a66; --line: #e2dfd8; --panel: #ffffff;
        --mark: #fff1a8; --warn: #9a3412; color-scheme: light; }
@media (prefers-color-scheme: dark) {
  :root { --bg: #161615; --fg: #ecebe6; --muted: #a3a19a; --line: #34332f; --panel: #1f1f1d;
          --mark: #5c4d00; --warn: #fdba74; color-scheme: dark; }
}
* { box-sizing: border-box; }
html, body { height: 100%; margin: 0; }
body { background: var(--bg); color: var(--fg);
       font: 15px/1.55 system-ui, -apple-system, "Segoe UI", sans-serif; }
header { display: flex; gap: 12px; align-items: center; flex-wrap: wrap;
         padding: 10px 16px; border-bottom: 1px solid var(--line); }
header h1 { font-size: 16px; margin: 0 12px 0 0; }
header input { flex: 1 1 200px; padding: 6px 10px; border: 1px solid var(--line);
               border-radius: 6px; background: var(--panel); color: var(--fg); }
button { padding: 6px 12px; border: 1px solid var(--line); border-radius: 6px;
         background: var(--panel); color: var(--fg); cursor: pointer; font: inherit; }
.muted { color: var(--muted); font-size: 13px; }
.exam { margin: 0; padding: 8px 16px; color: var(--warn); font-weight: 600;
        border-bottom: 1px solid var(--line); }
main { display: grid; grid-template-columns: 1fr 1fr; height: calc(100% - 52px); }
@media (max-width: 900px) { main { grid-template-columns: 1fr; height: auto; } }
#act { overflow: auto; padding: 8px 20px 40px; border-right: 1px solid var(--line); }
#act section { padding: 6px 0; border-bottom: 1px dashed var(--line); }
#act section.hidden { display: none; }
#act p { margin: 2px 0 0; white-space: pre-wrap; }
.sid { font: 12px ui-monospace, monospace; color: var(--muted); text-decoration: none; }
mark { background: var(--mark); color: inherit; }
#answer { display: flex; flex-direction: column; padding: 8px 16px 16px; min-height: 60vh; }
textarea { flex: 1; width: 100%; padding: 10px; border: 1px solid var(--line);
           border-radius: 6px; background: var(--panel); color: var(--fg);
           font: 13px/1.5 ui-monospace, "Cascadia Code", Menlo, monospace; resize: none; }
.bar { display: flex; gap: 8px; align-items: center; margin: 8px 0; flex-wrap: wrap; }
</style>
</head>
<body>
<header>
  <h1>Label __CELEX__</h1>
  <input id="find" type="search" placeholder="Find in the act, e.g. TARIC, invoice, Annex">
  <span class="muted" id="hits">__COUNT__ sections</span>
</header>
__BANNER__
<main>
  <div id="act">
__SECTIONS__
  </div>
  <div id="answer">
    <div class="bar">
      <button id="download">Download YAML</button>
      <button id="copy">Copy</button>
      <button id="reset">Start again</button>
      <span class="muted" id="timer">0 min</span>
      <span class="muted" id="saved"></span>
    </div>
    <textarea id="label" spellcheck="false" aria-label="Answer file"></textarea>
  </div>
</main>
<script>
const CELEX = __CELEX_JSON__;
const FILE = __FILE_JSON__;
const BLANK = __LABEL_JSON__;
const KEY = "tdd-label-" + CELEX;
const area = document.getElementById("label");
const saved = document.getElementById("saved");

function load() {
  try { return localStorage.getItem(KEY) || BLANK; } catch (e) { return BLANK; }
}
function store() {
  try { localStorage.setItem(KEY, area.value); saved.textContent = "draft kept"; }
  catch (e) { saved.textContent = "draft not kept: download often"; }
}
area.value = load();
area.addEventListener("input", store);

const started = Date.now();
function minutes() { return Math.max(1, Math.round((Date.now() - started) / 60000)); }
setInterval(() => {
  document.getElementById("timer").textContent = minutes() + " min";
}, 30000);

document.getElementById("download").addEventListener("click", () => {
  let text = area.value;
  if (/^minutes_spent:\\s*$/m.test(text)) {
    text = text.replace(/^minutes_spent:\\s*$/m, "minutes_spent: " + minutes());
    area.value = text; store();
  }
  const url = URL.createObjectURL(new Blob([text], { type: "text/yaml" }));
  const a = document.createElement("a");
  a.href = url; a.download = FILE; a.click();
  URL.revokeObjectURL(url);
});
document.getElementById("copy").addEventListener("click", async () => {
  try { await navigator.clipboard.writeText(area.value); saved.textContent = "copied"; }
  catch (e) { area.select(); saved.textContent = "press Ctrl+C"; }
});
document.getElementById("reset").addEventListener("click", () => {
  if (confirm("Throw away this draft and start from the blank file?")) {
    area.value = BLANK; store();
  }
});

const sections = Array.from(document.querySelectorAll("#act section"));
const texts = sections.map(s => s.querySelector("p").textContent);

function show(p, text, q) {
  p.replaceChildren();
  if (!q) { p.textContent = text; return; }
  const lower = text.toLowerCase();
  let from = 0, at;
  while ((at = lower.indexOf(q, from)) !== -1) {
    p.append(text.slice(from, at));
    const mark = document.createElement("mark");
    mark.textContent = text.slice(at, at + q.length);
    p.append(mark);
    from = at + q.length;
  }
  p.append(text.slice(from));
}

document.getElementById("find").addEventListener("input", (event) => {
  const q = event.target.value.trim().toLowerCase();
  let hits = 0;
  sections.forEach((s, i) => {
    const found = !q || texts[i].toLowerCase().includes(q);
    s.classList.toggle("hidden", !found);
    if (found && q) hits += 1;
    show(s.querySelector("p"), texts[i], found ? q : "");
  });
  document.getElementById("hits").textContent =
    q ? hits + " sections contain it" : sections.length + " sections";
});
</script>
</body>
</html>
"""


if __name__ == "__main__":
    raise SystemExit(main())
