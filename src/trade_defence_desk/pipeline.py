"""
The run modes of the desk: daily and replay (B-04). Backfill lives in `ingest.py`.

    tdd daily --days 7      find, download, triage and store what was published
    tdd replay              play back the stored steps of the last run
    tdd backfill            download 24 months of acts (ingest.py, download only)

Every step writes one `run_event` row: which step, which act, ok, failed or skipped, and
how long it took. The replay plays those rows back (docs/04_ARCHITECTURE.md, "Four ways
to run it").

The daily run stops at the sections of the act (`normalise`). The steps after it (parse,
extract, verify, ledger) are added to `process` as they reach main.

The sealed exam: an act in the exam is stored as hidden and is not cut into sections. A
daily run looks back a few days, so its acts are newer than the exam draw and cannot be
in the exam. For an older act without the exam key, the run hides the act to be safe.
"""

from __future__ import annotations

import time
from collections.abc import Callable, Generator
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from pathlib import Path
from typing import LiteralString, Protocol, cast

import httpx
import psycopg
from psycopg import sql

from trade_defence_desk.contracts.lane_a import ActSection
from trade_defence_desk.contracts.lane_b import Act
from trade_defence_desk.contracts.shared import Run, RunEvent, RunKind
from trade_defence_desk.exam import MissingKeyError, is_sealed
from trade_defence_desk.ingest import (
    STORE_DIR,
    FoundDocument,
    act_url,
    download_text,
    file_name,
    find_documents,
    fingerprint,
    save_compressed,
)
from trade_defence_desk.normalise import normalise
from trade_defence_desk.triage import triage

EXAM_DRAWN = date(2026, 11, 27)  # docs/10_EVALUATION.md, rule 2
SQL_DIR = Path("sql")
USER_AGENT = "trade-defence-desk (student project)"


# ------------------------------------------------------------------ where runs go


class Sink(Protocol):
    """Where a run writes its acts and its events. Postgres online, a list in the tests."""

    def known(self) -> set[str]: ...
    def start(self, run: Run) -> None: ...
    def event(self, event: RunEvent) -> None: ...
    def finish(self, run: Run) -> None: ...
    def save_act(self, act: Act, sections: list[ActSection]) -> None: ...
    def events(self, run_id: str | None) -> list[RunEvent]: ...


@dataclass
class MemorySink:
    """Keeps everything in lists. For tests and for a dry run without a database."""

    acts: dict[str, Act] = field(default_factory=dict)
    sections: dict[str, list[ActSection]] = field(default_factory=dict)
    runs: list[Run] = field(default_factory=list)
    log: list[RunEvent] = field(default_factory=list)

    def known(self) -> set[str]:
        return set(self.acts)

    def start(self, run: Run) -> None:
        self.runs.append(run)

    def event(self, event: RunEvent) -> None:
        self.log.append(event)

    def finish(self, run: Run) -> None:
        self.runs = [run if r.run_id == run.run_id else r for r in self.runs]

    def save_act(self, act: Act, sections: list[ActSection]) -> None:
        self.acts[act.celex] = act
        self.sections[act.celex] = sections

    def events(self, run_id: str | None) -> list[RunEvent]:
        if run_id is None and self.runs:
            run_id = max(self.runs, key=lambda r: r.started_at).run_id
        return sorted((e for e in self.log if e.run_id == run_id), key=lambda e: e.ts)


class PostgresSink:
    """Writes to the tables `act`, `act_section`, `run` and `run_event`."""

    def __init__(self, url: str) -> None:
        self.conn = psycopg.connect(url, autocommit=True, connect_timeout=3)

    def create_tables(self, folder: Path = SQL_DIR) -> None:
        """Run sql/*.sql in name order. Every file uses IF NOT EXISTS, so this is safe."""
        for path in sorted(folder.glob("*.sql")):
            text = cast(LiteralString, path.read_text(encoding="utf-8"))  # our own sql/ files
            self.conn.execute(sql.SQL(text))

    def known(self) -> set[str]:
        return {row[0] for row in self.conn.execute("SELECT celex FROM act")}

    def start(self, run: Run) -> None:
        self.conn.execute(
            "INSERT INTO run (run_id, kind, started_at) VALUES (%s, %s, %s)",
            [run.run_id, run.kind, run.started_at],
        )

    def event(self, event: RunEvent) -> None:
        self.conn.execute(
            "INSERT INTO run_event (run_id, ts, step, celex, status, detail, ms) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s)",
            [event.run_id, event.ts, event.step, event.celex, event.status, event.detail, event.ms],
        )

    def finish(self, run: Run) -> None:
        self.conn.execute(
            "UPDATE run SET finished_at = %s WHERE run_id = %s", [run.finished_at, run.run_id]
        )

    def save_act(self, act: Act, sections: list[ActSection]) -> None:
        row = act.model_dump()
        with self.conn.transaction():
            query = sql.SQL("INSERT INTO act ({}) VALUES ({}) ON CONFLICT (celex) DO NOTHING")
            self.conn.execute(
                query.format(
                    sql.SQL(", ").join(map(sql.Identifier, row)),
                    sql.SQL(", ").join(sql.Placeholder() * len(row)),
                ),
                list(row.values()),
            )
            for s in sections:
                self.conn.execute(
                    'INSERT INTO act_section (celex, section_id, kind, "order", text) '
                    "VALUES (%s, %s, %s, %s, %s) ON CONFLICT DO NOTHING",
                    [s.celex, s.section_id, s.kind, s.order, s.text],
                )

    def events(self, run_id: str | None) -> list[RunEvent]:
        if run_id is None:
            last = self.conn.execute(
                "SELECT run_id FROM run ORDER BY started_at DESC LIMIT 1"
            ).fetchone()
            if last is None:
                return []
            run_id = last[0]
        rows = self.conn.execute(
            "SELECT run_id, ts, step, celex, status, detail, ms FROM run_event "
            "WHERE run_id = %s ORDER BY ts, id",
            [run_id],
        )
        keys = ("run_id", "ts", "step", "celex", "status", "detail", "ms")
        return [RunEvent.model_validate(dict(zip(keys, row, strict=True))) for row in rows]


# ------------------------------------------------------------------ one run


class Recorder:
    """Times each step and writes one event per step."""

    def __init__(self, sink: Sink, kind: RunKind, now: Callable[[], datetime]) -> None:
        self.sink = sink
        self.now = now
        started = now()
        self.run = Run(run_id=f"{kind}-{started:%Y%m%dT%H%M%S%fZ}", kind=kind, started_at=started)
        self.failed = 0
        sink.start(self.run)

    def note(self, step: str, status: str, detail: str = "", celex: str | None = None) -> None:
        """An event for something that took no work, such as a skip."""
        self._write(step, celex, status, detail, self.now(), 0)

    @contextmanager
    def step(self, name: str, celex: str | None = None) -> Generator[list[str]]:
        """Run a step. Append text to the yielded list to put it in the event's detail."""
        started, clock = self.now(), time.perf_counter()
        detail: list[str] = []
        try:
            yield detail
        except Exception as error:
            ms = round((time.perf_counter() - clock) * 1000)
            self._write(name, celex, "failed", f"{type(error).__name__}: {error}", started, ms)
            raise
        ms = round((time.perf_counter() - clock) * 1000)
        self._write(name, celex, "ok", "; ".join(detail), started, ms)

    def close(self) -> Run:
        self.run = self.run.model_copy(update={"finished_at": self.now()})
        self.sink.finish(self.run)
        return self.run

    def _write(self, step: str, celex: str | None, status: str, detail: str, ts: datetime, ms: int):
        if status == "failed":
            self.failed += 1
        event = RunEvent.model_validate(
            {
                "run_id": self.run.run_id,
                "ts": ts,
                "step": step,
                "celex": celex,
                "status": status,
                "detail": detail[:500],
                "ms": ms,
            }
        )
        self.sink.event(event)


def hidden(doc: FoundDocument, sealed: Callable[[str], bool] = is_sealed) -> tuple[bool, str]:
    """Is this act in the sealed exam? Without the key an older act is hidden to be safe."""
    if doc.date_document > EXAM_DRAWN:
        return False, ""
    try:
        return sealed(doc.celex), ""
    except MissingKeyError:
        return True, "no exam key: hidden to be safe"


def process(
    rec: Recorder,
    sink: Sink,
    client: httpx.Client,
    doc: FoundDocument,
    store: Path | None,
    sealed: Callable[[str], bool] = is_sealed,
) -> None:
    """Download, triage and store one act. A failure is written as an event, not raised."""
    try:
        with rec.step("download", doc.celex) as note:
            raw = download_text(client, doc.celex)
            if store is not None:
                save_compressed(store / file_name(doc.celex), raw)
            note.append(f"{len(raw):,} bytes")
        with rec.step("triage", doc.celex) as note:
            kind = triage(doc.celex, doc.title)
            note.append(f"{kind.act_type} ({kind.confidence})")
    except Exception:
        return

    is_hidden, why = hidden(doc, sealed)
    sections: list[ActSection] = []
    if is_hidden:
        rec.note("normalise", "skipped", why or "sealed exam act", doc.celex)
    else:
        try:
            with rec.step("normalise", doc.celex) as note:
                sections = normalise(raw, doc.celex)
                note.append(f"{len(sections)} sections")
        except Exception:
            sections = []  # the act is still stored; the failed event says why

    try:
        with rec.step("store_act", doc.celex):
            act = Act.model_validate(
                {
                    "celex": doc.celex,
                    "kind": doc.kind,
                    "title": doc.title,
                    "act_type": kind.act_type,
                    "type_confidence": kind.confidence,
                    "date_document": doc.date_document,
                    "source_url": act_url(doc.celex),
                    "sha256": fingerprint(raw),
                    "bytes": len(raw),
                    "fetched_at": rec.now(),
                    "is_holdout_hidden": is_hidden,
                }
            )
            sink.save_act(act, sections)
    except Exception:
        return


def daily(
    sink: Sink,
    client: httpx.Client,
    today: date,
    days: int = 7,
    store: Path | None = STORE_DIR,
    now: Callable[[], datetime] = lambda: datetime.now(UTC),
    sealed: Callable[[str], bool] = is_sealed,
    pause: float = 1.0,
) -> Run:
    """One daily run. Looks back `days` days, so a missed day is caught next time."""
    rec = Recorder(sink, "daily", now)
    start = today - timedelta(days=days)
    try:
        with rec.step("find") as note:
            found = find_documents(client, start, today)
            note.append(f"{len(found)} documents from {start} to {today}")
    except Exception:
        return rec.close()

    known = sink.known()
    for doc in found:
        if doc.kind == "notice":
            rec.note("download", "skipped", "a notice: listed, not downloaded", doc.celex)
        elif doc.celex in known:
            rec.note("download", "skipped", "already stored", doc.celex)
        else:
            process(rec, sink, client, doc, store, sealed)
            time.sleep(pause)  # be polite to the server
    return rec.close()


# ------------------------------------------------------------------ replay


def replay(
    events: list[RunEvent],
    speed: float = 10.0,
    out: Callable[[str], None] = print,
    wait: Callable[[float], None] = time.sleep,
    longest_wait: float = 2.0,
) -> int:
    """Print stored events in order, with the gaps between them divided by `speed`.

    Speed 0 prints at once. A gap is never longer than `longest_wait` seconds, so a slow
    download does not stop the show.
    """
    if not events:
        out("[replay] no events for this run")
        return 1
    out(f"[replay] run {events[0].run_id}, {len(events)} steps, speed x{speed:g}")
    previous = events[0].ts
    for e in events:
        gap = (e.ts - previous).total_seconds()
        if speed > 0 and gap > 0:
            wait(min(gap / speed, longest_wait))
        previous = e.ts
        act = f" {e.celex}" if e.celex else ""
        detail = f": {e.detail}" if e.detail else ""
        out(f"[replay] {e.ts:%H:%M:%S} {e.step}{act} {e.status} ({e.ms} ms){detail}")
    return 0


def summary(run: Run, events: list[RunEvent]) -> str:
    """One line per status, for the end of a run."""
    counts = {s: sum(e.status == s for e in events) for s in ("ok", "failed", "skipped")}
    parts = ", ".join(f"{n} {s}" for s, n in counts.items())
    return f"run {run.run_id}: {len(events)} steps ({parts})"


def client() -> httpx.Client:
    return httpx.Client(headers={"User-Agent": USER_AGENT})
