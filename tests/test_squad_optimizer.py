from copy import deepcopy
from types import SimpleNamespace

import pytest

from hexfpl_mcp.squad_optimizer import optimize_squad, validate_inputs
from hexfpl_mcp.optimization import optimize
from hexfpl_mcp.squad import preview

POSITIONS = ["GKP"]*2 + ["DEF"]*5 + ["MID"]*5 + ["FWD"]*3 + ["MID"]
DATA = {
    "teams":[{"id":i,"short_name":f"T{i}"} for i in range(1,7)],
    "element_types":[{"id":j,"singular_name_short":p} for j,p in enumerate(("GKP","DEF","MID","FWD"),1)],
    "elements":[{"id":i,"web_name":f"P{i}","team":(i-1)%5+1 if i<16 else 6,
                 "element_type":("GKP","DEF","MID","FWD").index(p)+1,
                 "now_cost":60 if i<16 else 70,"status":"a"} for i,p in enumerate(POSITIONS,1)]
}
PLAYERS = [{"player_id":i,"score":i} for i in range(1,17)]


def test_milp_matches_exhaustive_small_pool():
    # Independently enumerate all possible valid squads and optimize each XI.
    expected = max(optimize(DATA,[p for p in PLAYERS if p["player_id"]!=d])["best"]["objective_value"]
                   for d in (8,9,10,11,12,16))
    r = optimize_squad(DATA,PLAYERS,91)
    assert r["status"]=="optimal"
    best=r["best"]
    assert best["objective_value"]==expected
    assert best["cost_m"]<=91
    assert best["captain_id"]==16
    assert preview(DATA,best["squad_ids"],[p["player_id"] for p in best["starting_xi"]],
                   best["captain_id"],best["vice_captain_id"],
                   [p["player_id"] for p in best["bench"]],new_squad_budget_m=91)["valid"]


def test_budget_locks_and_infeasible():
    r=optimize_squad(DATA,PLAYERS,90)
    assert r["status"]=="optimal" and 16 not in r["best"]["squad_ids"]
    assert optimize_squad(DATA,PLAYERS,89)["status"]=="infeasible"
    assert optimize_squad(DATA,PLAYERS,90,must_include=[16])["status"]=="infeasible"
    r=optimize_squad(DATA,PLAYERS,91,exclude=[16])
    assert r["status"]=="optimal" and 16 not in r["best"]["squad_ids"]


def test_invalid_catalog_and_inputs():
    with pytest.raises(ValueError):
        validate_inputs(PLAYERS,90,[16],[16])
    with pytest.raises(ValueError):
        validate_inputs(PLAYERS,90.01)
    data=deepcopy(DATA)
    del data["elements"][0]["now_cost"]
    with pytest.raises(ValueError,match="price"):
        optimize_squad(data,PLAYERS)


def test_timeout_and_invalid_incumbent(monkeypatch):
    import scipy.optimize
    monkeypatch.setattr(scipy.optimize,"milp",lambda **kw:SimpleNamespace(status=1,x=None))
    r=optimize_squad(DATA,PLAYERS)
    assert r["status"]=="time_limit_no_solution" and r["best"] is None
    monkeypatch.setattr(scipy.optimize,"milp",lambda **kw:SimpleNamespace(status=0,x=[0]*48,fun=0))
    r=optimize_squad(DATA,PLAYERS)
    assert r["status"]=="solver_error" and r["best"] is None


def test_timeout_with_valid_incumbent(monkeypatch):
    import scipy.optimize
    solve=scipy.optimize.milp
    def limited(**kw):
        result=solve(**kw)
        result.status=1
        return result
    monkeypatch.setattr(scipy.optimize,"milp",limited)
    r=optimize_squad(DATA,PLAYERS,91)
    assert r["status"]=="feasible_time_limit" and r["best"] is not None
