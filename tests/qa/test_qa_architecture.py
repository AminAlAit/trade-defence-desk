"""
Architecture and hygiene rules, checked by reading the source with ast. Each test states
what is true on main today, so a new import, print or secret turns it red.
"""

from __future__ import annotations

import ast
import json
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[2]
PKG = "trade_defence_desk"
WORD = "ex" + "am"
SEALED = PKG + "." + WORD
SKIP_DIRS = {"da" + "ta", "__pycache__", ".git", ".venv", ".ruff_cache", ".pytest_cache"}
TEXT_SUFFIXES = {".py", ".md", ".json", ".toml", ".txt", ".yaml", ".yml", ".cfg", ".sql"}

DIRECT_IMPORTERS = {"pipeline", "name_pairs", "notices", "synthetic_importer"}
PRINT_ALLOWED = {
    "cli",
    "cn_codes",
    "combine",
    "drafts",
    "evaluate",
    "extract",
    "ingest",
    "label_viewer",
    "labels",
    "name_matcher_eval",
    "name_matcher_train",
    "name_pairs",
    "planted",
    "practice",
    "store",
    "synthetic_importer",
    "traces",
    "triage",
}
# A Streamlit script: it draws the page when imported.
IO_AT_IMPORT = {"demo_app"}


def forbidden(rel: str) -> bool:
    """True for paths a QA test must never open."""
    low = rel.replace("\\", "/").lower()
    return WORD in low or "sealed" in low or any(p in SKIP_DIRS for p in low.split("/"))


def walk(root: Path, suffixes: set[str]) -> list[Path]:
    """Files under root, with forbidden paths dropped before anything opens them."""
    found = []
    for dirpath, dirnames, filenames in os.walk(root):
        rel_dir = Path(dirpath).relative_to(root).as_posix()
        dirnames[:] = [d for d in dirnames if not forbidden(f"{rel_dir}/{d}")]
        for name in filenames:
            rel = f"{rel_dir}/{name}"
            if Path(name).suffix in suffixes and not forbidden(rel):
                found.append(Path(dirpath) / name)
    return sorted(found)


def modules(src: Path) -> dict[str, Path]:
    """Module names inside the package ("" is the package itself) mapped to their file."""
    result = {}
    for path in walk(src, {".py"}):
        parts = list(path.relative_to(src).with_suffix("").parts)
        if parts[-1] == "__init__":
            parts.pop()
        result[".".join(parts)] = path
    return result


def imported_names(path: Path, mod: str) -> set[str]:
    """Every absolute dotted name a file imports, relative imports resolved."""
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    is_pkg = path.name == "__init__.py"
    here = [PKG, *mod.split(".")] if mod else [PKG]
    names: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom):
            if node.level:
                base = here if is_pkg else here[:-1]
                base = base[: len(base) - (node.level - 1)]
                stem = ".".join(base + ([node.module] if node.module else []))
            else:
                stem = node.module or ""
            names.add(stem)
            names.update(f"{stem}.{alias.name}" for alias in node.names)
    return names


def internal(names: set[str], known: set[str]) -> set[str]:
    """Package modules that importing these names runs, parent packages included."""
    hit = set()
    for name in names:
        if name != PKG and not name.startswith(PKG + "."):
            continue
        parts = name.split(".")[1:]
        for i in range(len(parts) + 1):
            prefix = ".".join(parts[:i])
            if prefix in known:
                hit.add(prefix)
    return hit


def graph(src: Path) -> dict[str, set[str]]:
    """Import edges between package modules, plus the sealed module as a leaf."""
    mods = modules(src)
    known = set(mods) | {WORD}
    return {m: internal(imported_names(p, m), known) - {m} for m, p in mods.items()}


def reaching(edges: dict[str, set[str]]) -> set[str]:
    """Modules that load the sealed module, directly or through others."""
    reach = {WORD}
    changed = True
    while changed:
        changed = False
        for mod, deps in edges.items():
            if mod not in reach and deps & reach:
                reach.add(mod)
                changed = True
    return reach - {WORD}


def direct_importers(edges: dict[str, set[str]]) -> set[str]:
    return {m for m, deps in edges.items() if WORD in deps}


def print_calls(path: Path) -> list[int]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return [
        node.lineno
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "print"
    ]


SRC = ROOT / "src" / PKG
QA = ROOT / "tests" / "qa"


@pytest.fixture(scope="module")
def edges() -> dict[str, set[str]]:
    return graph(SRC)


def test_contracts_import_only_contracts():
    """Guards the contract freeze: contracts depend on nothing else in the package."""
    bad = []
    for mod, path in modules(SRC).items():
        if mod != "contracts" and not mod.startswith("contracts."):
            continue
        for name in imported_names(path, mod):
            inside = name == PKG or name.startswith(PKG + ".")
            if inside and not name.startswith(PKG + ".contracts"):
                bad.append(f"{mod} imports {name}")
    assert not bad, bad


def test_direct_importers_of_sealed_module_are_known(edges):
    """A new module that imports the sealed module must be a deliberate decision."""
    found = direct_importers(edges)
    assert found == DIRECT_IMPORTERS, (
        f"new importers: {sorted(found - DIRECT_IMPORTERS)}, "
        f"gone: {sorted(DIRECT_IMPORTERS - found)}"
    )


def test_import_resolution_handles_all_forms(tmp_path):
    """The walker sees import x, from pkg import x, from pkg.x import y and relative forms."""
    pkg = tmp_path / PKG
    pkg.mkdir()
    (pkg / "__init__.py").write_text("")
    (pkg / f"{WORD}.py").write_text("")
    (pkg / "a.py").write_text(f"import {SEALED}\n")
    (pkg / "b.py").write_text(f"from {PKG} import other, {WORD}\n")
    (pkg / "c.py").write_text(f"from {SEALED} import thing\n")
    (pkg / "d.py").write_text(f"from . import {WORD}\n")
    (pkg / "e.py").write_text("from . import c\n")
    (pkg / "f.py").write_text("def g():\n    from .e import x\n")
    (pkg / "clean.py").write_text("import json\n")
    tree = graph(pkg)
    assert direct_importers(tree) == {"a", "b", "c", "d"}
    assert reaching(tree) == {"a", "b", "c", "d", "e", "f"}


def qa_import_targets(path: Path) -> set[str]:
    """Names a QA file imports, including import_module and __import__ with a string."""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    names = imported_names(path, "tests.qa")
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not node.args:
            continue
        func = node.func
        fname = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
        first = node.args[0]
        if fname in {"import_module", "__import__"} and isinstance(first, ast.Constant):
            names.add(str(first.value))
    return names


def test_qa_tests_never_import_modules_that_reach_sealed(edges):
    """QA tests stay clear of every module that loads the sealed module."""
    reach = reaching(edges)
    assert reach >= DIRECT_IMPORTERS
    known = set(edges) | {WORD}
    bad = []
    for path in walk(QA, {".py"}):
        hit = internal(qa_import_targets(path), known) & (reach | {WORD})
        if hit:
            bad.append(f"{path.name}: {sorted(hit)}")
    assert not bad, bad


def test_src_never_imports_tests():
    bad = [
        f"{mod or PKG} imports {name}"
        for mod, path in modules(SRC).items()
        for name in imported_names(path, mod)
        if name in {"tests", "conftest"} or name.startswith("tests.")
    ]
    assert not bad, bad


def test_print_calls_only_in_allowed_modules():
    """Library code logs or returns; only these command line modules may print."""
    bad = {}
    for mod, path in modules(SRC).items():
        lines = print_calls(path)
        if lines and mod not in PRINT_ALLOWED:
            bad[mod] = lines
    assert not bad, f"print() in modules outside the allowlist: {bad}"


def test_print_reference_is_not_a_call(tmp_path):
    """out=print passes the function along and is allowed; print(...) is a call."""
    ref = tmp_path / "ref.py"
    ref.write_text("def f(out=print):\n    out('x')\n")
    call = tmp_path / "call.py"
    call.write_text("def f():\n    print('x')\n")
    assert print_calls(ref) == []
    assert print_calls(call) == [2]


IMPORT_CHECK = """
import importlib, json, socket, sys
def refuse(*args, **kwargs):
    raise OSError("network used at import time")
socket.socket.connect = refuse
socket.create_connection = refuse
failed = {}
for name in json.loads(sys.argv[1]):
    try:
        importlib.import_module(name)
    except Exception as error:
        failed[name] = repr(error)
print(json.dumps({"failed": failed, "sealed": SEALED_NAME in sys.modules}))
"""


def test_sealed_free_modules_import_cleanly(edges):
    """Every module outside the sealed closure imports offline, and never loads it."""
    names = sorted(set(edges) - reaching(edges) - IO_AT_IMPORT)
    full = [PKG + "." + n if n else PKG for n in names]
    assert len(full) > 20
    env = {k: v for k, v in os.environ.items() if not k.startswith(("LANGFUSE", "ROUTER"))}
    env.pop("DATABASE_URL", None)
    code = IMPORT_CHECK.replace("SEALED_NAME", repr(SEALED))
    run = subprocess.run(
        [sys.executable, "-c", code, json.dumps(full)],
        capture_output=True,
        text=True,
        timeout=120,
        cwd=ROOT,
        env=env,
        check=False,
    )
    assert run.returncode == 0, run.stderr[-2000:]
    report = json.loads(run.stdout.strip().splitlines()[-1])
    assert report["failed"] == {}
    assert report["sealed"] is False


IPV4 = re.compile(r"(?<![\w.])(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})(?![\w.])")
# Loopback, "any address" and the three ranges reserved for documentation (RFC 5737).
IP_ALLOWED = ("127.0.0.1", "0.0.0.0")
IP_DOC_PREFIXES = ("192.0.2.", "198.51.100.", "203.0.113.")
BEARER = re.compile(r"Bearer\s+[A-Za-z0-9._~+/-]{16,}=*")
GITHUB = re.compile(
    r"\b(?:" + "gh" + "p_" + r"[A-Za-z0-9]{20,}|" + "github" + "_pat_" + r"\w{20,})"
)


def is_ipv4(groups: tuple[str, ...]) -> bool:
    return all(int(g) <= 255 for g in groups) and not all(len(g) == 1 for g in groups)


def secret_hits(roots: list[Path]) -> list[str]:
    hits = []
    for root in roots:
        for path in walk(root, TEXT_SUFFIXES):
            text = path.read_text(encoding="utf-8", errors="replace")
            where = path.relative_to(root.parent).as_posix()
            for match in IPV4.finditer(text):
                ip = match.group(0)
                if not is_ipv4(match.groups()) or ip in IP_ALLOWED:
                    continue
                if ip.startswith(IP_DOC_PREFIXES):
                    continue
                kind = (
                    "tailnet address"
                    if 64 <= int(match.group(2)) <= 127 and ip.startswith("100.")
                    else "IPv4 address"
                )
                hits.append(f"{where}: {kind} {ip}")
            for pattern, kind in ((BEARER, "bearer token"), (GITHUB, "GitHub token")):
                hits.extend(f"{where}: {kind}" for _ in pattern.finditer(text))
    return hits


def test_no_secrets_or_addresses_in_text_files():
    """Keeps server addresses and tokens out of the repository."""
    hits = secret_hits([ROOT / "src", ROOT / "tests", ROOT / "docs"])
    assert not hits, hits


def test_secret_scan_catches_planted_values(tmp_path):
    """The scan is not blind: each planted value is reported, the harmless ones are not."""
    root = tmp_path / "docs"
    root.mkdir()
    lines = [
        "server " + ".".join(["100", "101", "7", "9"]),
        "other " + ".".join(["10", "1", "2", "3"]),
        "Authorization: Bearer " + "abcdefghijklmnop1234",
        "gh" + "p_" + "a" * 30,
    ]
    (root / "bad.md").write_text("\n".join(lines))
    (root / "ok.md").write_text(
        "local 127.0.0.1, docs 192.0.2.10, version 1.2.3.4, f'Bearer {token}', 3.14.15"
    )
    hits = secret_hits([root])
    assert len(hits) == 4, hits
    assert all("bad.md" in h for h in hits)
    assert any("tailnet" in h for h in hits)


def qa_file_problems(path: Path) -> list[str]:
    """
    Paths into the sealed area, or files opened by a fixed path, in one QA file. Only
    strings the code uses count; docstrings and comments may name the rule.
    """
    tree = ast.parse(path.read_text(encoding="utf-8"))
    docstrings = set()
    for node in ast.walk(tree):
        body = getattr(node, "body", None)
        if isinstance(body, list) and body and isinstance(body[0], ast.Expr):
            docstrings.add(id(body[0].value))
    needles = ("da" + "ta/", "da" + "ta" + chr(92), SEALED, WORD + ".py", "test_" + WORD)
    problems = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Constant) and isinstance(node.value, str):
            if id(node) in docstrings:
                continue
            problems.extend(
                f"line {node.lineno}: string with {n!r}" for n in needles if n in node.value
            )
        if not isinstance(node, ast.Call) or not node.args:
            continue
        func = node.func
        fname = func.attr if isinstance(func, ast.Attribute) else getattr(func, "id", "")
        if fname in {"open", "Path"} and isinstance(node.args[0], ast.Constant):
            problems.append(f"line {node.lineno}: {fname}() with a fixed path")
    return problems


def test_qa_files_stay_out_of_sealed_paths():
    """QA tests build their inputs in tmp_path and never point at the sealed area."""
    bad = {}
    for path in walk(QA, {".py"}):
        if path.name == "conftest.py":
            continue
        problems = qa_file_problems(path)
        if problems:
            bad[path.name] = problems
    assert not bad, bad


def test_qa_file_check_catches_planted_values(tmp_path):
    bad = tmp_path / "planted.py"
    bad.write_text("p = 'da" + "ta/x'\nf = open('notes.txt')\n")
    good = tmp_path / "fine.py"
    good.write_text(
        "'''Nothing reads da" + "ta/.'''\ndef t(tmp_path):\n    (tmp_path / 'a').write_text('x')\n"
    )
    assert len(qa_file_problems(bad)) == 2
    assert qa_file_problems(good) == []
