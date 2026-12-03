"""
Country names as the acts write them, and their codes.
"""

import pytest

from trade_defence_desk.countries import CODES, country_code
from trade_defence_desk.normalise import name_key


@pytest.mark.parametrize(
    "name, code",
    [
        ("People’s Republic of China", "CN"),
        ("the People's Republic of China..", "CN"),
        ("the Republic of Korea", "KR"),
        ("Republic of Türkiye", "TR"),
        ("Viet Nam", "VN"),
        ("Bosnia and Herzegovina", "BA"),
    ],
)
def test_names_as_written(name, code):
    assert country_code(name) == code


def test_an_unknown_name_has_no_code():
    assert country_code("Atlantis") is None


def test_every_name_has_one_code():
    names = [name_key(name) for names in CODES.values() for name in names]
    assert len(names) == len(set(names))
    assert all(len(code) == 2 and code.isupper() for code in CODES)
