from copy import deepcopy
import pytest

from hexfpl_mcp.transfers import evaluate
from hexfpl_mcp.schemas import TransferScenariosResult
from pydantic import TypeAdapter

POSITIONS = ["GKP"] * 2 + ["DEF"] * 5 + ["MID"] * 5 + ["FWD"] * 3
SQUAD = list(range(1, 16))
DATA = {
    "teams": [{"id": i, "short_name": f"T{i}"} for i in range(1, 7)],
    "element_types": [{"id": i, "singular_name_short": p} for i, p in enumerate(("GKP","DEF","MID","FWD"), 1)],
    "elements": [{"id": i, "web_name": f"P{i}", "team": (i-1)%5+1,
                  "element_type": ("GKP","DEF","MID","FWD").index(p)+1,
                  "now_cost": 60, "status": "a"} for i,p in enumerate(POSITIONS,1)] +
                [{"id": 16, "web_name": "New MID", "team": 6, "element_type": 3, "now_cost": 75, "status": "a"},
                 {"id": 17, "web_name": "New DEF", "team": 6, "element_type": 2, "now_cost": 55, "status": "a"},
                 {"id": 18, "web_name": "Other MID", "team": 2, "element_type": 3, "now_cost": 60, "status": "i"}]
}


def move(out, incoming, sale=6.0):
    return {"out_id": out, "in_id": incoming, "selling_price_m": sale}


def run(*plans, data=DATA, bank=1.5, free=1, prior=0):
    return evaluate(data, SQUAD, [{"moves": list(p)} for p in plans], bank, free, prior)


def test_independent_scenarios_and_exact_budget():
    result = run([move(8,16)], [move(8,16), move(3,17)])
    a,b = result["scenarios"]
    assert a["status"] == b["status"] == "feasible_under_assumptions"
    assert a["bank_after_m"] == 0 and b["bank_after_m"] == 0.5
    assert a["additional_hit_points"] == 0 and b["additional_hit_points"] == 4
    assert b["break_even_points_gain"] == 4
    assert a["free_transfers_remaining"] == 0
    assert 8 not in a["resulting_squad"] and 16 in a["resulting_squad"]
    assert result["submitted"] is False
    result["provenance"] = {"source":"test", "analyzed_at_utc":"test", "cache_max_age_seconds":0}
    assert TypeAdapter(TransferScenariosResult).validate_python(result)["scenarios"][0]["moves"][0]["in"]["player_id"] == 16


def test_unknown_finances_not_zero():
    r = run([move(8,16,None)], bank=None, free=None, prior=None)["scenarios"][0]
    assert r["status"] == "undetermined"
    assert r["bank_after_m"] is None and r["additional_hit_points"] is None
    assert set(r["unknown_inputs"]) == {"bank","selling_prices","free_transfers","transfers_already_made"}


def test_invalid_budget_position_and_ownership():
    scenarios = run([move(8,16)], [move(8,17)], [move(8,9)], [move(19,16)], bank=0)["scenarios"]
    codes = [{e["code"] for e in r["errors"]} for r in scenarios]
    assert "insufficient_budget" in codes[0]
    assert "invalid_position_quotas" in codes[1]
    assert "incoming_already_owned" in codes[2]
    assert "outgoing_not_owned" in codes[3]


def test_club_limit_and_injury_warning():
    r = run([move(8,18)])["scenarios"][0]
    assert "final_club_limit" in {e["code"] for e in r["errors"]}
    assert "incoming_availability_not_confirmed" in {w["code"] for w in r["warnings"]}
    data = deepcopy(DATA)
    data["elements"][1]["team"] = 1
    # Already four club-1 players; selling one restores compliance.
    r = run([move(11,16)], data=data)["scenarios"][0]
    assert r["status"] == "feasible_under_assumptions"


def test_normal_transfer_cap():
    assert "gameweek_transfer_limit" in {e["code"] for e in run([move(8,16),move(3,17)], prior=19)["scenarios"][0]["errors"]}
    assert run([move(8,16)], free=0)["scenarios"][0]["additional_hit_points"] == 4


@pytest.mark.parametrize("kwargs", [{"bank":1.01},{"bank":-1},{"free":6},{"prior":21}])
def test_bad_inputs(kwargs):
    with pytest.raises(ValueError):
        run([move(8,16)], **kwargs)


def test_duplicates_and_missing_prices():
    r = run([move(8,16),move(8,16)])["scenarios"][0]
    assert "duplicate_transfer_player" in {e["code"] for e in r["errors"]}
    data = deepcopy(DATA)
    del data["elements"][15]["now_cost"]
    r = run([move(8,16)], data=data)["scenarios"][0]
    assert r["status"] == "undetermined" and "buy_prices" in r["unknown_inputs"]
