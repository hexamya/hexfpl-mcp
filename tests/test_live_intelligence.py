from datetime import datetime, timezone, timedelta
from copy import deepcopy
import pytest
from pydantic import TypeAdapter
from hexfpl_mcp.live_intelligence import (live_team, sample_ownership, sample_risk,
    reported_rank, safety_score, resolve_event, _sample_ids)
from hexfpl_mcp.schemas import (ManagerLiveResult, EffectiveOwnershipResult, RankRiskResult,
    LiveRankResult, SafetyScoreResult)

NOW=datetime(2026,12,11,0,0,tzinfo=timezone.utc)
GW=15

def fixture(chip=None):
    # XI: GK, 3 DEF, 4 MID, 3 FWD; bench GK, MID, DEF, DEF.
    types=[1,2,2,2,3,3,3,3,4,4,4,1,3,2,2]
    data={"elements":[{"id":i,"element_type":pos,"team":i,"web_name":str(i)}
                       for i,pos in enumerate(types,1)],
          "events":[{"id":GW,"is_current":True,"deadline_time":(NOW-timedelta(days=1)).isoformat(),
                     "finished":False,"data_checked":False}]}
    payload={"active_chip":chip,"automatic_subs":[],
             "entry_history":{"event":GW,"points":50,"total_points":900,"overall_rank":200,"event_transfers_cost":4},
             "picks":[{"element":i,"position":i,"is_captain":i==5,"is_vice_captain":i==6,
                       "multiplier":(3 if chip=="3xc" else 2) if i==5 else int(i<=11 or chip=="bboost")}
                      for i in range(1,16)]}
    matches=[{"id":i,"event":GW,"team_h":i,"team_a":100,"finished":True} for i in range(1,16)]
    live={"elements":[{"id":i,"stats":{"total_points":4,"minutes":90,"bonus":1},
                       "explain":[{"fixture":i}]} for i in range(1,16)]}
    return data,data["events"][0],payload,live,matches

def checked(schema,r):
    TypeAdapter(schema).validate_python(r)
    return r

def missed(live,i):
    live["elements"][i-1]["stats"]={"total_points":0,"minutes":0,"bonus":0}

def test_live_autosub_formation_captain_and_hit():
    d,e,p,l,f=fixture()
    missed(l,2); missed(l,5)
    r=checked(ManagerLiveResult,live_team(42,d,e,p,l,f,NOW))
    assert r["reported_multipliers_gross"]==36
    assert r["projected_gross"]==48 and r["projected_net"]==44
    assert r["projected_captain_id"]==6
    assert {s["element_in"] for s in r["projected_autosubs"]}=={13,14}
    assert r["reported_gameweek_points"]==50

def test_double_fixture_no_early_sub_and_unknown():
    d,e,p,l,f=fixture()
    missed(l,5)
    f.append({"id":100,"event":GW,"team_h":5,"team_a":100,"finished":False})
    r=live_team(42,d,e,p,l,f,NOW)
    assert r["players"][4]["appearance_status"]=="pending"
    assert r["projected_captain_id"]==5
    l["elements"].pop(4)
    r=live_team(42,d,e,p,l,f,NOW)
    assert r["projected_gross"] is None and r["reported_multipliers_gross"] is None

def test_triple_captain_bench_boost_and_provider_subs():
    d,e,p,l,f=fixture("3xc")
    missed(l,5)
    r=live_team(42,d,e,p,l,f,NOW)
    assert r["projected_captain_id"]==6 and r["projected_gross"]==52
    d,e,p,l,f=fixture("bboost")
    assert live_team(42,d,e,p,l,f,NOW)["projected_gross"]==64
    p["automatic_subs"]=[{"element_in":14,"element_out":2}]
    assert live_team(42,d,e,p,l,f,NOW)["projection_basis"]=="provider_multipliers"

def test_goalkeeper_and_absent_captains():
    d,e,p,l,f=fixture()
    for i in (1,5,6): missed(l,i)
    r=live_team(42,d,e,p,l,f,NOW)
    assert r["projected_captain_id"] is None
    assert any(s=={"element_out":1,"element_in":12} for s in r["projected_autosubs"])

def test_ownership_risk_and_limits():
    d,e,p,l,f=fixture("3xc")
    other=deepcopy(p)
    other["picks"][4]["multiplier"]=1
    other["picks"][5]["multiplier"]=3
    r=checked(EffectiveOwnershipResult,sample_ownership(d,GW,[(1,p),(2,other)],now=NOW))
    row=next(x for x in r["players"] if x["player_id"]==5)
    assert row["ownership_pct"]==100 and row["effective_ownership_pct"]==200
    risk=checked(RankRiskResult,sample_risk(42,d,e,p,[(2,other)],l,now=NOW))
    assert next(x for x in risk["players"] if x["player_id"]==5)["relative_observed_points"]==8
    assert next(x for x in risk["players"] if x["player_id"]==6)["relative_points_per_player_point"]==-2
    with pytest.raises(ValueError): _sample_ids([1,1])
    with pytest.raises(ValueError): _sample_ids([1,2,3,4,5])

def test_reported_rank_alignment():
    d,e,p,l,f=fixture()
    h={"current":[{"event":GW-1,"overall_rank":250,"total_points":860}]}
    profile={"id":42,"current_event":GW,"summary_overall_rank":200,"summary_overall_points":900}
    r=checked(LiveRankResult,reported_rank(42,d,e,profile,h,NOW))
    assert r["reported_rank_improvement"]==50
    profile["current_event"]=GW-1
    assert reported_rank(42,d,e,profile,h,NOW)["reported_overall_rank"] is None

def test_safety_ties_freshness_and_missing():
    d,e,p,l,f=fixture()
    h={"current":[{"event":GW-1,"overall_rank":250,"total_points":860}]}
    assert safety_score(42,e,h,now=NOW)["status"]=="histogram_required"
    hist={"gameweek":GW,"generated_at_utc":NOW.isoformat(),"basis":"reported_overall",
          "counts":[{"total_points":910,"managers":200},{"total_points":900,"managers":100},
                    {"total_points":880,"managers":300}]}
    r=checked(SafetyScoreResult,safety_score(42,e,h,hist,current_net=37,now=NOW))
    assert r["threshold_net_gameweek_points"]==40 and r["strictly_above_threshold_net_points"]==41
    assert r["rank_interval_at_threshold"]==[201,300]
    assert r["additional_points_to_threshold"]==3
    assert safety_score(42,e,h,hist,target_rank=601,now=NOW)["status"]=="target_outside_population_or_unknown"
    assert safety_score(42,e,h,hist,now=NOW+timedelta(minutes=16))["status"]=="stale_histogram"
    hist["gameweek"]=GW-1
    with pytest.raises(ValueError): safety_score(42,e,h,hist,now=NOW)

def test_event_rejects_unlocked():
    d,e,p,l,f=fixture()
    assert resolve_event(d,now=NOW)==e
    e["deadline_time"]=(NOW+timedelta(hours=1)).isoformat()
    with pytest.raises(ValueError): resolve_event(d,now=NOW)


def test_optional_aggregate_reader(tmp_path,monkeypatch):
    import json
    from hexfpl_mcp.aggregate_live import aggregate_ownership, aggregate_risk, configured_histogram
    d,e,p,l,f=fixture()
    monkeypatch.setenv("HEXFPL_LIVE_SNAPSHOT_DIR",str(tmp_path))
    assert aggregate_ownership(d,GW,"top10k",now=NOW)["data_status"]=="unavailable"
    payload={"season":"2026/27","gameweek":GW,"cohort":"top10k","basis":"reported_scoring_multipliers",
             "generated_at_utc":NOW.isoformat(),"population_count":2,
             "players":[{"player_id":i,"owned":2,"zero_multiplier":0 if i<=11 else 2,
                         "multiplier_sum":4 if i==5 else 2 if i<=11 else 0,
                         "captain_multiplier":2 if i==5 else 0} for i in range(1,16)]}
    path=tmp_path/f"gw-{GW:02d}-top10k.json"
    path.write_text(json.dumps(payload))
    r=checked(EffectiveOwnershipResult,aggregate_ownership(d,GW,"top10k",now=NOW,internal_full=True))
    assert r["data_status"]=="available" and r["population_count"]==2
    assert r["players"][0]["effective_ownership_pct"]==200 and r["sample_entry_ids"]==[]
    risk=checked(RankRiskResult,aggregate_risk(42,d,e,p,r,l,now=NOW))
    assert all(x["relative_points_per_player_point"]==0 for x in risk["players"])
    payload["players"][0]["owned"]=1
    path.write_text(json.dumps(payload))
    assert aggregate_ownership(d,GW,"top10k",now=NOW)["data_status"]=="unavailable"
    payload["players"][0]["owned"]=2
    payload["generated_at_utc"]=(NOW-timedelta(minutes=16)).isoformat()
    path.write_text(json.dumps(payload))
    assert aggregate_ownership(d,GW,"top10k",now=NOW)["data_status"]=="unavailable"
    ranks=tmp_path/f"gw-{GW:02d}-ranks.json"
    ranks.write_text(json.dumps({"season":"2026/27","gameweek":GW,"generated_at_utc":NOW.isoformat(),
                    "basis":"reported_overall","counts":[{"total_points":900,"managers":300}]}))
    assert configured_histogram(GW)["counts"][0]["managers"]==300
    assert "season" not in configured_histogram(GW)

def test_live_tool_wrappers(monkeypatch):
    from hexfpl_mcp import server
    from hexfpl_mcp import live_intelligence as li
    from hexfpl_mcp import aggregate_live as al
    d,e,p,l,f=fixture()
    monkeypatch.setattr(li,"_now",lambda now=None:NOW)
    monkeypatch.delenv("HEXFPL_LIVE_SNAPSHOT_DIR",raising=False)
    class Fake:
        def bootstrap(self): return d
        def entry_picks(self,entry_id,gw): return p
        def fixtures(self): return f
        def live(self,gw): return l
        def entry(self,i): return {"id":i,"current_event":GW,"summary_overall_rank":200}
        def entry_history(self,i): return {"current":[{"event":GW-1,"overall_rank":250,"total_points":860}]}
    monkeypatch.setattr(server,"client",Fake())
    checked(ManagerLiveResult,server.get_manager_live_status(42))
    checked(EffectiveOwnershipResult,server.get_effective_ownership([42]))
    assert server.get_effective_ownership(cohort="top10k")["data_status"]=="unavailable"
    checked(LiveRankResult,server.get_live_rank(42))
    checked(SafetyScoreResult,server.get_safety_score(42))
    checked(RankRiskResult,server.analyze_manager_rank_risk(42,[43]))
    assert server.analyze_manager_rank_risk(42,cohort="elite")["data_status"]=="unavailable"
