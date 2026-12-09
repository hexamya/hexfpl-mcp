import pytest
from hexfpl_mcp.analytics import search, differentials


def player(i, name, *, team=1, position=3, cost=65, minutes=450, points=20,
           ownership="4.0", xg="2.0", xa="1.0", status="a", **extra):
    return {"id": i, "web_name": name, "first_name": "Test", "second_name": name,
            "team": team, "element_type": position, "now_cost": cost,
            "total_points": points, "minutes": minutes, "selected_by_percent": ownership,
            "expected_goals": xg, "expected_assists": xa, "form": "5.0",
            "status": status, **extra}


DATA = {
    "teams": [{"id": 1, "short_name": "ARS", "name": "Arsenal"},
              {"id": 2, "short_name": "LIV", "name": "Liverpool"}],
    "element_types": [{"id": 3, "singular_name_short": "MID"},
                      {"id": 4, "singular_name_short": "FWD"}],
    "elements": [
        player(1, "García", points=40, transfers_in_event=100, transfers_out_event=40),
        player(2, "Smith", team=2, cost=70, ownership="5.0", minutes=900, xg="3", xa="2", points=30,
               transfers_in_event=10, transfers_out_event=50),
        player(3, "Unknown", minutes=0, xg=None, xa=None, ownership=None, points=0),
        player(4, "Injured", status="i", cost=60, points=50),
        player(5, "Forward", position=4, cost=65, points=40),
        player(6, "Zero", xg="0", xa="0", ownership="0", points=0),
    ],
}


def ids(rows):
    return [p["id"] for p in rows]


def test_accent_and_token_search():
    assert ids(search(DATA, "garcia test")) == [1]
    assert ids(search(DATA, "GARCÍA")) == [1]
    assert search(DATA, "missing") == []


def test_combined_filters_and_inclusive_bounds():
    result = search(DATA, position="MID", clubs=["Liverpool"], min_price=7, max_price=7,
                    min_ownership=5, max_ownership=5, min_minutes=900, available_only=True)
    assert ids(result) == [2]
    assert ids(search(DATA, clubs=["2"])) == [2]
    assert ids(search(DATA, clubs=["LIV"])) == [2]


def test_season_ranking_and_ties():
    assert ids(search(DATA, limit=3)) == [4, 1, 5]
    assert ids(search(DATA, sort_by="points", order="asc", limit=2)) == [3, 6]
    assert ids(search(DATA, sort_by="points", order="desc", limit=3)) == [4, 1, 5]


def test_per90_ranking_with_missing_and_zero():
    r = search(DATA, position="MID", available_only=True, sort_by="xgi_per_90", min_minutes=450)
    assert ids(r) == [1, 2, 6]
    assert r[0]["xgi_per_90"] == pytest.approx(0.6)
    assert r[2]["xgi_per_90"] == 0
    unknown = search(DATA, "unknown")[0]
    assert unknown["xgi"] is None and unknown["xgi_per_90"] is None
    assert 3 not in ids(search(DATA, sort_by="ownership_pct"))


def test_transfer_net_and_value():
    result = search(DATA, sort_by="net_transfers_event")
    assert ids(result) == [1, 2]
    assert result[0]["net_transfers_event"] == 60
    assert result[1]["net_transfers_event"] == -40
    assert search(DATA, "garcia")[0]["points_per_million"] == pytest.approx(40/6.5, abs=1e-6)


def test_differentials_shared_engine():
    result = differentials(DATA, max_ownership=5, position="MID", sort_by="xgi_per_90")
    assert ids(result) == [1, 2, 6]
    assert 4 not in ids(result)


@pytest.mark.parametrize("filters", [
    {"min_price": 8, "max_price": 7}, {"max_ownership": 101},
    {"min_minutes": -1}, {"max_price": float("nan")},
    {"position": "X"}, {"clubs": ["unknown"]}, {"clubs": []},
    {"sort_by": "forecast"}, {"order": "random"}, {"limit": 51},
])
def test_bad_filters(filters):
    with pytest.raises(ValueError):
        search(DATA, **filters)
