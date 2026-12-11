import httpx
import pytest
from pydantic import TypeAdapter

from hexfpl_mcp.client import FPLClient
from hexfpl_mcp.matchups import cup_matches, h2h_matches
from hexfpl_mcp.schemas import ManagerCupResult, H2HMatchesResult

DATA = {"events": [
    {"id": 14, "finished": True, "data_checked": True},
    {"id": 15, "is_next": True, "finished": False, "is_current": False},
]}


def match(i=1, gw=14, winner=42, opponent=99):
    return {"id": i, "event": gw, "entry_1_entry": 42, "entry_2_entry": opponent,
            "entry_1_name": "Team A", "entry_2_name": "Team B",
            "entry_1_player_name": "private name", "entry_2_player_name": "private name",
            "entry_1_points": 51 if gw == 14 else 0, "entry_2_points": 51 if gw == 14 else 0,
            "winner": winner, "is_knockout": True, "knockout_name": "Round"}


def test_cup_matches_with_tiebreak_and_future(monkeypatch):
    from hexfpl_mcp import server
    past, future = match(), match(2, 15, None, 100)
    calls = []
    def handler(req):
        calls.append(req.url.path)
        if req.url.path.endswith("bootstrap-static/"):
            return httpx.Response(200, json=DATA)
        assert req.url.path == "/api/entry/42/"
        return httpx.Response(200, json={"id":42, "player_first_name":"private name",
            "leagues":{"classic":[], "h2h":[], "cup":{"status":{"qualification_state":"QUALIFIED"},
            "matches":[past,future]}, "cup_matches":[past]}})
    with_client = FPLClient(transport=httpx.MockTransport(handler))
    monkeypatch.setattr(server, "client", with_client)
    try:
        result = TypeAdapter(ManagerCupResult).validate_python(server.get_manager_cup_matches(42))
        assert result["next_gameweek"] == 15
        assert result["qualification_state"] == "QUALIFIED"
        assert len(result["matches"]) == 2
        assert result["matches"][0]["result"] == "won"
        assert result["matches"][1]["result"] == "scheduled"
        assert result["matches"][1]["opponent_entry_id"] == 100
        assert result["matches"][1]["entry_points"] is None
        assert "private name" not in str(with_client.entry(42))
        assert "private name" not in str(result)
        assert len(server.get_manager_cup_matches(42,15)["matches"]) == 1
        assert len(calls) == 2
    finally:
        with_client.close()


def test_cup_missing_is_not_elimination():
    result = cup_matches(42, {"id":42}, DATA)
    assert result["data_status"] == "unavailable"
    assert result["qualification_state"] is None and result["matches"] == []
    result = cup_matches(42, {"id":42,"leagues":{"cup_matches":[]}}, DATA)
    assert result["data_status"] == "available" and not result["matches"]


def test_cup_losing_and_unknown_winner():
    m = match(winner=99)
    profile = {"id":42,"leagues":{"cup_matches":[m]}}
    assert cup_matches(42,profile,DATA)["matches"][0]["result"] == "lost"
    m["winner"] = None
    assert cup_matches(42,profile,DATA)["matches"][0]["result"] == "finished"
    m["winner"] = 101
    with pytest.raises(ValueError):
        cup_matches(42,profile,DATA)


def test_h2h_filters_page_and_privacy(monkeypatch):
    from hexfpl_mcp import server
    calls=[]
    def handler(req):
        calls.append(req)
        if req.url.path.endswith("bootstrap-static/"):
            return httpx.Response(200,json=DATA)
        assert req.url.path == "/api/leagues-h2h-matches/league/123/"
        assert dict(req.url.params) == {"page":"2","entry":"42","event":"15"}
        return httpx.Response(200,json={"has_next":True,"page":2,"results":[
            match(1,14,42), match(2,15,None), {**match(3,15,None),"entry_1_entry":77}]})
    c=FPLClient(transport=httpx.MockTransport(handler))
    monkeypatch.setattr(server,"client",c)
    try:
        r=TypeAdapter(H2HMatchesResult).validate_python(server.get_h2h_matches(123,42,15,2))
        assert r["page_row_count"]==3 and r["matched_row_count"]==1 and r["has_next"]
        assert r["matches"][0]["opponent_entry_id"]==99
        assert "private name" not in str(c.h2h_matches(123,42,15,2))
        assert len(calls)==2
        with pytest.raises(ValueError):
            server.get_h2h_matches(123,42,15,limit=51)
    finally:
        c.close()


def test_h2h_draw_requires_checked_gameweek():
    r={**match(winner=None),"is_knockout":False}
    result=h2h_matches(123,{"results":[r],"has_next":False},DATA,42)
    assert result["matches"][0]["result"]=="draw"
    result=h2h_matches(123,{"results":[r],"has_next":False},{},42)
    assert result["matches"][0]["result"]=="unknown"


def test_h2h_mismatch_and_duplicate_rejected():
    with pytest.raises(ValueError):
        h2h_matches(123,{"results":[match(),match()]},DATA)
    with pytest.raises(ValueError):
        h2h_matches(123,{"results":[{**match(),"league":321}]},DATA)
    with pytest.raises(ValueError):
        h2h_matches(123,{"results":[],"page":2},DATA)
