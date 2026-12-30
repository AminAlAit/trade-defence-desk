"""
What the reading window shows of a read: the steps come from the read itself, not from saved texts.
"""

import gzip
import json
from pathlib import Path

import pytest

from trade_defence_desk import desk_data, desk_runs, free_reads, stage, stage_reads

ACTS = Path(__file__).parent / "fixtures" / "stage"
NUMBERS = ["2656", "2393", "2311", "2647", "2650"]


def raw(number: str) -> bytes:
    return gzip.decompress((ACTS / f"32026R{number}.xhtml.gz").read_bytes())


def finished(number: str, answer: dict | None = None, attempt: int = 1, **more) -> stage_reads.Read:
    celex = f"32026R{number}"
    answer = answer or free_reads.saved(celex)[0]
    company = stage.ACTS[celex].company
    f = stage.prepare(celex, raw(number), 1.25)
    verdict = stage.verdict(company, f, answer)
    return stage_reads.Read(
        celex, company, "done", 0.0, attempt, f, verdict, finished=31.0, answer=answer, **more
    )


@pytest.mark.parametrize("number", NUMBERS)
def test_the_file_with_the_saved_results_is_up_to_date(number):
    assert desk_data.saved_runs()[number] == desk_runs.saved_run(f"32026R{number}", raw(number))


def test_each_step_says_what_the_read_found():
    steps = desk_runs.run(finished("2656"), "2026/2656")["steps"]
    assert [s["said"] for s in steps] == [
        "Act 2026/2656, 19,216 words",
        "2 rates found",
        "2 rates found, by intellect-4",
        "13 of 13 are in the act, word for word",
        "Python and AI agree. Accepted.",
    ]
    assert steps[0]["took"] == "1.2 s"
    assert steps[4]["more"]["rows"][1] == ["All other imports", "70.5%", "70.5%", "Same"]


def test_a_different_answer_shows_as_different():
    """
    The model reads another rate for one producer, and one quote that is not in the act.
    """
    answer = json.loads(json.dumps(free_reads.saved("32026R2656")[0]))
    answer["model"] = "another-1"
    answer["reading"]["duty_rows"][0]["rate_text"] = "31,9"
    answer["reading"]["product_text"]["quote"] = "these words are not in the act"
    run = desk_runs.run(finished("2656", answer), "2026/2656")
    steps = run["steps"]
    assert run["kind"] == "person" and run["model"] == "another-1"
    assert steps[2]["more"]["rows"][0][1] == "31.9%"
    assert steps[3]["said"].startswith("12 of 13") and steps[3]["end"] == "warn"
    assert [q["text"] for q in steps[3]["more"]["quotes"] if not q["ok"]] == [
        "these words are not in the act"
    ]
    assert steps[4]["said"] == "1 of 2 rows differ. Needs a person."
    assert steps[4]["more"]["rows"][0][1:] == ["28.8%", "31.9%", "Differs"]


def test_an_answer_without_a_reading_is_not_hidden():
    answer = free_reads.saved("32026R2656")[0] | {"reading": {"nothing": "useful"}}
    run = desk_runs.run(finished("2656", answer), "2026/2656")
    assert run["steps"][2]["said"] == "No usable answer" and run["kind"] == "person"
    assert "useful" in run["steps"][2]["more"]["raw"]


def test_a_running_read_shows_what_is_there_so_far():
    f = stage.prepare("32026R2656", raw("2656"))
    heard = {"writing": True, "letters": 12, "tail": "{"}
    read = stage_reads.Read("32026R2656", "lidl", "ai_reading", 0.0, 1, f, heard=heard)
    run = desk_runs.run(read, "2026/2656")
    assert run["done"] == 2 and run["heard"] == heard
    assert run["steps"][1]["more"]["rows"] and run["steps"][2]["more"] is None


def test_the_last_five_new_reads_can_be_opened_again():
    runs = desk_runs.Runs()
    for i in range(1, 8):
        runs.of(finished("2311", attempt=i), "2311", "2026/2311")
    runs.of(finished("2311", attempt=8, saved="27 Dec 2026"), "2311", "2026/2311")  # not a new one
    assert [r["id"] for r in runs.past("2311")] == ["7", "6", "5", "4", "3"]
    assert runs.get("2311", "7")["steps"][2]["more"]["raw"]
    assert runs.get("2311", "1") is None and runs.past("2656") == []
