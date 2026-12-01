"""
Traces, cost and speed (A-08): one Langfuse trace per act, and one cost report.

Tracing is on only when LANGFUSE_PUBLIC_KEY and LANGFUSE_SECRET_KEY are set, and never for
the sealed exam run. With tracing on, every model and tool call for one act sits inside one
trace named after the act. Cost and time per act come from the cached answers, so the
report also works without Langfuse.
"""

from __future__ import annotations

import json
import os
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from statistics import mean, quantiles


def tracing_on(exam: bool = False) -> bool:
    keys = os.environ.get("LANGFUSE_PUBLIC_KEY") and os.environ.get("LANGFUSE_SECRET_KEY")
    return bool(keys) and not exam


@contextmanager
def act_trace(celex: str, exam: bool = False) -> Generator[None]:
    """
    Everything inside this block is one trace, "act <celex>". Does nothing when tracing is off.
    """
    if not tracing_on(exam):
        yield
        return
    from langfuse import get_client
    from pydantic_ai import Agent

    client = get_client()
    Agent.instrument_all()
    with client.start_as_current_observation(name=f"act {celex}", metadata={"celex": celex}):
        yield
    client.flush()


def cost_and_speed(cache: Path) -> dict:
    """
    Cost per act in euros and the slow end of the time per act, from every cached answer.
    """
    from trade_defence_desk.extract import to_extraction  # extract imports this module

    answers = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(cache.glob("*.json"))]
    if not answers:
        return {"acts": 0}
    costs = [float(to_extraction(a).cost_eur or 0) for a in answers]
    seconds = [a["latency_ms"] / 1000 for a in answers]
    slow = quantiles(seconds, n=20)[-1] if len(seconds) > 1 else seconds[0]
    return {
        "acts": len(answers),
        "cost_per_act_eur": mean(costs),
        "cost_total_eur": sum(costs),
        "seconds_p95": slow,
        "seconds_max": max(seconds),
    }


def report(cache: Path) -> int:
    numbers = cost_and_speed(cache)
    if not numbers["acts"]:
        print(f"no cached model answers in {cache}")
        return 1
    print(
        f"{numbers['acts']} acts. Cost per act {numbers['cost_per_act_eur']:.5f} EUR "
        f"(total {numbers['cost_total_eur']:.4f} EUR). Slowest 5 % of acts above "
        f"{numbers['seconds_p95']:.1f} s, slowest {numbers['seconds_max']:.1f} s."
    )
    return 0
