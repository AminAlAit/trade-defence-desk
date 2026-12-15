"""
The CN code list (B-08): reading the official file, and looking codes up.

The RDF below is a tiny hand-made copy of the real file's shape (docs/13_SOURCES.md):
the collection `cn_subheadings`, its members ending in the code and then 0080.
"""

import io

import pytest

from trade_defence_desk import cn_codes

RDF = b"""<?xml version="1.0" encoding="UTF-8"?>
<rdf:RDF xmlns:rdf="http://www.w3.org/1999/02/22-rdf-syntax-ns#">
<rdf:Description rdf:about="http://data.europa.eu/xsp/cn2026/cn_headings">
  <member xmlns="http://www.w3.org/2004/02/skos/core#"
    rdf:resource="http://data.europa.eu/xsp/cn2026/560300000080"/>
</rdf:Description>
<rdf:Description rdf:about="http://data.europa.eu/xsp/cn2026/cn_subheadings">
  <member xmlns="http://www.w3.org/2004/02/skos/core#"
    rdf:resource="http://data.europa.eu/xsp/cn2026/560314800080"/>
  <member xmlns="http://www.w3.org/2004/02/skos/core#"
    rdf:resource="http://data.europa.eu/xsp/cn2026/560313900080"/>
  <member xmlns="http://www.w3.org/2004/02/skos/core#"
    rdf:resource="http://data.europa.eu/xsp/cn2026/560314800080"/>
</rdf:Description>
</rdf:RDF>
"""

CODES = frozenset({"56031390", "56031480", "48099000"})


def test_only_the_subheadings_are_read_once_each_in_order():
    assert cn_codes.parse_codes(io.BytesIO(RDF), 2026) == ["56031390", "56031480"]


def test_the_list_of_another_year_is_not_read():
    with pytest.raises(ValueError, match="no http://data.europa.eu/xsp/cn2025/cn_subheadings"):
        cn_codes.parse_codes(io.BytesIO(RDF), 2025)


def test_a_member_that_is_not_a_subheading_stops_the_read():
    odd = RDF.replace(b"560313900080", b"560313900090")
    with pytest.raises(ValueError, match="not a subheading"):
        cn_codes.parse_codes(io.BytesIO(odd), 2026)


def test_the_year_comes_from_the_celex_number():
    assert cn_codes.year_of("32026R2393") == 2026
    assert cn_codes.year_of("32021R1266R(02)") == 2021


@pytest.mark.parametrize(
    ("written", "found"),
    [
        ("5603 13 90", True),
        ("ex 5603 14 80", True),
        ("5603 14 80 70", True),  # a TARIC code: its first 8 digits
        ("5603 14", True),  # a subheading of 6 digits that some code starts with
        ("5603", True),
        ("5603 14 90", False),  # an old CN code (32026R1063: "until 31 December 2023")
        ("3906 90 99", False),
        ("5604", False),
        ("ex", False),
    ],
)
def test_a_code_is_looked_up_as_the_act_writes_it(written, found):
    assert cn_codes.known(written, CODES) is found


def test_the_written_list_is_read_back_without_its_header(tmp_path):
    path = cn_codes.list_path(2026, tmp_path)
    path.write_text("# source: test\n56031390\n56031480\n", encoding="utf-8")
    assert cn_codes.load(2026, tmp_path) == frozenset({"56031390", "56031480"})
    assert cn_codes.load(2019, tmp_path) is None
