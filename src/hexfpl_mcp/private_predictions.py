"""Optional data-only client for a private HexFPL projection provider.

Only the wire contract and data consumer are public.
No upstream implementation, credential, or provider address is included.
"""
import json
import math
import os
from datetime import datetime, timezone, timedelta
from threading import RLock
from functools import lru_cache
from time import monotonic
from urllib.parse import urlsplit
from typing import Literal

import httpx

from .manager_intelligence import _events, _catalog
from .analytics import Position
from .performance import timestamp
from .schemas import HexProjectionResult
from .request_budget import remaining, count

MAX_AGE = timedelta(hours=24)
MAX_BYTES = 2*1024*1024
SEASON = "2026/27"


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
    return _shared_provider(url.rstrip("/"), token)


@lru_cache(maxsize=1)
def _shared_provider(url, token):
    # Share the bounded snapshot cache across standalone and workflow tools.
    return PrivateProvider(url, token)


def parse_snapshot(payload, weeks, catalog, now):
    if (not isinstance(payload,dict) or type(payload.get("schema_version")) is not int
            or payload["schema_version"]!=1 or payload.get("season")!=SEASON
            or payload.get("gameweeks")!=weeks):
        raise ValueError("Private projection schema, season or gameweeks mismatch")
    times = {}
    for key in ("generated_at_utc", "fetched_at_utc", "recorded_at_utc"):
        value = payload.get(key)
        parsed = timestamp(value) if value is not None else None
        if value is not None and parsed is None:
            raise ValueError("Private projection snapshot has an invalid timestamp")
        times[key] = parsed
    known = [value for value in times.values() if value is not None]
    if not known or known != sorted(known) or known[-1] > now or now - known[0] > MAX_AGE:
        raise ValueError("Private projection snapshot is missing a valid, fresh timestamp")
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
    return {**{key: value.isoformat() if value is not None else None for key, value in times.items()},
            "gameweeks": weeks, "scores": result}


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
        if not self._lock.acquire(timeout=remaining(5)):
            raise RuntimeError("Private forecast wait budget exhausted")
        try:
            cached=self._cache.get(key)
            if cached and monotonic()-cached[0]<60:
                payload=cached[1]
                count("cache_hits")
            else:
                try:
                    count("upstream")
                    deadline = monotonic()+remaining(8)
                    with httpx.Client(timeout=httpx.Timeout(remaining(5)),follow_redirects=False,trust_env=False,
                                      transport=self._transport) as c:
                        with c.stream("GET",self._url+"/v1/predictions",
                                      params={"start_gameweek":weeks[0],"horizon":horizon},
                                      headers={"Authorization":"Bearer "+self._token,"Accept":"application/json"}) as response:
                            if response.status_code!=200:
                                raise ValueError("Provider unavailable")
                            body=bytearray()
                            for chunk in response.iter_bytes():
                                remaining(8)
                                if monotonic() >= deadline:
                                    raise RuntimeError("Private forecast request budget exhausted")
                                body.extend(chunk)
                                if len(body)>MAX_BYTES:
                                    raise ValueError("Provider response too large")
                            payload=json.loads(body)
                except (httpx.HTTPError,ValueError,RuntimeError,RecursionError):
                    count("upstream_errors")
                    raise RuntimeError("HexFPL private projections unavailable; no public fallback applied") from None
                # Validate before caching. Never cache transport or validation errors.
                parse_snapshot(payload,weeks,_catalog(data),now)
                if len(self._cache)>=8:
                    self._cache.clear()
                self._cache[key]=(monotonic(),payload)
        finally:
            self._lock.release()
        return parse_snapshot(payload,weeks,_catalog(data),now)


def _meta(snapshot):
    return {"source":"HexFPL private projections","season":SEASON,
            "generated_at_utc":snapshot["generated_at_utc"],"fetched_at_utc":snapshot["fetched_at_utc"],
            "recorded_at_utc":snapshot["recorded_at_utc"],
            "gameweeks":snapshot["gameweeks"],
            "warnings":["Private provider predictions, not observed points or guarantees. Method and upstream data are not disclosed.",
                        *(["Source generation time is unknown. A recent observation does not establish when the forecast was generated."]
                          if snapshot["generated_at_utc"] is None else []),
                        "Missing predictions remain unknown; never substitute or repeat ep_next."]}


def _ids(catalog,ids):
    if not 1<=len(ids)<=100 or any(type(i) is not int or i not in catalog for i in ids) or len(set(ids))!=len(ids):
        raise ValueError("Supply 1–100 distinct known FPL player IDs")


def projections(data,snapshot,player_ids=None,limit=100,offset=0,position=None,sort_by="player_id"):
    catalog=_catalog(data)
    if type(limit) is not int or not 1<=limit<=100:
        raise ValueError("limit must be 1–100")
    if player_ids is not None:
        _ids(catalog,player_ids)
    if type(offset) is not int or not 0<=offset<=3000:
        raise ValueError("offset must be 0–3000")
    if position not in (None,"GKP","DEF","MID","FWD") or sort_by not in ("player_id","total_expected_points"):
        raise ValueError("Invalid projection filter or sort order")
    ids=player_ids if player_ids is not None else list(catalog)
    if position is not None:
        ids=[i for i in ids if catalog[i].get("element_type")==("GKP","DEF","MID","FWD").index(position)+1]
    rows=[]
    for i in ids:
        values=snapshot["scores"].get(i,[None]*len(snapshot["gameweeks"]))
        rows.append({"player_id":i,"name":catalog[i].get("web_name"),"status":catalog[i].get("status"),
                     "expected_points":values,"total_expected_points":round(sum(values),4) if None not in values else None,
                     "position":("GKP","DEF","MID","FWD")[catalog[i]["element_type"]-1] if catalog[i].get("element_type") in (1,2,3,4) else None,
                     "price_m":catalog[i]["now_cost"]/10 if type(catalog[i].get("now_cost")) is int else None,
                     "club_id":catalog[i].get("team") if type(catalog[i].get("team")) is int else None})
    if sort_by=="total_expected_points":
        rows.sort(key=lambda r:(r["total_expected_points"] is None,-(r["total_expected_points"] or 0),r["player_id"]))
    else:
        rows.sort(key=lambda r:r["player_id"])
    page=rows[offset:offset+limit]
    return {**_meta(snapshot),"players":page,"players_considered":len(rows),
            "complete_player_count":sum(r["total_expected_points"] is not None for r in rows),
            "offset":offset,"next_offset":offset+limit if offset+limit<len(rows) else None,
            "truncated":offset+limit<len(rows),"sort_by":sort_by}



def register_private_tools(mcp,client,annotations):
    """Only data retrieval is conditional. Public solvers are independent."""
    provider=configured_provider()
    if provider is None:
        return False

    @mcp.tool(annotations=annotations)
    def get_hexfpl_predictions(player_ids: list[int] | None = None, horizon: int = 1,
                               limit: int = 100, offset: int = 0, position: Position | None = None,
                               sort_by: Literal["player_id","total_expected_points"] = "player_id") -> HexProjectionResult:
        """Retrieve HexFPL private expected-point data for 1–5 upcoming gameweeks. No recommendation or automatic player selection. Default ID order; optionally sort by full-horizon xP. Page with next_offset; filter by position or up to 100 explicit player IDs. Missing predictions remain null, including absent catalog players. Private methodology is not disclosed or independently validated. Use explicit scores with the public optimization tools, and consider other evidence for strategy."""
        data=client.bootstrap()
        return projections(data,provider.fetch(data,horizon),player_ids,limit,offset,position,sort_by)
    return True
