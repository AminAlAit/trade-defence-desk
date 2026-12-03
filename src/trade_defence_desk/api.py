"""
The API behind the screens (C-02). Every path has a typed response (api_models.py).

Reads go through `Reader`, so tests swap Postgres for a small fake and run anywhere,
CI included. Acts hidden for the sealed exam are invisible on every path.
Paths for later features (cases, decisions, audit, runs) arrive with those features.
"""

from __future__ import annotations

from typing import Annotated, Any, LiteralString, Protocol

import psycopg
from fastapi import Depends, FastAPI, HTTPException
from psycopg.rows import dict_row

from trade_defence_desk.api_models import (
    ActDetail,
    ActSummary,
    Health,
    MeasureSummary,
    RateRow,
    Section,
)
from trade_defence_desk.db import database_url

app = FastAPI(title="Trade Defence Desk")


class Reader(Protocol):
    """Everything the API reads. Postgres in the app, a fake in the tests."""

    def ping(self) -> bool: ...
    def acts(self) -> list[dict[str, Any]]: ...
    def act(self, celex: str) -> dict[str, Any] | None: ...
    def measures(self, celex: str) -> list[dict[str, Any]]: ...
    def sections(self, celex: str, section: str | None) -> list[dict[str, Any]]: ...
    def rates(self, celex: str) -> list[dict[str, Any]]: ...


class PostgresReader:
    """The SQL lives here, nowhere else in the API."""

    def _rows(self, sql: LiteralString, params: list | None = None) -> list[dict[str, Any]]:
        with psycopg.connect(database_url(), connect_timeout=3) as conn:
            with conn.cursor(row_factory=dict_row) as cur:
                return cur.execute(sql, params or []).fetchall()

    def ping(self) -> bool:
        try:
            self._rows("SELECT 1")
            return True
        except psycopg.Error:
            return False

    def acts(self) -> list[dict[str, Any]]:
        return self._rows(
            "SELECT celex, title, act_type, date_publication, applicable_from FROM act "
            "WHERE NOT is_holdout_hidden ORDER BY date_publication DESC NULLS LAST, celex"
        )

    def act(self, celex: str) -> dict[str, Any] | None:
        rows = self._rows(
            "SELECT a.celex, a.title, a.act_type, a.date_publication, a.applicable_from, "
            "a.type_confidence, a.oj_ref, a.source_url, "
            "(SELECT count(*) FROM act_section s WHERE s.celex = a.celex)::int AS sections "
            "FROM act a WHERE a.celex = %s AND NOT a.is_holdout_hidden",
            [celex],
        )
        return rows[0] if rows else None

    def measures(self, celex: str) -> list[dict[str, Any]]:
        return self._rows(
            "SELECT measure_id, kind, stage, status, origin_countries, liability_basis, "
            "valid_from, valid_to, valid_to_basis, has_open_event, needs_review "
            "FROM measure WHERE legal_act_celex = %s ORDER BY measure_id",
            [celex],
        )

    def sections(self, celex: str, section: str | None) -> list[dict[str, Any]]:
        if section:
            return self._rows(
                'SELECT section_id, kind, "order", text FROM act_section '
                'WHERE celex = %s AND section_id = %s ORDER BY "order"',
                [celex, section],
            )
        return self._rows(
            'SELECT section_id, kind, "order", text FROM act_section '
            'WHERE celex = %s ORDER BY "order"',
            [celex],
        )

    def rates(self, celex: str) -> list[dict[str, Any]]:
        return self._rows(
            "SELECT r.rate_id, r.taric_additional_code, r.rate_category, r.rate_pct, r.basis, "
            "COALESCE(array_agg(a.name ORDER BY a.name) FILTER (WHERE a.name IS NOT NULL), "
            "'{}') AS names "
            "FROM measure m JOIN measure_rate r USING (measure_id) "
            "LEFT JOIN company_alias a USING (rate_id) "
            "WHERE m.legal_act_celex = %s GROUP BY r.rate_id ORDER BY r.rate_id",
            [celex],
        )


def get_reader() -> Reader:
    return PostgresReader()


Db = Annotated[Reader, Depends(get_reader)]


def _visible_act(db: Reader, celex: str) -> dict[str, Any]:
    act = db.act(celex)
    if act is None:
        raise HTTPException(404, f"no act {celex}")
    return act


@app.get("/health")
def health(db: Db) -> Health:
    return Health(status="ok", db="ok" if db.ping() else "down")


@app.get("/acts")
def acts(db: Db) -> list[ActSummary]:
    return [ActSummary.model_validate(row) for row in db.acts()]


@app.get("/acts/{celex}")
def act_detail(celex: str, db: Db) -> ActDetail:
    act = _visible_act(db, celex)
    measures = [MeasureSummary.model_validate(m) for m in db.measures(celex)]
    return ActDetail.model_validate({**act, "measures": measures})


@app.get("/acts/{celex}/text")
def act_text(celex: str, db: Db, section: str | None = None) -> list[Section]:
    _visible_act(db, celex)
    rows = db.sections(celex, section)
    if section and not rows:
        raise HTTPException(404, f"no section {section} in {celex}")
    return [Section.model_validate(row) for row in rows]


@app.get("/acts/{celex}/rates")
def act_rates(celex: str, db: Db) -> list[RateRow]:
    _visible_act(db, celex)
    return [RateRow.model_validate(row) for row in db.rates(celex)]
