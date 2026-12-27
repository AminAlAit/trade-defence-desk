"""
The catalogue and download calls against a fake server: what is sent, and what comes back.
"""

from __future__ import annotations

import json
from datetime import date
from urllib.parse import parse_qs

import httpx
import pytest

from trade_defence_desk import ingest

START, END = date(2026, 3, 2), date(2026, 3, 9)
ROWS = {
    "results": {
        "bindings": [
            {
                "celex": {"value": "32026R0002"},
                "date": {"value": "2026-03-04"},
                "title": {"value": "Imposing a definitive anti-dumping duty"},
            }
        ]
    }
}


def recorder(answer):
    """A fake server that keeps every request and answers with answer(request)."""
    seen: list[httpx.Request] = []

    def handle(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return answer(request)

    return httpx.Client(transport=httpx.MockTransport(handle)), seen


def test_find_documents_sends_one_post_with_both_dates():
    client, seen = recorder(lambda _r: httpx.Response(200, json=ROWS))
    found = ingest.find_documents(client, START, END)

    assert len(seen) == 1
    request = seen[0]
    assert request.method == "POST"
    assert str(request.url) == ingest.SPARQL_URL
    assert request.headers["accept"] == "application/sparql-results+json"
    form = parse_qs(request.content.decode())
    assert list(form) == ["query"]
    query = form["query"][0]
    assert '"2026-03-02"^^xsd:date' in query
    assert '"2026-03-09"^^xsd:date' in query
    assert "$start" not in query
    assert "$end" not in query
    assert [d.celex for d in found] == ["32026R0002"]


@pytest.mark.parametrize("status", [500, 502, 503])
def test_find_documents_raises_on_a_server_error_without_retrying(status):
    client, seen = recorder(lambda _r: httpx.Response(status, text="busy"))
    with pytest.raises(httpx.HTTPStatusError):
        ingest.find_documents(client, START, END)
    assert len(seen) == 1


def test_find_documents_raises_on_a_body_that_is_not_json():
    client, seen = recorder(lambda _r: httpx.Response(200, text="<html>maintenance</html>"))
    with pytest.raises(json.JSONDecodeError):
        ingest.find_documents(client, START, END)
    assert len(seen) == 1


def test_download_sends_one_get_with_the_right_headers():
    client, seen = recorder(lambda _r: httpx.Response(200, content=b"<html/>"))
    ingest.download_text(client, "32026R0002")

    assert len(seen) == 1
    request = seen[0]
    assert request.method == "GET"
    assert str(request.url) == "http://publications.europa.eu/resource/celex/32026R0002"
    assert request.headers["accept"] == "application/xhtml+xml"
    assert request.headers["accept-language"] == "eng"


def test_a_correction_is_asked_for_with_encoded_brackets():
    client, seen = recorder(lambda _r: httpx.Response(200, content=b"x"))
    ingest.download_text(client, "32025R0591R(01)")

    raw = seen[0].url.raw_path.decode()
    assert raw.endswith("/32025R0591R%2801%29")
    assert "(" not in raw
    assert ")" not in raw


def test_download_gives_the_bytes_back_unchanged():
    body = bytes(range(256)) + b"\xef\xbb\xbf<p>39,8 %</p>\r\n\x00"
    client, _ = recorder(lambda _r: httpx.Response(200, content=body))
    assert ingest.download_text(client, "32026R0002") == body


def test_download_follows_a_redirect():
    def answer(request: httpx.Request) -> httpx.Response:
        if request.url.host == "publications.europa.eu":
            return httpx.Response(303, headers={"Location": "https://eur-lex.test/act.xhtml"})
        return httpx.Response(200, content=b"the act")

    client, seen = recorder(answer)
    assert ingest.download_text(client, "32026R0002") == b"the act"
    assert [r.url.host for r in seen] == ["publications.europa.eu", "eur-lex.test"]


@pytest.mark.parametrize("status", [404, 500])
def test_download_raises_on_an_error_without_retrying(status):
    client, seen = recorder(lambda _r: httpx.Response(status))
    with pytest.raises(httpx.HTTPStatusError):
        ingest.download_text(client, "32026R0002")
    assert len(seen) == 1
