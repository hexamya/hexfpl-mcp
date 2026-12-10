from datetime import datetime, timezone, timedelta
from copy import deepcopy
import httpx
import pytest
from pydantic import TypeAdapter
from hexfpl_mcp.client import FPLClient
from hexfpl_mcp.advanced import (manager_leagues, league_standings, compare_managers,
                                 transfer_performance, player_career, opponent_history)
from hexfpl_mcp.schemas import (ManagerLeaguesResult, LeagueStandingsResult, ManagerComparisonResult,
                                TransferPerformanceResult, PlayerCareerResult, OpponentHistoryResult)


def check(schema, result):
    TypeAdapter(schema).validate_python(result)
    return result


def league_payload(page=1):
    return {"league": {"id": 123, "name": "Test", "code": "secret"},
            "standings": {"page": page, "has_next": True,
                          "results": [{"entry": i, "rank": i, "entry_name": str(i),
                                       "total": 900-i, "player_name": "secret"} for i in range(1,51)]}}


@pytest.mark.parametrize("kind", ["classic", "h2h"])
def test_full_50_league_rows_one_request(kind, monkeypatch):
    from hexfpl_mcp import server
    calls = []
    def handler(req):
        calls.append(req)
        assert req.url.path == f"/api/leagues-{kind}/123/standings/"
        assert req.url.params["page_standings"] == "2"
        return httpx.Response(200, json=league_payload(2))
    c = FPLClient(transport=httpx.MockTransport(handler))
    monkeypatch.setattr(server, "client", c)
    try:
        r = check(LeagueStandingsResult, server.get_league_standings(123, kind, page=2))
        assert len(r["rows"]) == r["page_row_count"] == 50
        assert r["has_next"] is True and r["truncated"] is False
        assert len(calls) == 1
        assert "secret" not in str(c.league(123, kind, 2, 1))
        assert len(calls) == 1
        r = server.get_league_standings(123, kind, page=2, limit=10)
        assert len(r["rows"]) == 10 and r["truncated"] is True and r["page_row_count"] == 50
        with pytest.raises(ValueError):
            server.get_league_standings(123, kind, limit=51)
    finally:
        c.close()


def test_leagues_privacy_and_null():
    raw = {"id": 42, "name": "Team", "player_first_name": "secret",
           "leagues": {"classic": [{"id":123,"name":"League","entry_rank":3,"code":"secret"}],"h2h":[]}}
    c = FPLClient(transport=httpx.MockTransport(lambda req: httpx.Response(200,json=raw)))
    try:
        profile = c.entry(42)
        assert "secret" not in str(profile)
        r = check(ManagerLeaguesResult, manager_leagues(42,profile))
        assert r["classic"][0]["rank"] == 3 and r["h2h"] == []
        assert manager_leagues(42,{"id":42})["classic"] is None
    finally:
        c.close()


def test_page_mismatch_and_duplicate():
    with pytest.raises(ValueError):
        league_standings(123,"classic",2,1,league_payload(1))
    p = league_payload()
    p["standings"]["results"][1]["entry"] = 1
    with pytest.raises(ValueError):
        league_standings(123,"classic",1,1,p)


def fixture():
    types = [1,2,2,2,3,3,3,3,4,4,4,1,3,2,2]
    data = {"elements":[{"id":i,"element_type":pos,"team":i,"web_name":str(i)}
                        for i,pos in enumerate(types,1)],
            "teams":[{"id":1,"name":"Test club"}],
            "events":[{"id":gw,"deadline_time":"2026-01-01T00:00:00Z",
                       "finished":True,"data_checked":True} for gw in (1,2,3,4)]}
    picks = {"entry_history":{"event":4},"active_chip":None,
             "picks":[{"element":i,"position":i,"is_captain":i==5,"is_vice_captain":i==6,
                       "multiplier":2 if i==5 else int(i<=11)} for i in range(1,16)]}
    return data,picks


def test_comparison_partial_template():
    data,picks = fixture()
    class Fake:
        def bootstrap(self): return data
        def entry(self,i):
            if i==3: raise ValueError("not public")
            return {"id":i,"name":str(i),"summary_overall_rank":i*10}
        def entry_picks(self,i,gw):
            if i==2: raise ValueError("not public")
            return picks
    r = check(ManagerComparisonResult,compare_managers(Fake(),[2,1,3],4))
    assert r["profile_count"]==2 and r["complete_picks_count"]==1
    assert r["profile_failures"][0]["entry_id"]==3 and r["pick_failures"][0]["entry_id"]==2
    assert r["template"][0]["player_id"]==5 and r["template"][0]["effective_ownership_pct"]==200
    assert compare_managers(Fake(),[1,2])["template"]==[]
    with pytest.raises(ValueError):
        compare_managers(Fake(),[1,1])


def test_transfers_exclusions_and_missing():
    data,_ = fixture()
    class Fake:
        def bootstrap(self): return data
        def entry_history(self,i):
            return {"current":[{"event":gw,"event_transfers":n,"event_transfers_cost":h}
                               for gw,n,h in [(1,0,0),(2,2,4),(3,1,0),(4,1,0)]],
                    "chips":[{"event":3,"name":"freehit"}]}
        def entry_transfers(self,i):
            return [{"event":gw,"element_in":a,"element_out":b} for gw,a,b in [(2,5,6),(2,7,8),(3,9,10),(4,11,12)]]
        def live(self,gw):
            return {"elements":[{"id":i,"stats":{"total_points":p}} for i,p in [(5,10),(6,2),(7,4),(8,6),(11,5)]]}
    r=check(TransferPerformanceResult,transfer_performance(Fake(),42,4))
    assert r["complete_week_count"]==2 and r["net_gain_covered_weeks"]==2
    assert r["weeks"][2]["status"]=="excluded_transfer_chip"
    assert r["weeks"][3]["net_points_gain"] is None


def test_player_history():
    data,_=fixture()
    summary={"history_past":[{"season_name":"2025/26","total_points":200,"start_cost":100,"end_cost":112}],
             "history":[{"fixture":1,"round":2,"opponent_team":1,"was_home":True,
                         "kickoff_time":"2026-01-01T12:00:00Z","total_points":8,"minutes":90},
                        {"fixture":2,"round":3,"opponent_team":1,"was_home":False,
                         "kickoff_time":"2026-01-02T12:00:00Z","total_points":0,"minutes":0}]}
    r=check(PlayerCareerResult,player_career(data,1,summary))
    assert r["past_seasons"][0]["end_price_m"]==11.2
    r=check(OpponentHistoryResult,opponent_history(data,1,summary,1))
    assert r["match_count"]==2 and r["appearance_count"]==1 and r["total_points"]==8
    assert opponent_history(data,1,summary,1,"away")["total_minutes"]==0
    assert opponent_history(data,1,{},1)["total_points"] is None
