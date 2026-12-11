"""Regression tests for faithful current-season, multilingual identity lookup."""
import pytest

from hexfpl_mcp.analytics import search
from hexfpl_mcp.entities import normalized
from hexfpl_mcp.fixtures import fixture_list


DATA = {
    "teams": [
        {"id": 101, "name": "Arsenal", "short_name": "ARS"},
        {"id": 202, "name": "Aston Villa", "short_name": "AVL"},
        {"id": 303, "name": "Hull City", "short_name": "HUL"},
        {"id": 404, "name": "Man City", "short_name": "MCI"},
        {"id": 505, "name": "Spurs", "short_name": "TOT"},
        {"id": 606, "name": "Chelsea", "short_name": "CHE"},
    ],
    "element_types": [{"id": 2, "singular_name_short": "DEF"}],
    "elements": [
        {"id": 31, "web_name": "Konsa", "first_name": "Ezri", "second_name": "Konsa Ngoyo",
         "team": 101, "element_type": 2, "now_cost": 48},
        {"id": 10, "web_name": "White", "first_name": "Benjamin", "second_name": "White",
         "team": 101, "element_type": 2, "now_cost": 52},
    ],
}
FIXTURES = [
    {"id": 146, "event": 15, "team_h": 303, "team_a": 505},
    {"id": 149, "event": 15, "team_h": 404, "team_a": 606},
]


@pytest.mark.parametrize("query", ["Hull City", "HUL", "303", "هال سیتی", "هال‌سیتی", "هال سيتي", "Hull"])
def test_hull_never_resolves_to_manchester(query):
    assert [r["id"] for r in fixture_list(DATA, FIXTURES, 15, clubs=[query])] == [146]


@pytest.mark.parametrize("query", ["منچستر سیتی", "منچسترسیتی", "Manchester City", "MCI"])
def test_manchester_city_alias(query):
    assert [r["id"] for r in fixture_list(DATA, FIXTURES, 15, clubs=[query])] == [149]


@pytest.mark.parametrize("query", ["سیتی", "City", "Unlisted FC", "هال ستی"])
def test_unknown_club_fails_closed(query):
    with pytest.raises(ValueError, match="Unknown or ambiguous club"):
        fixture_list(DATA, FIXTURES, 15, clubs=[query])


def test_absent_alias_target_is_not_substituted():
    data = {**DATA, "teams": [t for t in DATA["teams"] if t["id"] != 303]}
    with pytest.raises(ValueError, match="Unknown or ambiguous club"):
        fixture_list(data, FIXTURES, 15, clubs=["هال سیتی"])


@pytest.mark.parametrize("query", ["Konsa", "کونسا", "كونسا", "ازری کونسا"])
def test_konsa_current_club_not_historical_memory(query):
    rows = search(DATA, query)
    assert [(r["id"], r["team_id"], r["team"]) for r in rows] == [(31, 101, "ARS")]
    assert search(DATA, query, clubs=["استون ویلا"]) == []


def test_alias_tracks_catalog_transfer():
    data = {**DATA, "elements": [{**DATA["elements"][0], "team": 202}, DATA["elements"][1]]}
    assert search(data, "کونسا")[0]["team"] == "AVL"


def test_white_and_unknown_query():
    assert [r["id"] for r in search(DATA, "بن وایت")] == [10]
    assert search(DATA, "بازیکن ناشناس") == []


def test_normalization():
    assert normalized("هال‌سيتي") == normalized("هال سیتی")
    assert normalized("García") == "garcia"
