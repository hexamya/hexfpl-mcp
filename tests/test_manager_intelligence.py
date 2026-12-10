from datetime import datetime, timedelta, timezone
from pydantic import TypeAdapter
import pytest
from hexfpl_mcp.manager_intelligence import chip_inventory, expected_points, recommend, plan, context
from hexfpl_mcp.schemas import (ChipInventoryResult, PublishedPointsResult, TransferRecommendationsResult,
                                SquadPlanResult, ManagerContextResult)

NOW = datetime(2026, 12, 10, tzinfo=timezone.utc)

def fixture(gw=20):
    players = []
    for pos, n in [(1,2),(2,5),(3,5),(4,3)]:
        for j in range(n):
            i = len(players)+1
            players.append({"id":i,"team":i,"element_type":pos,"web_name":str(i),
                            "status":"a","now_cost":50,"ep_next":"4"})
    players += [{"id":16,"team":16,"element_type":3,"web_name":"new","status":"a","now_cost":60,"ep_next":"8"},
                {"id":17,"team":17,"element_type":2,"web_name":"cheap","status":"a","now_cost":40,"ep_next":"4"}]
    return {"elements": players,"teams":[{"id":i,"short_name":str(i)} for i in range(1,18)],
            "element_types":[{"id":i,"singular_name_short":p} for i,p in enumerate(["GKP","DEF","MID","FWD"],1)],
            "events":[{"id":i,"is_next":i==gw,"deadline_time":(NOW+timedelta(days=i-gw,hours=1)).isoformat()} for i in range(1,39)]}

def check(schema, result):
    TypeAdapter(schema).validate_python(result)
    return result

def scores():
    return [{"player_id":i,"score":8 if i==16 else 4} for i in range(1,18)]

def test_chips_reset_and_freehit():
    d=fixture()
    h={"current":[{"event":i,"event_transfers":0,"event_transfers_cost":0} for i in range(1,20)],
       "chips":[{"event":19,"name":"freehit"},{"event":10,"name":"wildcard"}]}
    r=check(ChipInventoryResult,chip_inventory(d,42,{"started_event":1},h,NOW))
    assert r["history_complete"]
    c={x["chip"]:x["open_gameweek_status"] for x in r["chips"]}
    assert c["freehit"]=="consecutive_free_hit"
    assert c["wildcard"]=="available_under_public_history"
    h["current"].pop()
    assert not chip_inventory(d,42,{"started_event":1},h,NOW)["history_complete"]

def test_published_points():
    d=fixture()
    f=[{"id":1,"event":20,"team_h":16,"team_a":1},{"id":2,"event":20,"team_h":16,"team_a":2}]
    r=check(PublishedPointsResult,expected_points(d,f,[16,3],now=NOW))
    assert r["players"][0]["expected_points"]==8
    assert r["players"][0]["scheduled_fixture_count"]==2
    assert r["players"][1]["expected_points"] is None

def test_recommend_budget_and_gain():
    d=fixture()
    squad=list(range(1,16))
    r=check(TransferRecommendationsResult,recommend(d,squad,scores(),max_moves=1))
    assert r["plans"][0]["feasibility"]=="conditional_unknown"
    assert r["plans"][0]["gross_gain"]==8
    sales=[{"player_id":i,"selling_price_m":5} for i in squad]
    r=recommend(d,squad,scores(),bank_m=0,selling_prices=sales,free_transfers=2,transfers_already_made=0)
    assert r["plans"][0]["in_ids"]==[16,17]
    assert r["plans"][0]["bank_after_m"]==0 and r["plans"][0]["net_gain"]==8
    assert not recommend(d,squad,scores(),bank_m=0,selling_prices=sales,free_transfers=2,max_moves=1)["plans"]

def test_plan_freehit_restoration_and_chip_limits():
    d=fixture()
    squad=list(range(1,16))
    move={"out_id":8,"in_id":16,"selling_price_m":5,"buy_price_m":6}
    weeks=[{"gameweek":20,"chip":"freehit","moves":[move],"scores":scores()},
           {"gameweek":21,"chip":"3xc","moves":[],"scores":scores()}]
    r=check(SquadPlanResult,plan(d,squad,1,2,weeks,[],NOW))
    assert 16 in r["weeks"][0]["squad_ids"] and 16 not in r["final_squad_ids"]
    assert r["final_bank_m"]==1 and r["final_free_transfers"]==3
    assert r["weeks"][0]["hit"]==0
    with pytest.raises(ValueError):
        plan(d,squad,1,2,weeks,[{"event":19,"name":"freehit"}],NOW)
    with pytest.raises(ValueError):
        plan(d,squad,0,2,weeks,[],NOW)

def test_context_freehit():
    d=fixture()
    class Fake:
        def bootstrap(self): return d
        def entry(self,i): return {"id":i,"started_event":1}
        def entry_history(self,i): return {"current":[{"event":i,"event_transfers":0,"event_transfers_cost":0} for i in range(1,20)],"chips":[{"event":19,"name":"freehit"}]}
        def entry_picks(self,i,gw): return {"active_chip":"freehit" if gw==19 else None,"picks":[{"element":j,"position":j} for j in range(1,16)],"entry_history":{"event":gw}}
    r=check(ManagerContextResult,context(Fake(),42,NOW)[1])
    assert r["last_locked_team"]["gameweek"]==19
    assert r["last_permanent_team"]["gameweek"]==18


def test_entry_recommendation_automatic(monkeypatch):
    from hexfpl_mcp.manager_intelligence import recommendation_for_entry
    import hexfpl_mcp.manager_intelligence as mi
    d=fixture()
    monkeypatch.setattr(mi,"_now",lambda now: NOW)
    class Fake:
        def bootstrap(self): return d
        def entry(self,i): return {"id":i,"started_event":1}
        def entry_history(self,i): return {"current":[{"event":i,"event_transfers":0,"event_transfers_cost":0} for i in range(1,20)],"chips":[]}
        def entry_picks(self,i,gw): return {"active_chip":None,"picks":[{"element":j,"position":j} for j in range(1,16)],"entry_history":{"event":gw}}
        def fixtures(self): return [{"id":i,"event":20,"team_h":i,"team_a":17} for i in range(1,17)]
    r=check(TransferRecommendationsResult,recommendation_for_entry(Fake(),42))
    assert r["squad_source"]=="last_published_permanent_squad"
    assert r["score_source"]=="published_fpl_ep_next"
    assert r["reconstructed_starting_ft"]==5
    assert r["plans"][0]["feasibility"]=="conditional_unknown"
    assert r["plans"][0]["additional_hit"] is None

def test_missing_schedule_and_first_deadline():
    d=fixture()
    d["events"].pop()
    assert expected_points(d,[],[1],now=NOW)["provider_week_aligned"] is False
    d=fixture(1)
    with pytest.raises(ValueError):
        plan(d,list(range(1,16)),1,2,[{"gameweek":1,"chip":None,"moves":[],"scores":scores()}],[],NOW)
