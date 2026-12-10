"""Optional client and decision tools for a private HexFPL projection provider.

Only the wire contract and downstream decision heuristic are public.
No upstream implementation, credential, or provider address is included.
"""
import json
import math
import os
from collections import defaultdict
from datetime import datetime, timezone, timedelta
from itertools import combinations
from threading import RLock
from time import monotonic
from urllib.parse import urlsplit

import httpx

from .manager_intelligence import _events, _catalog, _squad, _legal, _money, _lineup, QUOTAS, context
from .performance import timestamp
from .schemas import (HexProjectionResult, HexCaptainResult, HexLineupResult,
                      HexTransferResult, SalePriceInput)

MAX_AGE = timedelta(hours=24)
MAX_BYTES = 2*1024*1024
SEASON = "2026/27"
DECAY = .85
BENCH_WEIGHTS = (.30,.10,.03)
BENCH_GK = .03
VICE_WEIGHT = .05
FT_VALUE = 1.5


def configured_provider():
    url = os.getenv("HEXFPL_PRIVATE_API_URL","").strip()
    token = os.getenv("HEXFPL_PRIVATE_API_TOKEN","").strip()
    if not url and not token:
        return None
    if not url or not token or len(token)>4096 or any(ord(c)<33 or ord(c)>126 for c in token):
        raise ValueError("Incomplete or invalid HexFPL private API configuration")
    try:
        p = urlsplit(url)
        valid = (p.hostname and not p.username and not p.password and not p.query and not p.fragment
                 and (p.scheme=="https" or (p.scheme=="http" and p.hostname in ("localhost","127.0.0.1","::1")))
                 and p.port != 0 and not any(ord(c)<33 for c in url))
    except ValueError:
        valid = False
    if not valid:
        raise ValueError("Private API must be HTTPS or loopback HTTP; no embedded credentials, query or fragment")
    return PrivateProvider(url.rstrip("/"), token)


def parse_snapshot(payload, weeks, catalog, now):
    if (not isinstance(payload,dict) or type(payload.get("schema_version")) is not int
            or payload["schema_version"]!=1 or payload.get("season")!=SEASON
            or payload.get("gameweeks")!=weeks):
        raise ValueError("Private projection schema, season or gameweeks mismatch")
    generated = timestamp(payload.get("generated_at_utc"))
    if generated is None or generated>now or now-generated>MAX_AGE:
        raise ValueError("Private projection snapshot is missing a fresh generation time")
    rows = payload.get("players")
    if not isinstance(rows,list) or not 1<=len(rows)<=3000:
        raise ValueError("Invalid private projection player coverage")
    result = {}
    seen = set()
    for r in rows:
        if not isinstance(r,dict):
            raise ValueError("Invalid private projection row")
        pid, values = r.get("player_id"),r.get("expected_points")
        if type(pid) is not int or pid<1 or pid in seen or not isinstance(values,list) or len(values)!=len(weeks):
            raise ValueError("Invalid or duplicate private projection player")
        seen.add(pid)
        scores = []
        for v in values:
            if v is None:
                scores.append(None)
            elif type(v) not in (int,float) or not math.isfinite(v) or not -20<=v<=100:
                raise ValueError("Invalid private projection score")
            else:
                scores.append(round(float(v),4))
        if pid in catalog:
            result[pid] = scores
    if not any(v is not None for scores in result.values() for v in scores):
        raise ValueError("No matching private projections")
    return {"generated_at_utc":generated.isoformat(),"gameweeks":weeks,"scores":result}


class PrivateProvider:
    def __init__(self,url,token,transport=None):
        self._url,self._token,self._transport = url,token,transport
        self._lock = RLock()
        self._cache = {}

    def fetch(self,data,horizon=1,now=None):
        if type(horizon) is not int or not 1<=horizon<=5:
            raise ValueError("horizon must be 1–5")
        now=now or datetime.now(timezone.utc)
        weeks=_events(data,now)[:horizon]
        if len(weeks)!=horizon:
            raise ValueError("Requested future gameweeks unavailable")
        key=tuple(weeks)
        with self._lock:
            cached=self._cache.get(key)
            if cached and monotonic()-cached[0]<60:
                payload=cached[1]
            else:
                try:
                    with httpx.Client(timeout=httpx.Timeout(5.0),follow_redirects=False,trust_env=False,
                                      transport=self._transport) as c:
                        with c.stream("GET",self._url+"/v1/predictions",
                                      params={"start_gameweek":weeks[0],"horizon":horizon},
                                      headers={"Authorization":"Bearer "+self._token,"Accept":"application/json"}) as response:
                            if response.status_code!=200:
                                raise ValueError("Provider unavailable")
                            body=bytearray()
                            for chunk in response.iter_bytes():
                                body.extend(chunk)
                                if len(body)>MAX_BYTES:
                                    raise ValueError("Provider response too large")
                            payload=json.loads(body)
                except (httpx.HTTPError,ValueError,RecursionError) as exc:
                    raise RuntimeError("HexFPL private projections unavailable; no public fallback applied") from None
                # Validate before caching. Never cache transport or validation errors.
                parse_snapshot(payload,weeks,_catalog(data),now)
                if len(self._cache)>=8:
                    self._cache.clear()
                self._cache[key]=(monotonic(),payload)
        return parse_snapshot(payload,weeks,_catalog(data),now)


def _meta(snapshot):
    return {"source":"HexFPL private projections","season":SEASON,
            "generated_at_utc":snapshot["generated_at_utc"],"gameweeks":snapshot["gameweeks"],
            "warnings":["Private provider predictions, not observed points or guarantees. Method and upstream data are not disclosed.",
                        "Missing predictions remain unknown; never substitute or repeat ep_next."]}


def _ids(catalog,ids):
    if not 1<=len(ids)<=100 or any(type(i) is not int or i not in catalog for i in ids) or len(set(ids))!=len(ids):
        raise ValueError("Supply 1–100 distinct known FPL player IDs")


def projections(data,snapshot,player_ids=None,limit=30):
    catalog=_catalog(data)
    if type(limit) is not int or not 1<=limit<=100:
        raise ValueError("limit must be 1–100")
    if player_ids is not None:
        _ids(catalog,player_ids)
    ids=player_ids if player_ids is not None else list(snapshot["scores"])
    rows=[]
    for i in ids:
        values=snapshot["scores"].get(i,[None]*len(snapshot["gameweeks"]))
        rows.append({"player_id":i,"name":catalog[i].get("web_name"),"status":catalog[i].get("status"),
                     "expected_points":values,"total_expected_points":round(sum(values),4) if None not in values else None})
    rows.sort(key=lambda r:(r["total_expected_points"] is None,-(r["total_expected_points"] or 0),r["player_id"]))
    return {**_meta(snapshot),"players":rows[:limit],"players_considered":len(rows),"truncated":len(rows)>limit}


def _resolve(client,entry_id,squad):
    if entry_id is None and squad is None:
        raise ValueError("Provide entry_id or squad")
    source="caller_supplied"
    if squad is None:
        data,ctx=context(client,entry_id)
        team=ctx["last_permanent_team"]
        if team is None:
            raise ValueError("No published permanent team; supply squad explicitly")
        squad=[p["player_id"] for p in team["picks"]]
        source="last_published_permanent_squad"
    else:
        data=client.bootstrap()
    _squad(_catalog(data),squad)
    return data,squad,source


def captain(data,snapshot,player_ids):
    catalog=_catalog(data)
    _ids(catalog,player_ids)
    rows=projections(data,snapshot,player_ids,100)["players"]
    for row in rows:
        row["rank_eligible"]=(row["expected_points"][0] is not None and row["status"]=="a")
    rows.sort(key=lambda r:(not r["rank_eligible"],-(r["expected_points"][0] or 0),r["player_id"]))
    eligible=[r for r in rows if r["rank_eligible"]]
    return {**_meta(snapshot),"candidates":rows,"captain_id":eligible[0]["player_id"] if eligible else None,
            "vice_captain_id":eligible[1]["player_id"] if len(eligible)>1 else None}


def _weekly(catalog,ids,snapshot,index):
    values=snapshot["scores"]
    if any(i not in values or values[i][index] is None for i in ids):
        return None
    score={i:round(values[i][index]*10000) for i in ids}
    row=_lineup(catalog,ids,score)
    # Captain/vice must be available; don't claim injured players are safe.
    eligible=sorted((i for i in row["starting_ids"] if catalog[i].get("status")=="a"),
                    key=lambda i:(-score[i],i))
    if len(eligible)<2:
        return None
    cap,vice=eligible[:2]
    base=sum(score[i] for i in row["starting_ids"])/10000
    row.update(captain_id=cap,vice_captain_id=vice,objective_points=round(base+score[cap]/10000,4))
    # Heuristic utility, not expected actual autosub points.
    bench=[i for i in row["bench_order"] if catalog[i]["element_type"]!=1]
    keeper=next(i for i in row["bench_order"] if catalog[i]["element_type"]==1)
    utility=row["objective_points"]+VICE_WEIGHT*score[vice]/10000+BENCH_GK*score[keeper]/10000
    utility+=sum(w*score[i]/10000 for w,i in zip(BENCH_WEIGHTS,bench))
    return {"gameweek":snapshot["gameweeks"][index],"lineup":row,"weighted_utility":round(utility,6)}


def _run(catalog,ids,snapshot):
    rows=[_weekly(catalog,ids,snapshot,j) for j in range(len(snapshot["gameweeks"]))]
    if any(r is None for r in rows):
        return None
    return rows,sum(r["weighted_utility"]*DECAY**j for j,r in enumerate(rows))


def lineups(data,squad,source,snapshot):
    catalog=_catalog(data)
    ids=_squad(catalog,squad)
    rows=[_weekly(catalog,ids,snapshot,j) for j in range(len(snapshot["gameweeks"]))]
    return {**_meta(snapshot),"squad_source":source,"weeks":rows,
            "missing_gameweeks":[gw for gw,row in zip(snapshot["gameweeks"],rows) if row is None],
            "decision_note":"Legal score-ranked XI; captain/vice available only. Utility includes heuristic bench and vice weights; not actual expected autosub points."}


def transfers(data,squad,source,snapshot,bank_m=None,selling_prices=None,free_transfers=None,
              transfers_already_made=None,max_moves=2,limit=7):
    catalog=_catalog(data)
    ids=_squad(catalog,squad)
    if type(max_moves) is not int or not 1<=max_moves<=2 or type(limit) is not int or not 1<=limit<=20:
        raise ValueError("max_moves 1–2 and limit 1–20")
    if free_transfers is not None and (type(free_transfers) is not int or not 0<=free_transfers<=5):
        raise ValueError("Remaining free transfers must be 0–5 or unknown")
    if transfers_already_made is not None and (type(transfers_already_made) is not int or not 0<=transfers_already_made<=20):
        raise ValueError("Confirmed transfers must be 0–20 or unknown")
    bank=_money(bank_m)
    sales={}
    for r in selling_prices or []:
        i=r["player_id"]
        if i not in ids or i in sales:
            raise ValueError("Invalid selling price player")
        sale=_money(r["selling_price_m"])
        if sale is not None and type(catalog[i].get("now_cost")) is int and sale>catalog[i]["now_cost"]:
            raise ValueError("Sale price above current list price")
        sales[i]=sale
    output={**_meta(snapshot),"squad_source":source,"baseline_utility":None,"plans":[],
            "candidates_evaluated":0,"missing_squad_player_ids":[],
            "decision_note":"Bounded one/two transfer search; legal XI plus captain and weighted bench/vice, 0.85 weekly discount, 1.5 utility cost per spent free transfer. Hold is baseline. No price inference or account writes."}
    missing=[i for i in sorted(ids) if i not in snapshot["scores"] or None in snapshot["scores"][i]]
    output["missing_squad_player_ids"]=missing
    base=_run(catalog,ids,snapshot)
    if base is None:
        output["warnings"].append("Incomplete squad predictions or fewer than two available captain options; no recommendation.")
        return output
    output["baseline_utility"]=round(base[1],4)
    # Similar to bot: top scorers by position/price band, cheap downgrade seeds.
    bands=defaultdict(list)
    for i,values in snapshot["scores"].items():
        p=catalog[i]
        if i not in ids and None not in values and p.get("status")=="a" and type(p.get("now_cost")) is int and p.get("element_type") in QUOTAS:
            bands[(p["element_type"],p["now_cost"]//5)].append(i)
    val=lambda i:sum(v*DECAY**j for j,v in enumerate(snapshot["scores"][i]))
    bypos=defaultdict(set)
    for (pos,_),pool in bands.items():
        bypos[pos].update(sorted(pool,key=lambda i:(-val(i),i))[:3])
    # Cap search work: 8 best, 4 cheapest per position after band pruning.
    for pos,pool in bypos.items():
        bypos[pos]=set(sorted(pool,key=lambda i:(-val(i),i))[:8]+
                       sorted(pool,key=lambda i:(catalog[i]["now_cost"],-val(i),i))[:4])
    swaps=[(o,i) for o in sorted(ids) for i in sorted(bypos[catalog[o]["element_type"]])]
    seen=set()
    plans=[]
    for n in range(1,max_moves+1):
        if transfers_already_made is not None and transfers_already_made+n>20:
            continue
        for moves in combinations(swaps,n):
            outs,ins={o for o,i in moves},{i for o,i in moves}
            if len(outs)!=n or len(ins)!=n:
                continue
            key=(tuple(sorted(outs)),tuple(sorted(ins)))
            if key in seen:
                continue
            seen.add(key)
            after_ids=ids-outs|ins
            if not _legal(catalog,after_ids):
                continue
            cost=sum(catalog[i]["now_cost"] for i in ins)
            proceeds=sum(sales[o] for o in outs) if all(sales.get(o) is not None for o in outs) else None
            after=bank+proceeds-cost if bank is not None and proceeds is not None else None
            if after is not None and after<0:
                continue
            output["candidates_evaluated"]+=1
            run=_run(catalog,after_ids,snapshot)
            if run is None:
                continue
            gross=run[1]-base[1]
            hit=4*max(0,n-free_transfers) if free_transfers is not None else None
            ft_cost=FT_VALUE*min(n,free_transfers) if free_transfers is not None else None
            net=gross-hit-ft_cost if hit is not None else None
            if (net if net is not None else gross)<1:
                continue
            plans.append({"out_ids":list(key[0]),"in_ids":list(key[1]),"buy_cost_m":cost/10,
                          "bank_after_m":after/10 if after is not None else None,
                          "hit_points":hit,"free_transfer_opportunity_cost":ft_cost,
                          "gross_utility_gain":round(gross,4),"net_utility_gain":round(net,4) if net is not None else None,
                          "feasibility":"conditional_known_inputs" if after is not None and hit is not None
                          and transfers_already_made is not None and source=="caller_supplied" else "conditional_unknown",
                          "weeks":run[0]})
    plans.sort(key=lambda p:(-(p["net_utility_gain"] if p["net_utility_gain"] is not None else p["gross_utility_gain"]),
                             len(p["out_ids"]),p["out_ids"],p["in_ids"]))
    output["plans"]=plans[:limit]
    return output


def register_private_tools(mcp,client,annotations):
    """No registration when configuration is absent. Invalid config fails closed."""
    provider=configured_provider()
    if provider is None:
        return False

    @mcp.tool(annotations=annotations)
    def get_hexfpl_predictions(player_ids: list[int] | None = None, horizon: int = 1,
                               limit: int = 30) -> HexProjectionResult:
        """HexFPL private provider gameweek-by-gameweek expected points for 1–5 upcoming weeks. Prefer this over public ep_next when available. Model methodology is private, not independently validated. Null means missing. No ep_next fallback."""
        data=client.bootstrap()
        return projections(data,provider.fetch(data,horizon),player_ids,limit)

    @mcp.tool(annotations=annotations)
    def recommend_hexfpl_captain(player_ids: list[int] | None = None, entry_id: int | None = None) -> HexCaptainResult:
        """Recommend captain and vice using private next-week projections and public availability; explicit player IDs or last published permanent squad by Team ID. No ep_next fallback. Use analyze_captains for separate descriptive historical evidence."""
        if player_ids is None:
            data,player_ids,_=_resolve(client,entry_id,None)
        else:
            data=client.bootstrap()
        return captain(data,provider.fetch(data),player_ids)

    @mcp.tool(annotations=annotations)
    def recommend_hexfpl_lineup(entry_id: int | None = None, squad: list[int] | None = None,
                                horizon: int = 1) -> HexLineupResult:
        """Recommend legal XI, captain, vice and bench for 1–5 upcoming weeks using only HexFPL private projections. Team ID uses last published permanent squad, not editable account. Missing forecasts yield unknown lineup."""
        data,squad,source=_resolve(client,entry_id,squad)
        return lineups(data,squad,source,provider.fetch(data,horizon))

    @mcp.tool(annotations=annotations)
    def recommend_hexfpl_transfers(entry_id: int | None = None, squad: list[int] | None = None,
                                   horizon: int = 5, bank_m: float | None = None,
                                   selling_prices: list[SalePriceInput] | None = None,
                                   free_transfers: int | None = None, transfers_already_made: int | None = None,
                                   max_moves: int = 2, limit: int = 7) -> HexTransferResult:
        """Recommend one/two normal transfers across 1–5 weeks using private forecasts, discounted squad utility, bench and vice weights, hits and FT opportunity cost. No invented sale prices or ep_next fallback. Unknown finances/FT remain conditional. No account writes."""
        data,squad,source=_resolve(client,entry_id,squad)
        return transfers(data,squad,source,provider.fetch(data,horizon),bank_m,selling_prices,
                         free_transfers,transfers_already_made,max_moves,limit)
    return True
