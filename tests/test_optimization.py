from copy import deepcopy

import pytest

from hexfpl_mcp.optimization import optimize, score_units, validate_inputs
from hexfpl_mcp.squad import preview

POSITIONS = ["GKP"] * 2 + ["DEF"] * 5 + ["MID"] * 5 + ["FWD"] * 3
DATA = {
    "teams": [{"id": i, "short_name": f"T{i}"} for i in range(1, 6)],
    "element_types": [{"id": i, "singular_name_short": p} for i, p in enumerate(("GKP","DEF","MID","FWD"), 1)],
    "elements": [{"id": i, "web_name": f"P{i}", "team": (i-1)%5+1,
                  "element_type": ("GKP","DEF","MID","FWD").index(p)+1,
                  "now_cost": 60, "status": "a"} for i,p in enumerate(POSITIONS,1)],
}
PLAYERS = [{"player_id": i, "score": i} for i in range(1,16)]


def test_exact_optimum_and_legal_preview():
    result = optimize(DATA, PLAYERS)
    assert result["status"] == "optimal"
    assert result["combinations_checked"] == 1365
    assert len(result["formation_alternatives"]) == 8
    best = result["best"]
    assert best["formation"] == "3-4-3"
    assert best["captain_id"] == 15 and best["vice_captain_id"] == 14
    assert best["objective_value"] == 119
    assert best["base_score"] == 104
    xi = [p["player_id"] for p in best["starting_xi"]]
    bench = [p["player_id"] for p in best["bench"]]
    assert bench == [1,8,4,3]
    assert preview(DATA, list(range(1,16)), xi, 15, 14, bench)["valid"]
    assert result["submitted"] is False


def test_forced_constraints_and_infeasible():
    r = optimize(DATA, PLAYERS, must_start=[1], must_bench=[15])
    assert r["status"] == "optimal"
    assert 1 in [p["player_id"] for p in r["best"]["starting_xi"]]
    assert r["best"]["captain_id"] == 14
    assert optimize(DATA, PLAYERS, must_start=[1,2])["status"] == "infeasible"
    assert optimize(DATA, PLAYERS, must_bench=[1,2])["best"] is None


def test_exact_ties_and_negative_objectives():
    tied = [{"player_id": i, "score": -0.125} for i in range(1,16)]
    a = optimize(DATA, tied)
    b = optimize(DATA, list(reversed(tied)))
    assert a == b
    assert a["best"]["objective_value"] == -1.5
    assert a["best"]["captain_id"] == 1
    assert a["best"]["vice_captain_id"] == 3
    assert a["formation_alternatives"][0]["starting_ids"] == [1,3,4,5,6,7,8,9,10,11,13]


@pytest.mark.parametrize("value", [True, float("nan"), float("inf"), 0.00001, 1001])
def test_invalid_scores(value):
    with pytest.raises(ValueError):
        score_units(value)


def test_inputs_and_catalog():
    with pytest.raises(ValueError):
        validate_inputs(PLAYERS[:-1])
    with pytest.raises(ValueError):
        validate_inputs(PLAYERS, [1], [1])
    with pytest.raises(ValueError):
        validate_inputs(PLAYERS, [99])
    wrong = deepcopy(DATA)
    wrong["elements"][0]["element_type"] = 2
    with pytest.raises(ValueError, match="Squad must contain"):
        optimize(wrong, PLAYERS)


def test_warning_does_not_replace_user_scores():
    data = deepcopy(DATA)
    data["elements"][14]["status"] = "i"
    result = optimize(data, PLAYERS)
    assert result["best"]["captain_id"] == 15
    assert any("not marked available" in w for w in result["warnings"])
