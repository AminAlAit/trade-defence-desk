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
        "Act 2026/2656, 19\N{NO-BREAK SPACE}216 words",
        "2 rates found",
        "2 rates found. It got 627 of the 19\N{NO-BREAK SPACE}216 words.",
        "13 of 13 are in the act, word for word. They don't cover the rates.",
        "Both read 28.8% and 70.5%. Accepted, but it can still be wrong.",
    ]
    assert steps[2]["more"]["facts"][0] == ["AI model", "intellect-4"]
    assert steps[0]["took"] == "1.2 s"
    assert steps[4]["more"]["rows"][1] == ["All other imports", "70.5%", "70.5%", "Same"]


def test_a_read_that_missed_one_of_two_duties_says_so():
    steps = desk_runs.run(finished("2650"), "2026/2650")["steps"]
    assert steps[2]["said"] == "67 rates found, one of two for each producer"
    assert steps[2]["end"] == "warn"
    assert steps[2]["more"]["head"] == ["Producer", "Anti-subsidy rate only"]
    assert steps[3]["said"] == "8 of 8 are in the act, word for word. They don't cover the rates."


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
    assert steps[3]["said"].startswith("12 of 13 passed, 1 did not.") and steps[3]["end"] == "warn"
    assert [(q["text"], q["why"]) for q in steps[3]["more"]["quotes"] if not q["ok"]] == [
        ("these words are not in the act", "Not word for word in the part of the act it names")
    ]
    assert steps[4]["said"] == "1 of 2 rows passed. Needs a person."
    assert steps[4]["more"]["rows"][0][1:] == ["28.8%", "31.9%", "Differs"]


@pytest.mark.parametrize(
    ("change", "said", "row"),
    [
        # the kind of producer does not count when the code is the same
        (
            {"category": "cooperating_not_sampled"},
            "Both read 28.8% and 70.5%. Accepted, but it can still be wrong.",
            "Same",
        ),
        ({"names": ["Mitsubishi"]}, "1 of 2 rows passed. Needs a person.", "Other name"),
        (None, "1 of 2 rows passed. Needs a person.", "Listed twice"),
    ],
)
def test_the_table_and_the_result_say_the_same(change, said, row):
    answer = json.loads(json.dumps(free_reads.saved("32026R2656")[0]))
    rows = answer["reading"]["duty_rows"]
    if change:
        rows[0] |= change
    else:
        rows.append(dict(rows[0]))
    last = desk_runs.run(finished("2656", answer), "2026/2656")["steps"][4]
    assert last["said"] == said and last["more"]["rows"][0][3] == row
    assert [r[3] for r in last["more"]["rows"][1:]] == ["Same"]
    if row != "Same":  # the difference can be seen
        assert last["more"]["rows"][0][1] != last["more"]["rows"][0][2]


def test_a_quote_with_the_wrong_place_is_not_called_missing():
    """
    The rates still count, only this one detail needs a person.
    """
    answer = json.loads(json.dumps(free_reads.saved("32026R2656")[0]))
    answer["reading"]["product_text"]["section_id"] = "art_99.1"
    steps = desk_runs.run(finished("2656", answer), "2026/2656")["steps"]
    whys = [q["why"] for q in steps[3]["more"]["quotes"] if not q["ok"]]
    assert whys == ["It names a part the act does not have"]
    assert steps[3]["end"] == "warn" and "Accepted" in steps[4]["said"]


def test_an_answer_without_a_reading_is_not_hidden():
    answer = free_reads.saved("32026R2656")[0] | {"reading": {"nothing": "useful"}}
    run = desk_runs.run(finished("2656", answer), "2026/2656")
    assert run["steps"][2]["said"] == "No usable answer" and run["kind"] == "person"
    assert "useful" in run["steps"][2]["more"]["raw"]


def test_an_old_answer_is_not_shown_as_a_new_one():
    read = finished("2656", saved="27 December 2026", reason="the AI models can't be reached")
    step = desk_runs.run(read, "2026/2656")["steps"][2]
    assert step["said"] == "No new answer. On 27 December 2026, intellect-4 found 2 rates."
    assert step["end"] == "warn" and step["took"] == ""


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
    old = {"saved": "27 Dec 2026", "reason": stage_reads.USED_UP}  # no AI model was asked
    runs.of(finished("2311", attempt=8, **old), "2311", "2026/2311")
    assert [r["id"] for r in runs.past("2311")] == ["7", "6", "5", "4", "3"]
    runs.of(finished("2311", attempt=9, **old | {"reason": "no answer"}), "2311", "2026/2311")
    assert runs.past("2311")[0]["id"] == "9" and runs.newest("2311") == "7"
    assert runs.get("2311", "7")["steps"][2]["more"]["raw"]
    assert runs.get("2311", "1") is None and runs.past("2656") == []
