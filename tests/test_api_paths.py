"""
C-02: every API path answers with its typed shape. No database: a fake reader is filled
from lane A's own parse of act 2026/2393, so the numbers are the real ones.
"""

from __future__ import annotations

from decimal import Decimal
from typing import Any

import pytest
from fastapi.testclient import TestClient

from trade_defence_desk.api import app, get_reader
from trade_defence_desk.normalise import load_sample, normalise
from trade_defence_desk.parse_tables import parse_duty_rows
from trade_defence_desk.store import build_act, build_measure, duty_basis, to_ledger

CELEX = "32026R2393"


class FakeReader:
    def __init__(self, hidden: bool = False, db_up: bool = True) -> None:
        raw = load_sample(CELEX)
        self._sections = normalise(raw, CELEX)
        self._act = build_act(CELEX, raw, self._sections)
        self._measure = build_measure(self._act, self._sections)
        self._rates, self._aliases = to_ledger(
            self._measure, parse_duty_rows(raw), duty_basis(self._sections)
        )
        self.hidden = hidden
        self.db_up = db_up

    def ping(self) -> bool:
        return self.db_up

    def acts(self) -> list[dict[str, Any]]:
        keys = {"celex", "title", "act_type", "date_publication", "applicable_from"}
        return [] if self.hidden else [self._act.model_dump(include=keys)]

    def act(self, celex: str) -> dict[str, Any] | None:
        if celex != CELEX or self.hidden:
            return None
        keys = {"celex", "title", "act_type", "date_publication", "applicable_from"}
        keys |= {"type_confidence", "oj_ref", "source_url"}
        return {**self._act.model_dump(include=keys), "sections": len(self._sections)}

    def measures(self, celex: str) -> list[dict[str, Any]]:
        keys = {"measure_id", "kind", "stage", "status", "origin_countries", "liability_basis"}
        keys |= {"valid_from", "valid_to", "valid_to_basis", "has_open_event", "needs_review"}
        return [self._measure.model_dump(include=keys)] if celex == CELEX else []

    def sections(self, celex: str, section: str | None) -> list[dict[str, Any]]:
        return [
            s.model_dump(exclude={"celex"})
            for s in self._sections
            if section is None or s.section_id == section
        ]

    def rates(self, celex: str) -> list[dict[str, Any]]:
        return [
            {
                **r.model_dump(
                    include={
                        "rate_id",
                        "taric_additional_code",
                        "rate_category",
                        "rate_pct",
                        "basis",
                    }
                ),
                "names": sorted(a.name for a in self._aliases if a.rate_id == r.rate_id),
            }
            for r in sorted(self._rates, key=lambda r: r.rate_id)
        ]


@pytest.fixture
def client():
    fake = FakeReader()
    app.dependency_overrides[get_reader] = lambda: fake
    yield TestClient(app)
    app.dependency_overrides.clear()


def _with(reader: FakeReader) -> TestClient:
    app.dependency_overrides[get_reader] = lambda: reader
    return TestClient(app)


def test_health(client):
    assert client.get("/health").json() == {"status": "ok", "db": "ok"}


def test_health_reports_a_down_database():
    try:
        assert _with(FakeReader(db_up=False)).get("/health").json()["db"] == "down"
    finally:
        app.dependency_overrides.clear()


def test_acts_list(client):
    body = client.get("/acts").json()
    assert [a["celex"] for a in body] == [CELEX]
    assert body[0]["act_type"] == "definitive"
    assert set(body[0]) == {"celex", "title", "act_type", "date_publication", "applicable_from"}


def test_one_act_with_its_measure(client):
    body = client.get(f"/acts/{CELEX}").json()
    assert body["sections"] > 10
    (measure,) = body["measures"]
    assert measure["stage"] == "definitive"
    assert measure["origin_countries"] == ["CN"]
    assert measure["liability_basis"] == "origin"


def test_rates_are_the_eight_rows_of_example_02(client):
    rows = client.get(f"/acts/{CELEX}/rates").json()
    assert len(rows) == 8
    by_code = {r["taric_additional_code"]: r for r in rows}
    assert Decimal(by_code["88CB"]["rate_pct"]) == Decimal("39.8")
    assert by_code["88CB"]["names"] == ["Hubei Unibon nonwovens Co Ltd"]
    assert len(by_code["88CC"]["names"]) == 2  # a grouped cell: two names, one rate
    assert Decimal(by_code["8999"]["rate_pct"]) == Decimal("48.1")


def test_rates_are_sent_as_text_not_float(client):
    row = client.get(f"/acts/{CELEX}/rates").json()[0]
    assert isinstance(row["rate_pct"], str)


def test_text_and_one_section(client):
    all_sections = client.get(f"/acts/{CELEX}/text").json()
    assert all_sections[0]["kind"] == "title"
    one = client.get(f"/acts/{CELEX}/text", params={"section": "art_1.1"}).json()
    assert [s["section_id"] for s in one] == ["art_1.1"]
    assert "non-woven" in one[0]["text"]


def test_unknown_section_is_404(client):
    assert client.get(f"/acts/{CELEX}/text", params={"section": "art_99.9"}).status_code == 404


@pytest.mark.parametrize("path", ["", "/text", "/rates"])
def test_unknown_act_is_404(client, path):
    assert client.get(f"/acts/32099R0001{path}").status_code == 404


@pytest.mark.parametrize("path", ["", "/text", "/rates"])
def test_exam_acts_are_invisible(path):
    try:
        client = _with(FakeReader(hidden=True))
        assert client.get(f"/acts/{CELEX}{path}").status_code == 404
        assert client.get("/acts").json() == []
    finally:
        app.dependency_overrides.clear()


def test_every_path_is_typed_in_the_openapi_schema(client):
    paths = client.get("/openapi.json").json()["paths"]
    for path in ["/health", "/acts", "/acts/{celex}", "/acts/{celex}/text", "/acts/{celex}/rates"]:
        schema = paths[path]["get"]["responses"]["200"]["content"]["application/json"]["schema"]
        assert schema, path
