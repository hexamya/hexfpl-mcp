from datetime import datetime, timezone, timedelta
import asyncio
import httpx
import pytest
from pydantic import TypeAdapter
from mcp.server.fastmcp import FastMCP
from hexfpl_mcp.private_predictions import (PrivateProvider, parse_snapshot, configured_provider,
    register_private_tools, projections)
from hexfpl_mcp.multiweek import prepare, lineups, transfers
from hexfpl_mcp.schemas import MultiweekLineupResult, MultiweekTransferResult, HexProjectionResult

NOW=datetime(2026,12,11,tzinfo=timezone.utc)

def fixture():
    types=[1,1]+[2]*5+[3]*5+[4]*3+[3,2]
    d={"elements":[{"id":i,"team":i,"element_type":pos,"web_name":str(i),
                    "status":"a","now_cost":60 if i==16 else 40 if i==17 else 50,
                    "ep_next":"99" if i==8 else "1"} for i,pos in enumerate(types,1)],
       "events":[{"id":i,"deadline_time":(NOW+timedelta(days=i-15,hours=1)).isoformat()} for i in range(1,39)]}
    payload={"schema_version":1,"season":"2026/27","generated_at_utc":NOW.isoformat(),
             "gameweeks":[15,16],"players":[{"player_id":i,"expected_points":[8,9] if i==16 else [7,7] if i==9 else [4,4]} for i in range(1,18)]}
    return d,payload

def check(schema,r):
    TypeAdapter(schema).validate_python(r)
    return r

def test_transport_cache_and_missing_no_fallback():
    d,p=fixture()
    calls=[]
    def handler(req):
        calls.append(req)
        assert req.headers["authorization"]=="Bearer test-token"
        assert req.url.path=="/v1/predictions"
        assert req.url.params["start_gameweek"]=="15"
        return httpx.Response(200,json=p)
    provider=PrivateProvider("https://private.example","test-token",httpx.MockTransport(handler))
    s=provider.fetch(d,2,NOW)
    assert provider.fetch(d,2,NOW)==s and len(calls)==1
    r=check(HexProjectionResult,projections(d,s,[8,9,16],sort_by="total_expected_points"))
    assert r["players"][0]["player_id"]==16
    assert "test-token" not in str(r)
    with pytest.raises(ValueError):
        parse_snapshot(p,[15,16],{x["id"]:x for x in d["elements"]},NOW+timedelta(hours=25))
    p["players"][7]["expected_points"]=[None,None]
    s=parse_snapshot(p,[15,16],{x["id"]:x for x in d["elements"]},NOW)
    assert projections(d,s,[8])["players"][0]["expected_points"]==[None,None]

def test_invalid_forecast_and_redacted_failure():
    d,p=fixture()
    catalog={x["id"]:x for x in d["elements"]}
    p["season"]="2025/26"
    with pytest.raises(ValueError): parse_snapshot(p,[15,16],catalog,NOW)
    provider=PrivateProvider("https://private.example","secret",httpx.MockTransport(lambda r:httpx.Response(302,headers={"Location":"https://other.example/secret"})))
    with pytest.raises(RuntimeError) as exc: provider.fetch(d,2,NOW)
    assert "secret" not in str(exc.value)

def test_fetch_time_is_visible_without_replacing_generation_time():
    data, payload = fixture()
    catalog = {player["id"]: player for player in data["elements"]}
    generated = NOW - timedelta(minutes=5)
    payload["generated_at_utc"] = generated.isoformat()
    legacy = projections(data, parse_snapshot(payload, [15, 16], catalog, NOW))
    assert legacy["fetched_at_utc"] is None

    payload["fetched_at_utc"] = NOW.isoformat()
    with_fetch_time = check(HexProjectionResult, projections(data, parse_snapshot(payload, [15, 16], catalog, NOW)))
    assert with_fetch_time["generated_at_utc"] == generated.isoformat()
    assert with_fetch_time["fetched_at_utc"] == NOW.isoformat()

    for invalid in ("2026-12-11T00:00:00", (generated - timedelta(seconds=1)).isoformat(),
                    (NOW + timedelta(seconds=1)).isoformat()):
        payload["fetched_at_utc"] = invalid
        with pytest.raises(ValueError, match="timestamp"):
            parse_snapshot(payload, [15, 16], catalog, NOW)

    payload.update(generated_at_utc=(NOW - timedelta(hours=25)).isoformat(), fetched_at_utc=NOW.isoformat())
    with pytest.raises(ValueError, match="timestamp"):
        parse_snapshot(payload, [15, 16], catalog, NOW)

    payload.update(generated_at_utc=None, fetched_at_utc=None, recorded_at_utc=NOW.isoformat())
    observed = check(HexProjectionResult, projections(data, parse_snapshot(payload, [15, 16], catalog, NOW)))
    assert observed["generated_at_utc"] is None and observed["fetched_at_utc"] is None
    assert observed["recorded_at_utc"] == NOW.isoformat()
    payload["recorded_at_utc"] = (NOW - timedelta(hours=25)).isoformat()
    with pytest.raises(ValueError, match="timestamp"):
        parse_snapshot(payload, [15, 16], catalog, NOW)

def test_pagination_raw_scores():
    d,p=fixture()
    s=parse_snapshot(p,[15,16],{x["id"]:x for x in d["elements"]},NOW)
    r=check(HexProjectionResult,projections(d,s,limit=2))
    assert [x["player_id"] for x in r["players"]]==[1,2]
    assert r["next_offset"]==2
    assert projections(d,s,limit=2,offset=2)["players"][0]["player_id"]==3
    assert all(x["position"]=="MID" for x in projections(d,s,position="MID")["players"])
    del s["scores"][8]
    r=projections(d,s,[8])
    assert r["players"][0]["expected_points"]==[None,None] and r["complete_player_count"]==0


def test_independent_multiweek_optimization(monkeypatch):
    monkeypatch.delenv("HEXFPL_PRIVATE_API_URL",raising=False)
    monkeypatch.delenv("HEXFPL_PRIVATE_API_TOKEN",raising=False)
    d,p=fixture()
    # Caller scores deliberately contradict ep_next and private provider order.
    scores=[{"player_id":r["player_id"],"scores":r["expected_points"]} for r in p["players"]]
    s=prepare(d,[15,16],scores,now=NOW)
    squad=list(range(1,16))
    r=check(MultiweekLineupResult,lineups(d,squad,s))
    assert r["weeks"][0]["lineup"]["captain_id"]==9
    assert r["score_source"]=="caller_supplied_unverified"
    lock=prepare(d,[15,16],scores,{"decay":1,"free_transfer_value":0},[8,None],NOW)
    r=check(MultiweekLineupResult,lineups(d,squad,lock))
    assert r["weeks"][0]["lineup"]["captain_id"]==8
    assert r["policy"]["decay"]==1
    sales=[{"player_id":i,"selling_price_m":5} for i in squad]
    r=check(MultiweekTransferResult,transfers(d,squad,s,bank_m=0,selling_prices=sales,
                                      free_transfers=2,transfers_already_made=0))
    assert r["plans"] and 16 in r["plans"][0]["in_ids"]
    assert r["plans"][0]["free_transfer_opportunity_cost"]==3
    s["scores"][8][0]=None
    assert transfers(d,squad,s)["plans"]==[]
    assert lineups(d,squad,s)["missing_gameweeks"]==[15]
    with pytest.raises(ValueError):
        prepare(d,[15,16],scores,{"decay":2},now=NOW)
    with pytest.raises(ValueError):
        prepare(d,[15,17],scores,now=NOW)


def test_registration_in_all_transports(monkeypatch):
    from hexfpl_mcp.server import create_http_server, PUBLIC_READ
    from hexfpl_mcp.chatgpt_hosted import create_chatgpt_server
    monkeypatch.delenv("HEXFPL_PRIVATE_API_URL",raising=False)
    monkeypatch.delenv("HEXFPL_PRIVATE_API_TOKEN",raising=False)
    assert configured_provider() is None
    assert not register_private_tools(FastMCP("test"),None,PUBLIC_READ)
    public=asyncio.run(create_http_server().list_tools())
    assert len(public)==40 and "get_hexfpl_predictions" not in {t.name for t in public}
    assert {"optimize_multiweek_lineup","optimize_multiweek_transfers"}.issubset({t.name for t in public})
    monkeypatch.setenv("HEXFPL_PRIVATE_API_URL","https://private.example")
    with pytest.raises(ValueError): configured_provider()
    monkeypatch.setenv("HEXFPL_PRIVATE_API_TOKEN","test-token")
    expected={"get_hexfpl_predictions"}
    m=FastMCP("test")
    assert register_private_tools(m,None,PUBLIC_READ)
    for server,count in [(m,1),(create_http_server(),41),(create_chatgpt_server("mcp.example.com",live_data=True),41),
                         (create_chatgpt_server("mcp.example.com",live_data=False),1)]:
        tools=asyncio.run(server.list_tools())
        assert len(tools)==count
        assert expected.issubset({t.name for t in tools})==(server is m or count==41)
        if count==41:
            assert {"optimize_multiweek_lineup","optimize_multiweek_transfers"}.issubset({t.name for t in tools})
    monkeypatch.setenv("HEXFPL_PRIVATE_API_URL","http://private.example")
    with pytest.raises(ValueError): configured_provider()
