"""
The official list of 8-digit CN product codes, one list per year (B-08).

Where it comes from: docs/13_SOURCES.md, "The list of product codes (B-08)".

1. The dataset description names the current version and its cellar id.
2. The Publications Office's SPARQL endpoint names the files of that version.
3. The SKOS_CORE file (about 179 MB of RDF/XML) holds the collection `cn_subheadings`:
   every 8-digit code, written as a URI ending in the code and then `0080`.

We read the big file as a stream and keep only the codes, in `data/cn_codes/cn{year}.txt`:
a few header lines starting with "#", then one code per line. The big file is never
committed.

An act is checked against the list of its own year, read from its CELEX number, and of
the year before: an act written early in a year can still use the old codes (2026/99 of
15 January 2026 names "ex 2842 90 80", which CN 2026 split in two). A code written
elsewhere in an act can be foreign or out of date, so only Article 1 codes are checked
(the verifier's `cn_codes`).
"""

from __future__ import annotations

import re
import sys
from datetime import UTC, datetime
from functools import cache
from pathlib import Path
from typing import Protocol

import httpx
from lxml import etree  # ty: ignore[missing-module-member]

LIST_DIR = Path("data/cn_codes")
DATASET = "http://publications.europa.eu/resource/dataset/combined-nomenclature-{year}"
SPARQL = "https://publications.europa.eu/webapi/rdf/sparql"
CELLAR = "http://publications.europa.eu/resource/cellar/"
SUBHEADING_SUFFIX = "0080"

RDF = "{http://www.w3.org/1999/02/22-rdf-syntax-ns#}"
SKOS = "{http://www.w3.org/2004/02/skos/core#}"

MANIFESTATIONS = """
PREFIX cdm: <http://publications.europa.eu/ontology/cdm#>
SELECT ?type ?item WHERE {{
  ?expr cdm:expression_belongs_to_work <{work}> .
  ?man cdm:manifestation_manifests_expression ?expr .
  ?man cdm:manifestation_type ?type .
  ?item cdm:item_belongs_to_manifestation ?man .
}}
"""


class Readable(Protocol):
    """
    Anything lxml can read from: an open file, or the download as it arrives.
    """

    def read(self, size: int = -1) -> bytes: ...


def year_of(celex: str) -> int:
    """
    The year in a CELEX number: "32026R2393" is 2026.
    """
    return int(celex[1:5])


def digits(code: str) -> str:
    """
    The digits of a code as an act writes it: "ex 5603 13 90" is "56031390".
    """
    return re.sub(r"\D", "", code)


def known(code: str, codes: frozenset[str]) -> bool:
    """
    Is the code in the list? 8 digits: in it. Fewer (a heading, like "5603 13"): some code
    starts with it. More (a TARIC code): its first 8 digits are in it.
    """
    found = digits(code)
    if len(found) >= 8:
        return found[:8] in codes
    return bool(found) and any(c.startswith(found) for c in codes)


def in_use(code: str, year: int) -> bool | None:
    """
    Is the code in the list of this year, or of the year before? For an act, the year is
    the act's; for a purchase line, the year the desk runs (its values are last year's).
    None when we have no list for the year: then nothing can be said.
    """
    this_year = load(year)
    if this_year is None:
        return None
    if known(code, this_year):
        return True
    year_before = load(year - 1)
    return year_before is not None and known(code, year_before)


def list_path(year: int, folder: Path = LIST_DIR) -> Path:
    return folder / f"cn{year}.txt"


@cache
def load(year: int, folder: Path = LIST_DIR) -> frozenset[str] | None:
    """
    The codes of one year, or None when we have no list for that year.
    """
    path = list_path(year, folder)
    if not path.exists():
        return None
    lines = path.read_text(encoding="utf-8").splitlines()
    return frozenset(line for line in lines if line and not line.startswith("#"))


def parse_codes(stream: Readable, year: int) -> list[str]:
    """
    The 8-digit codes of the `cn_subheadings` collection, read as a stream.
    """
    collection = f"http://data.europa.eu/xsp/cn{year}/cn_subheadings"
    member = re.compile(rf"/cn{year}/(\d{{8}}){SUBHEADING_SUFFIX}$")
    codes: set[str] = set()
    for _, element in etree.iterparse(stream, events=("end",), tag=f"{RDF}Description"):
        if element.get(f"{RDF}about") == collection:
            for item in element.iter(f"{SKOS}member"):
                uri = item.get(f"{RDF}resource", "")
                match = member.search(uri)
                if not match:
                    raise ValueError(f"a member of {collection} that is not a subheading: {uri}")
                codes.add(match.group(1))
        element.clear()
    if not codes:
        raise ValueError(f"no {collection} in the file")
    return sorted(codes)


def current_work(http: httpx.Client, year: int) -> tuple[str, str]:
    """
    The current version of the year's dataset, and its cellar id, from its description.
    """
    url = DATASET.format(year=year)
    response = http.get(url, headers={"Accept": "application/rdf+xml"})
    response.raise_for_status()
    root = etree.fromstring(response.content)
    version_uri = re.compile(re.escape(url) + r"/(\d{8}-\d+)$")
    version = cellar = None
    for description in root.iter(f"{RDF}Description"):
        about = description.get(f"{RDF}about", "")
        if about.startswith(CELLAR):
            for same in description.iter("{http://www.w3.org/2002/07/owl#}sameAs"):
                match = version_uri.match(same.get(f"{RDF}resource", ""))
                if match:
                    version, cellar = match.group(1), about
    if not (version and cellar):
        raise ValueError(f"no current version in {url}")
    return version, cellar


def skos_core_file(http: httpx.Client, cellar: str) -> str:
    """
    The URL of the SKOS_CORE file of one version, from the SPARQL endpoint.
    """
    query = MANIFESTATIONS.format(work=cellar)
    response = http.get(
        SPARQL, params={"query": query, "format": "application/sparql-results+json"}
    )
    response.raise_for_status()
    for row in response.json()["results"]["bindings"]:
        if row["type"]["value"] == "SKOS_CORE":
            return row["item"]["value"]
    raise ValueError(f"no SKOS_CORE file for {cellar}")


def fetch(year: int, folder: Path = LIST_DIR) -> Path:
    """
    Download the year's list and write only its codes, with where they came from.
    """
    with httpx.Client(follow_redirects=True, timeout=600) as http:
        version, cellar = current_work(http, year)
        url = skos_core_file(http, cellar)
        with http.stream("GET", url) as response:
            response.raise_for_status()
            codes = parse_codes(_Stream(response.iter_bytes()), year)
    path = list_path(year, folder)
    path.parent.mkdir(parents=True, exist_ok=True)
    header = [
        f"# Combined Nomenclature {year} (CN {year}): the 8-digit codes of cn_subheadings",
        f"# source: {DATASET.format(year=year)}, version {version}",
        f"# file: {url}",
        f"# fetched: {datetime.now(UTC).date().isoformat()}, codes: {len(codes)}",
        "# licence: reuse allowed, Commission Decision 2011/833/EU; source: European Commission",
    ]
    path.write_text("\n".join(header + codes) + "\n", encoding="utf-8")
    load.cache_clear()
    return path


class _Stream:
    """
    The response's chunks as a file, so lxml reads them as they arrive.
    """

    def __init__(self, chunks) -> None:
        self._chunks = iter(chunks)
        self._rest = b""

    def read(self, size: int = -1) -> bytes:
        while size < 0 or len(self._rest) < size:
            chunk = next(self._chunks, None)
            if chunk is None:
                break
            self._rest += chunk
        if size < 0:
            size = len(self._rest)
        out, self._rest = self._rest[:size], self._rest[size:]
        return out


def run(years: list[int]) -> int:
    for year in years:
        path = fetch(year)
        print(f"CN {year}: {len(load(year) or ())} codes in {path}", file=sys.stderr)
    return 0
