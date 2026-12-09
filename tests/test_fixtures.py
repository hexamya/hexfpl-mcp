import pytest

from hexfpl_mcp.fixtures import analyze_fixtures, fixture_list


DATA = {"teams": [{"id": 1, "short_name": "ARS", "name": "Arsenal"},
                  {"id": 2, "short_name": "LIV", "name": "Liverpool"},
                  {"id": 3, "short_name": "TOT", "name": "Spurs"},
                  {"id": 4, "short_name": "CHE", "name": "Chelsea"}],
        "events": [{"id": 10, "is_next": True}]}


def fixture(i, gw, home, away, h=2, a=4, kickoff="2026-12-12T15:00:00Z", **extra):
    return {"id": i, "event": gw, "team_h": home, "team_a": away,
            "team_h_difficulty": h, "team_a_difficulty": a,
            "kickoff_time": kickoff, "finished": False, "started": False, **extra}


FIXTURES = [fixture(1, 10, 1, 2), fixture(2, 10, 3, 1, 3, 5),
            fixture(3, 12, 2, 1, 4, 1), fixture(4, None, 1, 4, kickoff=None),
            fixture(5, 11, 2, 3, 3, None, kickoff=None)]


def by_id(result, club_id):
    return next(r for r in result["clubs"] if r["club_id"] == club_id)


def test_double_blank_and_venue_specific_fdr():
    r = analyze_fixtures(DATA, FIXTURES, n=3)
    ars = by_id(r, 1)
    assert r["gameweeks"] == [10, 11, 12]
    assert ars["double_gameweeks"] == [10]
    assert ars["blank_gameweeks"] == [11]
    assert ars["fixture_count"] == 3
    assert ars["home_count"] == 1 and ars["away_count"] == 2
    assert ars["average_fdr"] == pytest.approx(2.667)
    assert ars["easy_fixtures"] == 2 and ars["hard_fixtures"] == 1
    assert ars["schedule"][0]["fixtures"][1]["fdr"] == 5
    assert ars["unassigned_fixtures"][0]["fixture_id"] == 4


def test_missing_rating_and_no_matches_not_ranked_as_easy():
    r = analyze_fixtures(DATA, FIXTURES, n=3)
    tot, che = by_id(r, 3), by_id(r, 4)
    assert tot["rated_fixture_count"] == 1 and tot["fixture_count"] == 2
    assert tot["average_fdr"] is None and tot["easy_fixtures"] is None
    assert che["average_fdr"] is None and che["fixture_count"] == 0
    assert [x["club_id"] for x in r["clubs"][:2]] == [1, 2]


def test_filter_sort_and_legacy_list():
    one = fixture_list(DATA, FIXTURES, 10)
    assert len(one) == 2 and one[0]["home"] == "ARS"
    assert [x["id"] for x in fixture_list(DATA, FIXTURES, 10, 3, ["LIV"])] == [1, 5, 3]
    r = analyze_fixtures(DATA, FIXTURES, 10, 3, ["Chelsea", "ARS"], "fixture_count")
    assert [x["club_id"] for x in r["clubs"]] == [1, 4]
    assert analyze_fixtures(DATA, FIXTURES, 10, 3, ["ARS"])["clubs"][0]["unassigned_fixtures"][0]["status"] == "unassigned_gameweek"


def test_tbc_and_invalid_difficulty():
    f = fixture(7, 10, 1, 2, h=9, a="2", kickoff=None)
    rows = fixture_list(DATA, [f], 10)
    assert rows[0]["status"] == "kickoff_tbc"
    assert rows[0]["home_fdr"] is None and rows[0]["away_fdr"] == 2


def test_default_end_of_season_truncation_and_explicit_bounds():
    data = {**DATA, "events": [{"id": 37, "is_next": True}]}
    r = analyze_fixtures(data, [], n=5)
    assert r["gameweeks"] == [37, 38] and r["requested_n"] == 5
    assert any("shortened" in x for x in r["warnings"])
    with pytest.raises(ValueError):
        analyze_fixtures(data, [], 37, 5)
    with pytest.raises(ValueError):
        analyze_fixtures({**DATA, "events": []}, [])


def test_duplicates():
    f = FIXTURES[0]
    assert len(fixture_list(DATA, [f, f.copy()], 10)) == 1
    with pytest.raises(ValueError):
        fixture_list(DATA, [f, {**f, "team_h_difficulty": 5}], 10)


def test_triple_is_not_double():
    f = fixture(9, 10, 1, 4)
    ars = by_id(analyze_fixtures(DATA, FIXTURES + [f], 10, 1), 1)
    assert ars["schedule"][0]["type"] == "multiple"
    assert ars["double_gameweeks"] == []
    assert ars["multiple_fixture_gameweeks"] == [10]


@pytest.mark.parametrize("start,n", [(0, 1), (39, 1), (1, 0), (1, 11), (38, 2)])
def test_invalid_ranges(start, n):
    with pytest.raises(ValueError):
        fixture_list(DATA, FIXTURES, start, n)
