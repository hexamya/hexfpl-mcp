"""Optional operator-provisioned, aggregate-only live snapshots.

The public tool arguments never select a path or remote URL. The operator must
obtain appropriate data rights and publish complete, atomic JSON snapshots in
a dedicated read-only directory. This is a reader, not a third-party scraper.
"""
import json
import os
import stat
from datetime import datetime, timezone, timedelta
from pathlib import Path
from typing import Literal

from .performance import timestamp
from .live_intelligence import _picks, _catalog, _int, _live_rows

Cohort = Literal["overall", "top10k", "elite", "hex"]
COHORTS = Cohort.__args__
SEASON = "2026/27"
MAX_BYTES = 2*1024*1024
MAX_AGE = timedelta(minutes=15)


def read_snapshot(gameweek, kind):
    """Fixed names only, bounded regular file read; unavailable on invalid data."""
    if type(gameweek) is not int or not 1<=gameweek<=38 or kind not in (*COHORTS,"ranks"):
        raise ValueError("Invalid snapshot selector")
    root = os.getenv("HEXFPL_LIVE_SNAPSHOT_DIR")
    if not root or not Path(root).is_absolute():
        return None
    path = Path(root)/f"gw-{gameweek:02d}-{kind}.json"
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os,"O_NOFOLLOW",0) | getattr(os,"O_NONBLOCK",0))
        with os.fdopen(fd,"rb") as f:
            info = os.fstat(f.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_size>MAX_BYTES:
                return None
            raw = f.read(MAX_BYTES+1)
        if len(raw)>MAX_BYTES:
            return None
        payload = json.loads(raw)
    except (OSError,ValueError,RecursionError):
        return None
    if not isinstance(payload,dict) or payload.get("season")!=SEASON or payload.get("gameweek")!=gameweek:
        return None
    return payload


def _fresh(payload,now):
    generated = timestamp(payload.get("generated_at_utc"))
    return generated if generated is not None and generated<=now and now-generated<=MAX_AGE else None


def aggregate_ownership(data,gw,cohort,player_ids=None,limit=30,now=None,*,internal_full=False):
    """Read counts (not entry identities) from an explicitly labeled cohort."""
    if cohort not in COHORTS:
        raise ValueError("Invalid cohort")
    if type(limit) is not int or not 1<=limit<=100:
        raise ValueError("limit must be 1–100")
    now = now or datetime.now(timezone.utc)
    catalog = _catalog(data)
    if player_ids is not None and (not 1<=len(player_ids)<=100 or any(type(i) is not int or i not in catalog for i in player_ids) or len(set(player_ids))!=len(player_ids)):
        raise ValueError("Supply 1–100 distinct known player IDs")
    result={"gameweek":gw,"sample_entry_ids":[],"sample_size":0,"cohort":cohort,
            "population_count":None,"data_status":"unavailable","snapshot_generated_at_utc":None,
            "source":"operator_supplied_aggregate","basis":"reported_scoring_multipliers",
            "players":[],"truncated":False,"analyzed_at_utc":now.isoformat(),
            "warnings":["Operator-provisioned aggregate data, not independently verified by MCP.",
                        "No sample identities are stored or returned. Missing or stale snapshots are unavailable.",
                        "EO uses reported scoring multipliers and may exceed 100%."]}

    def unavailable():
        result["warnings"].append("No fresh, valid complete cohort snapshot is configured for this gameweek.")
        return result

    payload=read_snapshot(gw,cohort)
    if payload is None or payload.get("cohort")!=cohort or payload.get("basis")!="reported_scoring_multipliers":
        return unavailable()
    generated=_fresh(payload,now)
    if generated is None:
        return unavailable()
    n=_int(payload.get("population_count"),1,100_000_000)
    rows=payload.get("players")
    if n is None or not isinstance(rows,list) or not 1<=len(rows)<=3000:
        return unavailable()
    counts={}
    for row in rows:
        if not isinstance(row,dict):
            return unavailable()
        i=_int(row.get("player_id"),1)
        owned=_int(row.get("owned"),0,n)
        zero=_int(row.get("zero_multiplier"),0,n)
        mult=_int(row.get("multiplier_sum"),0,3*n)
        cap=_int(row.get("captain_multiplier"),0,n)
        if i is None or i not in catalog or i in counts or None in (owned,zero,mult,cap):
            return unavailable()
        if zero>owned or cap>owned-zero or not owned-zero+cap<=mult<=owned-zero+2*cap:
            return unavailable()
        counts[i]=(owned,zero,mult,cap)
    # Complete ownership coverage is required before absent players may be zero.
    if sum(c[0] for c in counts.values())!=15*n or sum(c[3] for c in counts.values())>n:
        return unavailable()
    if sum(c[0]-c[1] for c in counts.values())>15*n:
        return unavailable()
    ids=player_ids if player_ids is not None else (catalog.keys() if internal_full else counts.keys())
    output=[]
    for i in ids:
        owned,zero,mult,cap=counts.get(i,(0,0,0,0))
        output.append({"player_id":i,"name":catalog[i].get("web_name"),
                       "ownership_pct":round(100*owned/n,4),"effective_ownership_pct":round(100*mult/n,4),
                       "captain_multiplier_pct":round(100*cap/n,4),"zero_multiplier_pct":round(100*zero/n,4)})
    output.sort(key=lambda r:(-r["effective_ownership_pct"],r["player_id"]))
    result.update(data_status="available",population_count=n,snapshot_generated_at_utc=generated.isoformat(),
                  players=output if internal_full else output[:limit],truncated=not internal_full and len(output)>limit)
    return result


def aggregate_risk(entry_id,data,event,payload,ownership,live,limit=30,now=None):
    if type(limit) is not int or not 1<=limit<=100:
        raise ValueError("limit must be 1–100")
    now=now or datetime.now(timezone.utc)
    result={"entry_id":entry_id,"gameweek":event["id"],"sample_entry_ids":[],"sample_size":0,
            "cohort":ownership["cohort"],"population_count":ownership["population_count"],
            "data_status":ownership["data_status"],"source":ownership["source"],
            "snapshot_generated_at_utc":ownership["snapshot_generated_at_utc"],
            "players":[],"truncated":False,"analyzed_at_utc":now.isoformat(),
            "warnings":ownership["warnings"]+["Relative point exposure is not a rank movement prediction.",
                         "Snapshot and target manager may have different update times."]}
    if ownership["data_status"]!="available":
        return result
    picks,_,_,_=_picks(payload,event["id"],_catalog(data))
    own={p["element"]:p["multiplier"] for p in picks}
    live_rows=_live_rows(live)
    rows=[]
    for row in ownership["players"]:
        i=row["player_id"]
        mult=own.get(i,0)
        factor=round(mult-row["effective_ownership_pct"]/100,6)
        pts=_int(((live_rows.get(i) or {}).get("stats") or {}).get("total_points"))
        rows.append({"player_id":i,"name":row["name"],"manager_multiplier":mult,
                     "sample_eo_pct":row["effective_ownership_pct"],"relative_points_per_player_point":factor,
                     "observed_player_points":pts,"relative_observed_points":round(factor*pts,6) if pts is not None else None})
    rows.sort(key=lambda r:(-abs(r["relative_points_per_player_point"]),r["player_id"]))
    result.update(players=rows[:limit],truncated=len(rows)>limit)
    return result


def configured_histogram(gameweek):
    """Only return allowlisted rank fields, no unknown metadata."""
    payload=read_snapshot(gameweek,"ranks")
    if payload is None:
        return None
    return {k:payload.get(k) for k in ("gameweek","generated_at_utc","basis","counts")}
