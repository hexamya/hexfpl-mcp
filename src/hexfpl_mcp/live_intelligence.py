"""Live FPL scoring and explicit population-snapshot analytics.

Do not infer a global ownership distribution from season selection percentages.
Public entry and live endpoints can update independently; report their values
separately. No third-party data, credentials, or account writes.
"""
from collections import Counter
from datetime import datetime, timezone, timedelta
from itertools import combinations, permutations

from .manager import validate_entry, validate_gameweek
from .performance import timestamp
from .manager_intelligence import QUOTAS, FORMS

CHIPS = {None, "wildcard", "freehit", "bboost", "3xc"}


def _int(value, minimum=None, maximum=None):
    if type(value) is not int or (minimum is not None and value < minimum) or (
            maximum is not None and value > maximum):
        return None
    return value


def _now(now=None):
    return now or datetime.now(timezone.utc)


def resolve_event(data, gameweek=None, now=None):
    now = _now(now)
    events = data.get("events")
    if not isinstance(events, list):
        raise ValueError("Gameweek schedule unavailable")
    if gameweek is None:
        current = [e for e in events if e.get("is_current") is True]
        if len(current) != 1:
            raise ValueError("Current gameweek unknown; supply gameweek")
        gameweek = current[0].get("id")
    validate_gameweek(gameweek)
    matches = [e for e in events if e.get("id") == gameweek]
    if len(matches) != 1:
        raise ValueError("Gameweek unavailable")
    event = matches[0]
    deadline = timestamp(event.get("deadline_time"))
    if deadline is None or deadline > now:
        raise ValueError("Gameweek picks not yet public")
    return event


def _catalog(data):
    return {p["id"]: p for p in data["elements"]}


def _picks(payload, gameweek, catalog):
    history = payload.get("entry_history")
    if not isinstance(history, dict) or history.get("event") != gameweek:
        raise ValueError("Picks response missing or mismatched gameweek")
    picks = payload.get("picks")
    if not isinstance(picks, list) or len(picks) != 15:
        raise ValueError("Complete 15-player public squad required")
    if any(not isinstance(p, dict) or _int(p.get("element"), 1) is None or
           p["element"] not in catalog or _int(p.get("position"), 1, 15) is None or
           type(p.get("is_captain")) is not bool or type(p.get("is_vice_captain")) is not bool or
           _int(p.get("multiplier"), 0, 3) is None for p in picks):
        raise ValueError("Malformed picks or unknown player")
    if len({p["element"] for p in picks}) != 15 or {p["position"] for p in picks} != set(range(1,16)):
        raise ValueError("Duplicate or incomplete picks")
    picks = sorted(picks, key=lambda p:p["position"])
    chip = payload.get("active_chip")
    if chip not in CHIPS:
        raise ValueError("Unknown chip")
    if Counter(catalog[p["element"]]["element_type"] for p in picks) != QUOTAS:
        raise ValueError("Unsupported squad position quotas")
    # Flags can be updated by FPL after autosubs. Do not silently interpret
    # a post-substitution flag as the original deadline captain.
    captains = [p["element"] for p in picks if p["is_captain"]]
    vices = [p["element"] for p in picks if p["is_vice_captain"]]
    if len(captains) != 1 or len(vices) != 1 or captains == vices:
        raise ValueError("Captain/vice flags unavailable")
    return picks, chip, captains[0], vices[0]


def _live_rows(live):
    elements = live.get("elements")
    if not isinstance(elements, list):
        raise ValueError("Live player data unavailable")
    result = {}
    for p in elements:
        if not isinstance(p, dict) or _int(p.get("id"),1) is None or p["id"] in result:
            raise ValueError("Malformed or duplicate live player")
        result[p["id"]] = p
    return result


def _fixture_rows(fixtures, gw):
    if not isinstance(fixtures, list):
        raise ValueError("Fixture schedule unavailable")
    result = {}
    for f in fixtures:
        if f.get("event") != gw:
            continue
        if _int(f.get("id"),1) is None or f["id"] in result:
            raise ValueError("Malformed or duplicate fixture")
        result[f["id"]] = f
    return result


def _finished(f):
    return f.get("finished") is True or f.get("finished_provisional") is True


def _status(p, row, fixtures, event):
    """Only assert nonappearance with positive evidence that no fixtures remain."""
    if row is None or not isinstance(row.get("stats"), dict):
        return "unknown"
    s = row["stats"]
    minutes = _int(s.get("minutes"), 0)
    if minutes is None:
        return "unknown"
    if minutes > 0:
        return "appeared"
    # Card/other points at zero minutes are ambiguous. Leave official processing alone.
    if _int(s.get("total_points")) != 0:
        return "unknown"
    if event.get("finished") is True or (fixtures and all(_finished(f) for f in fixtures.values())):
        return "missed"
    # A player can transfer clubs. Require the explain fixture list to agree
    # exactly with current club schedule before projecting a completed blank.
    club = p.get("team")
    scheduled = {i for i,f in fixtures.items() if club in (f.get("team_h"),f.get("team_a"))}
    explain = row.get("explain")
    if not scheduled or not isinstance(explain,list) or any(
            not isinstance(r,dict) or _int(r.get("fixture"),1) is None for r in explain):
        return "pending"
    explained = {r["fixture"] for r in explain}
    if explained == scheduled and all(_finished(fixtures[i]) for i in scheduled):
        return "missed"
    return "pending"


def _legal_xi(ids, catalog):
    c = Counter(catalog[i]["element_type"] for i in ids)
    return tuple(c[i] for i in range(1,5)) in FORMS


def _project(picks, chip, captain, vice, statuses, catalog):
    """Choose maximum legal replacements, then highest bench priorities.
    Pending players are treated as potentially playing; this is conditional.
    """
    starters = [p["element"] for p in picks[:11]]
    bench = [p["element"] for p in picks[11:]]
    if not _legal_xi(starters,catalog) or captain not in starters or vice not in starters:
        raise ValueError("Invalid reported starting order")
    if chip == "bboost":
        chosen, subs = starters+bench, []
    else:
        missed = [i for i in starters if statuses[i] == "missed"]
        eligible = [i for i in bench if statuses[i] in ("appeared","pending")]
        chosen, subs = starters, []
        # At most four bench players; find a legal final formation and respect
        # goalkeeper-only swaps. No greedy substitution that breaks formation.
        found = False
        for n in range(min(len(missed),len(eligible)),0,-1):
            for incoming in combinations(eligible,n):
                for outgoing in permutations(missed,n):
                    if any((catalog[o]["element_type"]==1) != (catalog[i]["element_type"]==1)
                           for o,i in zip(outgoing,incoming)):
                        continue
                    trial = [i for i in starters if i not in outgoing]+list(incoming)
                    if _legal_xi(trial,catalog):
                        chosen, subs = trial,[{"element_out":o,"element_in":i}
                                              for o,i in zip(outgoing,incoming)]
                        found = True
                        break
                if found:
                    break
            if found:
                break
    multipliers = {p["element"]:int(p["element"] in chosen and statuses[p["element"]]!="missed") for p in picks}
    armband = captain if statuses[captain] != "missed" else vice if statuses[vice] != "missed" else None
    if armband is not None and multipliers[armband] > 0:
        multipliers[armband] = 3 if chip=="3xc" else 2
    return multipliers,subs,armband


def _sum_points(points, multipliers):
    if any(points[i] is None for i,m in multipliers.items() if m):
        return None
    return sum(points[i]*m for i,m in multipliers.items() if m)


def _net(gross, hits):
    return gross-hits if gross is not None and hits is not None else None


def live_team(entry_id, data, event, payload, live, fixtures, now=None):
    validate_entry(entry_id)
    now = _now(now)
    gw = event["id"]
    catalog = _catalog(data)
    picks,chip,captain,vice = _picks(payload,gw,catalog)
    player_rows = _live_rows(live)
    fixture_rows = _fixture_rows(fixtures,gw)
    reported = {p["element"]:p["multiplier"] for p in picks}
    statuses = {i:_status(catalog[i],player_rows.get(i),fixture_rows,event) for i in reported}
    stats = {i:(player_rows.get(i) or {}).get("stats") or {} for i in reported}
    points = {i:_int(s.get("total_points")) for i,s in stats.items()}
    snapshot = payload["entry_history"]
    hits = _int(snapshot.get("event_transfers_cost"),0)
    official_subs = payload.get("automatic_subs")
    processed = event.get("finished") is True and event.get("data_checked") is True
    # Nonempty official subs indicate that the provider may already have changed
    # pick multipliers/flags. Never apply the substitution twice.
    if processed or (isinstance(official_subs,list) and official_subs):
        projected,subs,armband = reported.copy(),[],next((i for i,m in reported.items() if m>1),None)
        basis = "provider_multipliers"
    elif any(status=="unknown" for status in statuses.values()) or not isinstance(official_subs,list):
        projected,subs,armband = None,[],None
        basis = "unavailable"
    else:
        projected,subs,armband = _project(picks,chip,captain,vice,statuses,catalog)
        basis = "conditional_autosubs"
    gross = _sum_points(points,reported)
    projected_gross = _sum_points(points,projected) if projected is not None else None
    rows = [{"player_id":i,"name":catalog[i].get("web_name"),"position":p["position"],
             "appearance_status":statuses[i],"points":points[i],"minutes":_int(stats[i].get("minutes"),0),
             "bonus":_int(stats[i].get("bonus"),0),"reported_multiplier":reported[i],
             "projected_multiplier":projected[i] if projected is not None else None}
            for p in picks for i in [p["element"]]]
    return {"entry_id":entry_id,"gameweek":gw,"active_chip":chip,"players":rows,
            "reported_gameweek_points":_int(snapshot.get("points")),
            "reported_overall_points":_int(snapshot.get("total_points")),
            "reported_overall_rank":_int(snapshot.get("overall_rank"),1),
            "reported_multipliers_gross":gross,"reported_multipliers_net":_net(gross,hits),
            "projected_gross":projected_gross,"projected_net":_net(projected_gross,hits),
            "hit_points":hits,"projection_basis":basis,"projected_autosubs":subs,
            "projected_captain_id":armband,"official_subs_reported":isinstance(official_subs,list) and bool(official_subs),
            "fixtures_finished":sum(_finished(f) for f in fixture_rows.values()),
            "fixtures_count":len(fixture_rows),"final_checked":processed,
            "analyzed_at_utc":now.isoformat(),
            "warnings":["Player scores include provider-reported bonus; do not add bonus again.",
                        "Reported entry points and calculated live points may have different update times.",
                        "Conditional autosubs assume pending players may still appear; not a final prediction. Unknown appearances prevent projection.",
                        "This uses public locked picks, not editable account state."]}


def _sample_ids(entry_ids, maximum=4):
    if not 1<=len(entry_ids)<=maximum or any(type(i) is not int or i<1 for i in entry_ids) or len(set(entry_ids))!=len(entry_ids):
        raise ValueError(f"Supply 1–{maximum} distinct positive sample entry IDs")


def sample_ownership(data, gw, samples, player_ids=None, limit=30, now=None):
    """Exactly the supplied cohort, using reported scoring multipliers."""
    now = _now(now)
    catalog = _catalog(data)
    if type(limit) is not int or not 1<=limit<=100:
        raise ValueError("limit must be 1–100")
    if player_ids is not None and (not 1<=len(player_ids)<=100 or any(type(i) is not int or i not in catalog for i in player_ids) or len(set(player_ids))!=len(player_ids)):
        raise ValueError("Supply 1–100 distinct known player IDs")
    _sample_ids([entry for entry,_ in samples])
    owned, multiplier, captained, bench = Counter(),Counter(),Counter(),Counter()
    for entry,payload in samples:
        picks,_,_,_ = _picks(payload,gw,catalog)
        for p in picks:
            i = p["element"]
            owned[i]+=1
            multiplier[i]+=p["multiplier"]
            captained[i]+=p["multiplier"]>1
            bench[i]+=p["multiplier"]==0
    n=len(samples)
    ids=player_ids if player_ids is not None else list(owned)
    rows=[{"player_id":i,"name":catalog[i].get("web_name"),
           "ownership_pct":round(100*owned[i]/n,4),"effective_ownership_pct":round(100*multiplier[i]/n,4),
           "captain_multiplier_pct":round(100*captained[i]/n,4),"zero_multiplier_pct":round(100*bench[i]/n,4)}
          for i in ids]
    rows.sort(key=lambda r:(-r["effective_ownership_pct"],r["player_id"]))
    return {"gameweek":gw,"sample_entry_ids":[entry for entry,_ in samples],"sample_size":n,
            "cohort":None,"population_count":n,"data_status":"available","source":"public_selected_entries",
            "snapshot_generated_at_utc":None,
            "basis":"reported_scoring_multipliers","players":rows[:limit],"truncated":len(rows)>limit,
            "analyzed_at_utc":now.isoformat(),
            "warnings":["This is only the caller-selected sample, not global, Top 10K or elite EO.",
                        "EO is 100 × mean scoring multiplier; may exceed 100%. Uses reported multipliers, not projected autosubs.",
                        "Entries can update at different times. A zero multiplier includes non-scoring picks."]}


def sample_risk(entry_id,data,event,payload,samples,live,player_ids=None,limit=30,now=None):
    gw=event["id"]
    catalog=_catalog(data)
    picks,_,_,_=_picks(payload,gw,catalog)
    own={p["element"]:p["multiplier"] for p in picks}
    # Include owned players even if absent from the sample, and all sample picks.
    ids=set(own)
    for _,sample in samples:
        ps,_,_,_=_picks(sample,gw,catalog)
        ids.update(p["element"] for p in ps)
    if player_ids is not None:
        ids=player_ids
    eo=sample_ownership(data,gw,samples,sorted(ids),100,now)
    live_rows=_live_rows(live)
    rows=[]
    for row in eo["players"]:
        i=row["player_id"]
        mult=own.get(i,0)
        # Exact denominator; 3-way sample percentages can be repeating.
        factor=round(mult-sum(next((p["multiplier"] for p in sample["picks"] if p["element"]==i),0)
                                 for _,sample in samples)/len(samples),6)
        pts=_int(((live_rows.get(i) or {}).get("stats") or {}).get("total_points"))
        rows.append({"player_id":i,"name":row["name"],"manager_multiplier":mult,
                     "sample_eo_pct":row["effective_ownership_pct"],"relative_points_per_player_point":factor,
                     "observed_player_points":pts,"relative_observed_points":round(factor*pts,6) if pts is not None else None})
    if type(limit) is not int or not 1<=limit<=100:
        raise ValueError("limit must be 1–100")
    rows.sort(key=lambda r:(-abs(r["relative_points_per_player_point"]),r["player_id"]))
    return {"entry_id":entry_id,"gameweek":gw,"sample_entry_ids":eo["sample_entry_ids"],
            "sample_size":eo["sample_size"],"cohort":None,"population_count":eo["sample_size"],
            "data_status":"available","source":"public_selected_entries","snapshot_generated_at_utc":None,
            "players":rows[:limit],"truncated":len(rows)>limit,
            "analyzed_at_utc":_now(now).isoformat(),
            "warnings":["Relative points per point = manager multiplier minus sample mean multiplier.",
                        "Positive/negative values indicate relative score exposure, not a rank change prediction.",
                        "No global EO, hits, future points or projected autosubs inferred."]}


def _previous(history,gw):
    rows=history.get("current")
    if not isinstance(rows,list):
        return None,None
    matches=[r for r in rows if isinstance(r,dict) and r.get("event")==gw-1]
    if len(matches)!=1:
        return None,None
    return _int(matches[0].get("overall_rank"),1),_int(matches[0].get("total_points"))


def reported_rank(entry_id,data,event,profile,history,now=None):
    validate_entry(entry_id)
    if profile.get("id") not in (None,entry_id):
        raise ValueError("Entry response mismatch")
    gw=event["id"]
    aligned=profile.get("current_event")==gw
    previous_rank,previous_total=_previous(history,gw)
    rank=_int(profile.get("summary_overall_rank"),1) if aligned else None
    total=_int(profile.get("summary_overall_points")) if aligned else None
    return {"entry_id":entry_id,"gameweek":gw,"profile_gameweek":_int(profile.get("current_event"),1,38),
            "provider_week_aligned":aligned,"reported_overall_rank":rank,"reported_overall_points":total,
            "reported_gameweek_rank":_int(profile.get("summary_event_rank"),1) if aligned else None,
            "reported_gameweek_points":_int(profile.get("summary_event_points")) if aligned else None,
            "previous_gameweek_rank":previous_rank,"previous_gameweek_total":previous_total,
            "reported_rank_improvement":previous_rank-rank if rank is not None and previous_rank is not None else None,
            "analyzed_at_utc":_now(now).isoformat(),
            "warnings":["FPL reports in-gameweek ranks in 2026/27; this is the provider's reported value, not an independently computed post-autosub rank.",
                        "No upstream generation timestamp or guarantee that profile and player scores are synchronized."]}


def safety_score(entry_id,event,history,histogram=None,target_rank=None,current_net=None,now=None,*,source="caller_supplied"):
    """Calculate an inclusive score line and a strict-above line in a supplied table.
    Never present a caller-attested histogram as a verified live population.
    """
    now=_now(now)
    gw=event["id"]
    previous_rank,previous_total=_previous(history,gw)
    if target_rank is not None and _int(target_rank,1,100_000_000) is None:
        raise ValueError("Invalid target rank")
    if current_net is not None and _int(current_net,-1000,10000) is None:
        raise ValueError("Invalid current net points")
    target=target_rank if target_rank is not None else previous_rank
    result={"entry_id":entry_id,"gameweek":gw,"target_rank":target,
            "previous_overall_rank":previous_rank,"previous_total_points":previous_total,
            "status":"histogram_required","population_count":None,"snapshot_generated_at_utc":None,
            "snapshot_basis":None,"snapshot_source":source if histogram is not None else None,"threshold_total_points":None,"threshold_net_gameweek_points":None,
            "strictly_above_threshold_net_points":None,"caller_current_net_points":current_net,
            "additional_points_to_threshold":None,"additional_points_to_strictly_above":None,
            "rank_interval_at_threshold":None,
            "warnings":["A matching, current points-distribution snapshot is required; official rank alone cannot determine a safety score.",
                        "The histogram is supplied externally and unverified. Results apply only to its population and stated scoring basis.",
                        "Meeting the threshold does not guarantee target rank because of ties and transfer-count tie-breaks."]}
    if histogram is None:
        return result
    if histogram.get("gameweek")!=gw:
        raise ValueError("Histogram gameweek mismatch")
    generated=timestamp(histogram.get("generated_at_utc"))
    basis=histogram.get("basis")
    if generated is None or generated>now or basis not in ("reported_overall","projected_post_autosub_overall"):
        raise ValueError("Invalid histogram generation time or scoring basis")
    result.update(snapshot_generated_at_utc=generated.isoformat(),snapshot_basis=basis)
    if now-generated>timedelta(minutes=15):
        result["status"]="stale_histogram"
        return result
    counts=histogram.get("counts")
    if not isinstance(counts,list) or not 1<=len(counts)<=10000:
        raise ValueError("Supply 1–10000 score buckets")
    dist={}
    for r in counts:
        p,n=r["total_points"],r["managers"]
        if _int(p,-10000,100000) is None or _int(n,1,100_000_000) is None or p in dist:
            raise ValueError("Invalid or duplicate histogram bucket")
        dist[p]=n
    population=sum(dist.values())
    if population>100_000_000:
        raise ValueError("Population exceeds bound")
    result["population_count"]=population
    if target is None or target>population:
        result["status"]="target_outside_population_or_unknown"
        return result
    ahead=0
    for points,count in sorted(dist.items(),reverse=True):
        if ahead+count>=target:
            result.update(status="conditional_snapshot",threshold_total_points=points,
                          rank_interval_at_threshold=[ahead+1,ahead+count])
            if previous_total is not None:
                threshold=points-previous_total
                result.update(threshold_net_gameweek_points=threshold,strictly_above_threshold_net_points=threshold+1)
                if current_net is not None:
                    result.update(additional_points_to_threshold=max(0,threshold-current_net),
                                  additional_points_to_strictly_above=max(0,threshold+1-current_net))
            break
        ahead+=count
    return result
