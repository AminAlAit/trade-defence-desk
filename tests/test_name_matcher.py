"""Tests for the name matcher (B-10).

The names in the example-04 tests are the real act names and the invented invoice names
of docs/examples/04_WHOSE_NAME_IS_IT.md. The training stream is tested on a tiny made-up
file in the OpenSanctions format, so no download is needed.
"""

import gzip
import json

import numpy as np
import pytest
from sklearn.linear_model import LogisticRegression

from trade_defence_desk.name_matcher import (
    FEATURES,
    Cutoffs,
    Matcher,
    baseline_score,
    choose_cutoffs,
    compact,
    distinctive,
    match_supplier,
    related_hint,
    signals,
    split_of,
    stream_pairs,
    tier_of,
)
from trade_defence_desk.name_pairs import clean_key

UNIBON_ACT = "Hubei Unibon nonwovens Co Ltd"


def sig(a: str, b: str) -> dict[str, float]:
    return dict(zip(FEATURES, signals(a, b), strict=True))


# ------------------------------------------------------------------ the signals of example 04


def test_one_signal_per_feature_name():
    assert len(signals("A Co Ltd", "B Co Ltd")) == len(FEATURES)


def test_hyphen_and_plural_do_not_change_the_compact_name():
    assert compact(clean_key("Hubei Unibon Non-Woven Co., Ltd.")) == compact(clean_key(UNIBON_ACT))


def test_place_and_business_words_are_not_distinctive():
    assert distinctive(clean_key("Hubei Unibon Non-Woven Co., Ltd.")) == {"unibon"}


def test_pair_4_same_entity_agrees_on_every_word_signal():
    s = sig("Hubei Unibon Non-Woven Co., Ltd.", UNIBON_ACT)
    assert s["same_compact"] == 1 and s["distinct_jaccard"] == 1 and s["business_jaccard"] == 1


def test_pair_6_lookalike_differs_in_the_distinctive_word():
    s = sig("Hubei Unibon Non-Woven Co., Ltd.", "Hubei Bushi Nonwovens Co., Ltd.")
    assert s["distinct_shared"] == 0 and s["first_word_equal"] == 1
    assert (
        baseline_score("Hubei Unibon Non-Woven Co., Ltd.", "Hubei Bushi Nonwovens Co., Ltd.") > 0.75
    )


def test_pair_7_related_entity_differs_in_the_business_words():
    s = sig("Hubei Unibon New Materials Co., Ltd.", UNIBON_ACT)
    assert s["distinct_jaccard"] == 1 and s["business_jaccard"] == 0


# ------------------------------------------------------------------ cut-offs and tiers


def test_cutoffs_on_a_clean_split():
    scores = np.array([0.99, 0.95, 0.9, 0.6, 0.5, 0.2, 0.1])
    labels = np.array([1, 1, 1, 0, 1, 0, 0])
    cut = choose_cutoffs(scores, labels, safe_precision=0.99, low_recall=0.75)
    assert cut.safe == 0.9  # everything at or above 0.9 is a true match
    assert cut.low == 0.9  # 3 of 4 true matches are at or above it


def test_safe_cutoff_stops_before_a_false_match():
    scores = np.array([0.99, 0.98, 0.97, 0.96])
    labels = np.array([1, 0, 1, 1])
    cut = choose_cutoffs(scores, labels, safe_precision=0.99, low_recall=1.0)
    assert cut.safe == 0.99  # one step lower lets the false match through
    assert cut.low <= cut.safe


def test_equal_scores_are_decided_together():
    scores = np.array([0.9, 0.9, 0.5])
    labels = np.array([1, 0, 1])
    cut = choose_cutoffs(scores, labels, safe_precision=0.99, low_recall=0.5)
    assert cut.safe == 1.0  # 0.9 holds a false match, so no score is safe


def test_the_four_tiers():
    cut = Cutoffs(safe=0.9, low=0.5)
    assert tier_of("Hubei Unibon Co., Ltd.", "HUBEI UNIBON CO LTD", 0.1, cut) == "identical"
    assert tier_of("A Co", "B Co", 0.95, cut) == "very_likely"
    assert tier_of("A Co", "B Co", 0.7, cut) == "uncertain"
    assert tier_of("A Co", "B Co", 0.3, cut) == "no_match"


def test_related_hint_for_pair_7():
    hint = related_hint("Hubei Unibon New Materials Co., Ltd.", [UNIBON_ACT, "Other Co Ltd"])
    assert hint == UNIBON_ACT
    assert related_hint("Ningbo Seaway Trading Co., Ltd.", [UNIBON_ACT]) is None


# ------------------------------------------------------------------ the matcher


def test_baseline_matcher_picks_the_closest_name_and_its_tier():
    m = Matcher("baseline-rapidfuzz-v1", Cutoffs(safe=0.97, low=0.75))
    acts = [UNIBON_ACT, "Hebei Saikefu Nonwovens Co., Ltd."]
    assert m.best("Hebei Saikefu Nonwoven Co Ltd", acts)[:2] == (
        "Hebei Saikefu Nonwovens Co., Ltd.",
        "very_likely",
    )
    assert m.best("Ningbo Seaway Trading Co., Ltd.", acts)[:2] == (None, "no_match")
    assert m.best("anything", [])[:2] == (None, "no_match")


def test_a_trained_matcher_saves_and_loads(tmp_path):
    X = np.array([signals("A Co", "A Co"), signals("A Co", "Zeta Ltd")] * 5)
    y = np.array([1, 0] * 5)
    m = Matcher("logistic_regression-v1", Cutoffs(0.9, 0.4), LogisticRegression().fit(X, y))
    m.save(tmp_path)
    again = Matcher.load(tmp_path)
    assert again.version == m.version and again.cutoffs == m.cutoffs
    assert again.score("Alpha Co", "Alpha Co") == pytest.approx(m.score("Alpha Co", "Alpha Co"))


# ------------------------------------------------------------------ the stream


def entity(name, schema="Company", eid=None):
    return {"id": eid or name, "schema": schema, "caption": name, "properties": {"name": [name]}}


def write_pairs(path, records):
    with gzip.open(path, "wt", encoding="utf-8") as fh:
        for r in records:
            fh.write(json.dumps(r) + "\n")


def test_stream_keeps_latin_company_pairs_and_adds_negatives(tmp_path):
    path = tmp_path / "pairs.json.gz"
    write_pairs(
        path,
        [
            {
                "judgement": "positive",
                "left": entity("Alpha Steel Co Ltd"),
                "right": entity("Alpha Steel Company Limited"),
            },
            {
                "judgement": "negative",
                "left": entity("Beta Foods Ltd"),
                "right": entity("Gamma Mining Ltd"),
            },
            {
                "judgement": "positive",
                "left": entity("John Smith", "Person"),
                "right": entity("J. Smith", "Person"),
            },
            {
                "judgement": "positive",
                "left": entity("Ромашка ООО"),
                "right": entity("Romashka LLC"),
            },
            {"judgement": "unsure", "left": entity("Delta Co Ltd"), "right": entity("Delta Corp")},
            {
                "judgement": "positive",
                "left": entity("Omega Paper Co Ltd"),
                "right": entity("Omega Paper Co., Ltd."),
            },
        ],
    )
    pairs = list(stream_pairs(path, max_pairs=10, seed=1))
    real = [p for p in pairs if p.source == "opensanctions"]
    assert [(p.a, p.label) for p in real] == [
        ("Alpha Steel Co Ltd", 1),
        ("Beta Foods Ltd", 0),
        ("Omega Paper Co Ltd", 1),
    ]
    made = [p for p in pairs if p.source != "opensanctions"]
    assert made and all(p.label == 0 for p in made)


def test_stream_stops_at_max_pairs(tmp_path):
    path = tmp_path / "pairs.json.gz"
    rec = {
        "judgement": "positive",
        "left": entity("Alpha Co Ltd"),
        "right": entity("Alpha Company"),
    }
    write_pairs(path, [rec] * 50)
    pairs = list(stream_pairs(path, max_pairs=5, seed=1))
    assert sum(p.source == "opensanctions" for p in pairs) == 5


def test_split_is_fixed_by_group():
    assert split_of("NK-abc") == split_of("NK-abc")
    shares = [split_of(f"id-{i}") for i in range(2000)]
    assert 0.15 < shares.count("validation") / len(shares) < 0.25


# ------------------------------------------------------------------ one call for the app

ACT_2393 = [UNIBON_ACT, "Hebei Saikefu Nonwovens Co., Ltd.", "Hubei Bushi Nonwovens Co., Ltd."]
BASELINE = Matcher("baseline-rapidfuzz-v1", Cutoffs(safe=0.97, low=0.75))


def test_match_supplier_accepts_a_close_spelling():
    got = match_supplier("Hebei Saikefu Nonwoven Co Ltd", ACT_2393, BASELINE)
    assert got.company == "Hebei Saikefu Nonwovens Co., Ltd."
    assert got.decision == "accepted"


def test_match_supplier_sends_a_middle_score_to_a_person_with_a_suggestion():
    m = Matcher("baseline-rapidfuzz-v1", Cutoffs(safe=0.99, low=0.5))
    got = match_supplier("Hebei Saikefu Nonwoven Co Ltd", ACT_2393, m)
    assert got.decision == "to a person"
    assert got.company == "Hebei Saikefu Nonwovens Co., Ltd."


def test_match_supplier_no_match_names_no_company_but_a_related_one():
    got = match_supplier(
        "Hubei Unibon Packaging Co Ltd", [UNIBON_ACT], Matcher("b", Cutoffs(1.0, 0.99))
    )
    assert got.company is None
    assert got.decision == "no match"
    assert got.related == UNIBON_ACT


def test_match_supplier_with_an_empty_act():
    assert match_supplier("Anything Co", [], BASELINE) == (None, "no match", 0.0, "no_match", None)
