from datetime import datetime, timezone, timedelta
import asyncio
import httpx
import pytest
from pydantic import TypeAdapter
from mcp.server.fastmcp import FastMCP
from hexfpl_mcp.private_predictions import (PrivateProvider, parse_snapshot, configured_provider,
    register_private_tools, captain, lineups, transfers, projections)
from hexfpl_mcp.schemas import HexCaptainResult, HexLineupResult, HexTransferResult, HexProjectionResult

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
    r=check(HexProjectionResult,projections(d,s,[8,9,16]))
    assert r["players"][0]["player_id"]==16
    assert "test-token" not in str(r)
    with pytest.raises(ValueError):
        provider.fetch(d,2,NOW+timedelta(hours=25))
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

def test_captain_and_multiweek_recommend():
    d,p=fixture()
    catalog={x["id"]:x for x in d["elements"]}
    s=parse_snapshot(p,[15,16],catalog,NOW)
    r=check(HexCaptainResult,captain(d,s,[8,9]))
    assert r["captain_id"]==9 # ep_next would choose 8
    squad=list(range(1,16))
    r=check(HexLineupResult,lineups(d,squad,"caller_supplied",s))
    assert r["weeks"][0]["lineup"]["captain_id"]==9
    sales=[{"player_id":i,"selling_price_m":5} for i in squad]
    r=check(HexTransferResult,transfers(d,squad,"caller_supplied",s,bank_m=0,selling_prices=sales,
                                      free_transfers=2,transfers_already_made=0))
    assert r["plans"] and 16 in r["plans"][0]["in_ids"]
    assert r["plans"][0]["free_transfer_opportunity_cost"]==3
    s["scores"][8][0]=None
    assert transfers(d,squad,"caller_supplied",s)["plans"]==[]
    assert lineups(d,squad,"caller_supplied",s)["missing_gameweeks"]==[15]

def test_registration_in_all_transports(monkeypatch):
    from hexfpl_mcp.server import create_http_server, PUBLIC_READ
    from hexfpl_mcp.chatgpt_hosted import create_chatgpt_server
    monkeypatch.delenv("HEXFPL_PRIVATE_API_URL",raising=False)
    monkeypatch.delenv("HEXFPL_PRIVATE_API_TOKEN",raising=False)
    assert configured_provider() is None
    assert not register_private_tools(FastMCP("test"),None,PUBLIC_READ)
    monkeypatch.setenv("HEXFPL_PRIVATE_API_URL","https://private.example")
    with pytest.raises(ValueError): configured_provider()
    monkeypatch.setenv("HEXFPL_PRIVATE_API_TOKEN","test-token")
    expected={"get_hexfpl_predictions","recommend_hexfpl_captain","recommend_hexfpl_lineup","recommend_hexfpl_transfers"}
    m=FastMCP("test")
    assert register_private_tools(m,None,PUBLIC_READ)
    for server,count in [(m,4),(create_http_server(),42),(create_chatgpt_server("mcp.example.com",live_data=True),42),
                         (create_chatgpt_server("mcp.example.com",live_data=False),1)]:
        tools=asyncio.run(server.list_tools())
        assert len(tools)==count
        assert expected.issubset({t.name for t in tools})==(count!=1)
    monkeypatch.setenv("HEXFPL_PRIVATE_API_URL","http://private.example")
    with pytest.raises(ValueError): configured_provider()
