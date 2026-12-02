"""
C-02 against a real Postgres: the SQL in PostgresReader gives the same shapes the fake
gives. Runs only where DATABASE_URL points at a database (docker compose up postgres).
"""

import os

import psycopg
import pytest
from fastapi.testclient import TestClient

from trade_defence_desk.api import PostgresReader, app, get_reader
from trade_defence_desk.db import database_url
from trade_defence_desk.store import save

pytestmark = pytest.mark.skipif("DATABASE_URL" not in os.environ, reason="needs Postgres")

CELEX = "32026R2393"


@pytest.fixture(scope="module")
def client():
    with psycopg.connect(database_url()) as conn:
        save(conn, CELEX)
    app.dependency_overrides[get_reader] = PostgresReader
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_real_rates(client):
    rows = client.get(f"/acts/{CELEX}/rates").json()
    assert len(rows) == 8
    assert {r["taric_additional_code"] for r in rows} >= {"88CB", "88CC", "8999"}


def test_real_act_and_measure(client):
    body = client.get(f"/acts/{CELEX}").json()
    assert body["measures"][0]["origin_countries"] == ["CN"]
    assert body["sections"] > 100


def test_real_section(client):
    (section,) = client.get(f"/acts/{CELEX}/text", params={"section": "art_1.1"}).json()
    assert section["kind"] == "article"
