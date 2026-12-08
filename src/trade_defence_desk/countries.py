"""
Country names as EU acts write them, and their two-letter codes (ISO 3166-1), for lane B's
Measure. Python does the mapping; the model only gives the name, with its quote.

A name that is not in the table gets no code, and the field goes to a person. Add the name
here when that happens: the table grows with the acts we read.
"""

from __future__ import annotations

import re

from trade_defence_desk.normalise import for_quote, name_key

CODES = {
    "CN": ("People's Republic of China", "China", "PRC"),
    "KR": ("Republic of Korea", "Korea", "South Korea"),
    "KP": ("Democratic People's Republic of Korea", "North Korea"),
    "IN": ("India", "Republic of India"),
    "ID": ("Indonesia", "Republic of Indonesia"),
    "MY": ("Malaysia",),
    "TH": ("Thailand", "Kingdom of Thailand"),
    "TW": ("Taiwan",),
    "VN": ("Vietnam", "Viet Nam", "Socialist Republic of Viet Nam"),
    "TR": ("Türkiye", "Turkey", "Republic of Türkiye", "Republic of Turkey"),
    "RU": ("Russian Federation", "Russia"),
    "BY": ("Belarus", "Republic of Belarus"),
    "UA": ("Ukraine",),
    "EG": ("Egypt", "Arab Republic of Egypt"),
    "BR": ("Brazil", "Federative Republic of Brazil"),
    "US": ("United States of America", "United States", "USA"),
    "JP": ("Japan",),
    "BA": ("Bosnia and Herzegovina",),
    "SA": ("Saudi Arabia", "Kingdom of Saudi Arabia"),
    "OM": ("Oman", "Sultanate of Oman"),
    "PK": ("Pakistan", "Islamic Republic of Pakistan"),
    "MX": ("Mexico", "United Mexican States"),
    "AR": ("Argentina", "Argentine Republic"),
    "KZ": ("Kazakhstan", "Republic of Kazakhstan"),
    "GE": ("Georgia",),
    "RS": ("Serbia", "Republic of Serbia"),
    "MK": ("North Macedonia", "Republic of North Macedonia"),
    "MA": ("Morocco", "Kingdom of Morocco"),
    "TN": ("Tunisia",),
    "DZ": ("Algeria",),
    "IL": ("Israel", "State of Israel"),
    "IR": ("Iran", "Islamic Republic of Iran"),
    "PH": ("Philippines", "Republic of the Philippines"),
    "LK": ("Sri Lanka",),
    "BD": ("Bangladesh",),
    "KH": ("Cambodia", "Kingdom of Cambodia"),
    "LA": ("Laos", "Lao People's Democratic Republic"),
    "MM": ("Myanmar", "Myanmar/Burma"),
    "SG": ("Singapore",),
    "HK": ("Hong Kong",),
    "MO": ("Macao", "Macau"),
    "CA": ("Canada",),
    "AU": ("Australia",),
    "NZ": ("New Zealand",),
    "ZA": ("South Africa", "Republic of South Africa"),
    "GB": ("United Kingdom",),
    "CH": ("Switzerland",),
    "NO": ("Norway",),
    "IS": ("Iceland",),
    "CL": ("Chile",),
    "PE": ("Peru",),
    "CO": ("Colombia",),
    "AE": ("United Arab Emirates",),
    "QA": ("Qatar",),
    "KW": ("Kuwait",),
    "BH": ("Bahrain",),
    "JO": ("Jordan",),
    "UZ": ("Uzbekistan",),
    "AM": ("Armenia",),
    "AZ": ("Azerbaijan",),
    "MD": ("Moldova", "Republic of Moldova"),
    "AL": ("Albania",),
    "ME": ("Montenegro",),
    "TT": ("Trinidad and Tobago",),
}

_BY_NAME = {name_key(name): code for code, names in CODES.items() for name in names}


def country_code(name: str) -> str | None:
    """
    'the People's Republic of China' gives 'CN'. None for a name not in the table.
    """
    # a backtick for the apostrophe: "People`s Republic of China" (2025/4)
    return _BY_NAME.get(name_key(name.replace("`", "'")))


def codes_in(text: str) -> set[str]:
    """
    The codes of every country a text names, like the line above a duty table. The longest
    name wins, so "Democratic People's Republic of Korea" is not also read as Korea.
    """
    low, found = for_quote(text).lower(), set()
    for name in sorted(_BY_NAME, key=len, reverse=True):
        low, hits = re.subn(rf"\b{re.escape(name)}\b", " ", low)
        if hits:
            found.add(_BY_NAME[name])
    return found
