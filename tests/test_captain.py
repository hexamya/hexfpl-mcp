from copy import deepcopy

import pytest

from hexfpl_mcp.captain import assess, validate_candidates


DATA = {
    "teams": [{"id": i, "short_name": f"T{i}"} for i in range(1, 5)],
    "element_types": [{"id": 3, "singular_name_short": "MID"}],
    "elements": [{"id": i, "web_name": f"P{i}", "team": team,
                  "element_type": 3, "now_cost": 70, "status": "a"}
                 for i, team in [(1, 1), (2, 2), (3, 3), (4, 1)]],
    "events": [{"id": 1, "finished": True}, {"id": 2, "finished": True},
               {"id": 3, "is_next": True}],
}


def fixture(i, gw, home, away, finished=True):
    return {"id": i, "event": gw, "team_h": home, "team_a": away,
            "finished": finished, "started": finished,
            "kickoff_time": f"2026-08-{gw+1:02}T15:00:00Z",
            "team_h_difficulty": 2, "team_a_difficulty": 4}


FIXTURES = [
    fixture(1, 1, 1, 2), fixture(2, 2, 2, 1),
    fixture(3, 1, 3, 4), fixture(4, 2, 3, 4),
    fixture(5, 3, 1, 2, False), fixture(6, 3, 4, 1, False),
]


def row(fid, points, minutes=90, xg="1", xa="0"):
    return {"fixture": fid, "total_points": points, "minutes": minutes,
            "expected_goals": xg, "expected_assists": xa, "was_home": True}


HISTORY = {1: [row(1, 12), row(2, 0, 0)],
           2: [row(1, 5), row(2, 5)],
           3: [row(3, 20), row(4, 20)],
           4: [row(1, 4), row(2, 8)]}


def run(data=DATA, fixtures=FIXTURES, histories=HISTORY, ids=(1, 2, 3), **kwargs):
    return assess(data, fixtures, histories, list(ids), n=2, min_minutes=90, **kwargs)


def test_rank_evidence_blank_and_double():
    result = run()
    a, b, c = result["candidates"]
    assert result["gameweek"] == 3
    assert [r["player"]["id"] for r in (a,b,c)] == [1,2,3]
    assert a["rank"] == 1 and b["rank"] == 2 and c["rank"] is None
    assert a["observed"]["points_per_fixture"] == 6
    assert a["observed"]["points_stddev"] == 6
    assert a["observed"]["haul_rate_pct"] == 50
    assert a["observed"]["low_return_rate_pct"] == 50
    assert a["fixture_count"] == 2 and b["fixture_count"] == 1
    assert c["exclusions"] == ["no_assigned_fixture"]
    assert result["method"] == "descriptive_historical_ranking"


def test_equal_rank_and_explicit_metric():
    a, b = run(ids=(1,4))["candidates"]
    assert a["rank"] == b["rank"] == 1
    r = run(ids=(1,2), rank_by="xgi_per_90")
    assert r["candidates"][0]["observed"]["xgi_per_90"] == 2


def test_missing_and_unavailable_are_not_ranked():
    data = deepcopy(DATA)
    data["elements"][0]["status"] = "i"
    histories = deepcopy(HISTORY)
    histories[2][0]["total_points"] = None
    r = run(data, histories=histories, ids=(1,2))
    assert all(x["rank"] is None for x in r["candidates"])
    assert "not_marked_available" in r["candidates"][0]["exclusions"]
    assert r["candidates"][1]["observed"]["points_per_fixture"] is None


def test_missing_history_rows_and_no_future_leakage():
    histories = deepcopy(HISTORY)
    histories[1] = [row(1, 12), row(5, 100)]
    r = run(histories=histories, ids=(1,2))
    a = next(x for x in r["candidates"] if x["player"]["id"] == 1)
    assert a["rank"] is None
    assert "incomplete_current_club_history" in a["exclusions"]
    assert a["observed"]["points_per_fixture"] == 12


def test_negative_scores_sort_correctly():
    histories = deepcopy(HISTORY)
    histories[1] = [row(1, -3), row(2, -1)]
    histories[2] = [row(1, 0), row(2, 0)]
    assert run(histories=histories, ids=(1,2))["candidates"][0]["player"]["id"] == 2


@pytest.mark.parametrize("ids,n,minutes,metric", [
    ([1],5,270,"points_per_fixture"), ([1,1],5,270,"points_per_fixture"),
    ([1,2],11,270,"points_per_fixture"), ([1,2],5,-1,"points_per_fixture"),
    ([1,2],5,270,"expected_points"), ([True,2],5,270,"points_per_fixture"),
])
def test_invalid_args(ids,n,minutes,metric):
    with pytest.raises(ValueError):
        validate_candidates(ids,n,minutes,metric)


def test_no_next_event():
    with pytest.raises(ValueError, match="upcoming"):
        run({**DATA, "events": []})
