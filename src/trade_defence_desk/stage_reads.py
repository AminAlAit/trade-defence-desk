"""
The five reads behind the stage page: one thread per act, started once on the Germany click.
Each thread fetches the act, lets Python read the table, asks the AI Router fresh, and works
out the verdict. The page only reads copies of the state. No Streamlit here.
"""

from __future__ import annotations

import itertools
import os
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, replace

from trade_defence_desk import demo, stage

SLOW = 210.0  # seconds; after this the board says the read is taking longer
LIMIT = 600.0  # seconds; the router's own lane 1 limit, after this the read has failed
TOO_LATE = 5.0  # seconds; with less time left a new read is not worth asking for
READING = ("waiting", "fetched", "python_read", "ai_reading")
USED_UP = "today's new reads are used up"


class NotReached(demo.LiveFailed):
    """
    No AI model saw the question: no key, a refused key or no network.
    """


@dataclass(frozen=True)
class Read:
    celex: str
    company: str  # the company's key: lidl
    stage: str  # waiting, fetched, python_read, ai_reading, done or failed
    started: float  # time.time()
    attempt: int
    fetched: stage.Fetched | None = None
    verdict: stage.Verdict | None = None
    reason: str = ""  # why it failed, or why a saved read shows instead
    finished: float | None = None
    slow: bool = False  # still reading, past SLOW
    saved: str = ""  # the date of a saved read; empty for a new one
    answer: dict | None = None  # what the AI model gave back
    heard: dict | None = None  # the public page: how far the AI model is, while it still reads

    @property
    def status(self) -> str:
        """
        One word for a chip: reading, accepted, to_person, registered or failed.
        """
        if self.verdict is not None:
            return self.verdict.status
        return "failed" if self.stage == "failed" else "reading"

    @property
    def seconds(self) -> float:
        return (self.finished or time.time()) - self.started


def read_now(fetched: stage.Fetched) -> dict:
    """
    A fresh read through the AI Router, never from a cache or a recording.
    """
    return demo.read_live(fetched.act).answer


def _limit() -> float:
    return float(os.environ.get("STAGE_READ_LIMIT", LIMIT))


def _slow() -> float:
    return float(os.environ.get("STAGE_SLOW_AFTER", SLOW))


def too_slow(limit: float) -> str:
    wait = f"{limit / 60:g} minutes" if limit >= 60 else f"{limit:g} seconds"
    return f"The AI model gave no answer within {wait}."


def _plain(e: Exception, step: str) -> str:
    if isinstance(e, demo.LiveFailed):
        text = str(e)
        return text[0].upper() + text[1:] + "."
    print(f"{step}: {type(e).__name__}: {e}")  # the details are for the log only
    return f"{step}."


def _no_new_read(e: Exception) -> str:
    """
    Why a saved read shows, as the end of a sentence.
    """
    if isinstance(e, NotReached):
        return "the AI models can't be reached right now"
    return str(e) if isinstance(e, demo.LiveFailed) else "the free AI models gave no answer"


class Board:
    def __init__(
        self,
        read: Callable[..., dict] = read_now,
        fetch: Callable[[str], bytes] = stage.fetch,
        limit: float | None = None,
        slow: float | None = None,
        saved: Callable[[str], tuple[dict, str] | None] | None = None,
        allowed: Callable[[], bool] | None = None,
        give_back: Callable[[], None] | None = None,
        at_once: int | None = None,
        patience: float | None = None,
    ):
        self.read = read
        self.fetch = fetch
        self.limit = _limit() if limit is None else limit
        self.slow = _slow() if slow is None else slow
        self.saved = saved  # the public page: a saved read when no new one can be had
        self.allowed = allowed  # the public page: may one more act be read today?
        self.give_back = give_back  # ... and a read that reached no model does not count
        self.patience = patience  # the public page: seconds from the click to a saved read
        self._turns = threading.Semaphore(at_once) if at_once else None  # None: all together
        self._lock = threading.Lock()
        self._verdict_lock = threading.Lock()  # the name matcher loads once, not five times
        self._reads: dict[str, Read] = {}
        self._attempts = itertools.count(1)

    def start(self) -> bool:
        """
        Start all five reads. False if they were started already.
        """
        with self._lock:
            if self._reads:
                return False
            for celex in stage.all_acts():
                self._begin(celex)
        return True

    def retry(self, celex: str) -> bool:
        """
        A new read for one act, only if its last one failed.
        """
        stage.guard(celex)
        with self._lock:
            if celex not in self._reads or self._now(self._reads[celex]).stage != "failed":
                return False
            self._begin(celex)
        return True

    def ask(self, celex: str) -> bool:
        """
        A new read of one act. A read that still runs is shared, not started twice.
        """
        stage.guard(celex)
        with self._lock:
            if celex in self._reads and self._now(self._reads[celex]).stage in READING:
                return False
            self._begin(celex)
        return True

    def reset(self) -> None:
        """
        Forget every read; threads still running are ignored when they finish. On the public page
        only when none is running, or a loop of clicks piles up reads.
        """
        with self._lock:
            running = any(self._now(r).stage in READING for r in self._reads.values())
            if self.patience is None or not running:
                self._reads = {}

    def state(self) -> dict[str, Read]:
        with self._lock:
            return {celex: self._now(r) for celex, r in self._reads.items()}

    def get(self, celex: str) -> Read | None:
        return self.state().get(celex)

    def summary(self) -> str:
        done = sum(r.stage == "done" for r in self.state().values())
        return f"{done} of {len(stage.all_acts())} read"

    def landed(self) -> bool:
        reads = self.state().values()
        return bool(reads) and all(r.stage in ("done", "failed") for r in reads)

    def _now(self, read: Read) -> Read:
        if read.stage not in READING:
            return read
        waited = time.time() - read.started
        if waited > self.limit:
            return replace(
                read,
                stage="failed",
                reason=too_slow(self.limit),
                finished=read.started + self.limit,
            )
        return replace(read, slow=waited > self.slow)

    def _begin(self, celex: str) -> None:
        key = stage.guard(celex).company
        read = Read(celex, key, "waiting", time.time(), next(self._attempts))
        self._reads[celex] = read
        threading.Thread(target=self._work, args=(read,), daemon=True).start()

    def _set(self, read: Read, **changes) -> bool:
        """
        Write to the board only if this is still the act's newest attempt.
        """
        with self._lock:
            now = self._reads.get(read.celex)
            if now is None or now.attempt != read.attempt:
                return False
            self._reads[read.celex] = replace(now, **changes)
            return True

    def _left(self, read: Read) -> float | None:
        """
        Seconds until the saved read shows, counted from the click. None: no such limit.
        """
        return None if self.patience is None else read.started + self.patience - time.time()

    def _new(self, read: Read, fetched: stage.Fetched) -> dict:
        """
        A new answer, once it is this act's turn. Raises when time or today's reads run out.
        """
        left = self._left(read)
        wait = None if left is None else max(0.0, left)
        if self._turns and not self._turns.acquire(timeout=wait):
            raise demo.LiveFailed("other reads took all the time")
        try:
            left = self._left(read)
            if left is not None and left < TOO_LATE:
                raise demo.LiveFailed("other reads took all the time")
            # after Start over nobody waits for this read, so it is not asked
            if not self._set(read, stage="ai_reading"):
                raise demo.LiveFailed("the page was started over")
            if self.allowed is not None and not self.allowed():
                raise demo.LiveFailed(USED_UP)
            if left is None:
                return self.read(fetched)
            return self.read(fetched, timeout=left, heard=lambda how: self._set(read, heard=how))
        except NotReached:
            if self.give_back is not None:
                self.give_back()
            raise
        finally:
            if self._turns:
                self._turns.release()

    def _answer(self, read: Read, fetched: stage.Fetched) -> tuple[dict, str, str]:
        """
        A new answer and no date, or the saved one, its date and why no new one can be had.
        """
        kept = self.saved(fetched.celex) if self.saved else None
        try:
            return self._new(read, fetched), "", ""
        except Exception as e:
            if kept is None:
                raise
            print("no new read, showing the saved one:", type(e).__name__)
            now = self.get(read.celex)
            if now and now.heard and not isinstance(e, demo.LiveFailed):
                return *kept, "the AI model did not finish in time"
            return *kept, _no_new_read(e)

    def _work(self, read: Read) -> None:
        step = "The act could not be downloaded"
        try:
            start = time.perf_counter()
            raw = self.fetch(read.celex)
            if not self._set(read, stage="fetched"):
                return  # started over: nobody waits for this read
            step = "Python could not read the act"
            fetched = stage.prepare(read.celex, raw, time.perf_counter() - start)
            self._set(read, stage="python_read", fetched=fetched)
            step = "The AI model gave no answer"
            answer, saved, reason = self._answer(read, fetched)
            step = "The verdict could not be worked out"
            with self._verdict_lock:
                verdict = stage.verdict(read.company, fetched, answer)
        except Exception as e:  # a thread never crashes the page
            self._set(read, stage="failed", reason=_plain(e, step), finished=time.time())
            return
        self._set(
            read,
            stage="done",
            verdict=verdict,
            answer=answer,
            saved=saved,
            reason=reason,
            finished=time.time(),
        )
