"""Provider-independent multiweek squad utilities.

Input scores are explicit caller values. They can be forecasts, custom risk
adjusted scores or scenarios. No data-provider client, ep_next or hidden model.
"""
from collections import defaultdict
from datetime import datetime, timezone
from itertools import combinations
from time import monotonic

from .manager_intelligence import _catalog, _squad, _legal, _money, _events, QUOTAS, FORMS
from .optimization import score_units

DEFAULT_POLICY={"decay":.85,"bench_weights":[.30,.10,.03],"bench_gk_weight":.03,
                "vice_weight":.05,"free_transfer_value":1.5,"min_gain":1.0,
                "available_incoming_only":True}


def prepare(data,gameweeks,players,policy=None,captain_ids=None,now=None):
    if (not 1<=len(gameweeks)<=5 or any(type(w) is not int for w in gameweeks)
            or gameweeks!=_events(data,now or datetime.now(timezone.utc))[:len(gameweeks)]):
        raise ValueError("Supply 1–5 consecutive upcoming gameweeks starting with the next open deadline")
    if not 1<=len(players)<=500:
        raise ValueError("Supply 1–500 scored players")
    catalog=_catalog(data)
    scores={}
    for row in players:
        i,values=row["player_id"],row["scores"]
        if type(i) is not int or i not in catalog or i in scores or len(values)!=len(gameweeks):
            raise ValueError("Unknown/duplicate player or wrong number of weekly scores")
        scores[i]=[score_units(v)/10000 if v is not None else None for v in values]
    cfg={**DEFAULT_POLICY,**(policy or {})}
    def bounded(x,lo,hi):
        if isinstance(x,bool) or not isinstance(x,(int,float)) or not lo<=x<=hi:
            raise ValueError("Invalid policy weight")
        return float(x)
    cfg["decay"]=bounded(cfg["decay"],0,1)
    cfg["bench_gk_weight"]=bounded(cfg["bench_gk_weight"],0,1)
    cfg["vice_weight"]=bounded(cfg["vice_weight"],0,1)
    cfg["free_transfer_value"]=bounded(cfg["free_transfer_value"],0,20)
    cfg["min_gain"]=bounded(cfg["min_gain"],0,100)
    bw=cfg["bench_weights"]
    if len(bw)!=3:
        raise ValueError("Supply three outfield bench weights")
    cfg["bench_weights"]=[bounded(x,0,1) for x in bw]
    if cfg["bench_weights"]!=sorted(cfg["bench_weights"],reverse=True):
        raise ValueError("Bench weights must be nonincreasing")
    if type(cfg["available_incoming_only"]) is not bool:
        raise ValueError("Invalid incoming availability policy")
    locks=[None]*len(gameweeks) if captain_ids is None else captain_ids
    if len(locks)!=len(gameweeks) or any(i is not None and (type(i) is not int or i not in scores) for i in locks):
        raise ValueError("Supply one known captain ID or null per gameweek")
    return {"gameweeks":gameweeks,"scores":scores,"policy":cfg,"captain_ids":locks}


def _meta(snapshot):
    return {"score_source":"caller_supplied_unverified","gameweeks":snapshot["gameweeks"],
            "policy":snapshot["policy"],"captain_ids":snapshot["captain_ids"],
            "warnings":["Inputs are user/model supplied scores, not provider-verified forecasts. Missing values remain unknown.",
                        "Utility is the declared score objective with heuristic bench/vice and discount weights, not a probability model.",
                        "Availability is not a prediction of future minutes; choose appropriate scores or explicit captain locks."]}


def _weekly(catalog,ids,snapshot,j):
    values=snapshot["scores"]
    lock=snapshot["captain_ids"][j]
    if any(i not in values or values[i][j] is None for i in ids) or (lock is not None and lock not in ids):
        return None
    s={i:values[i][j] for i in ids}
    groups={pos:sorted((i for i in ids if catalog[i]["element_type"]==pos),
                       key=lambda i:(-s[i],i)) for pos in QUOTAS}
    cfg=snapshot["policy"]
    best=None
    for counts in FORMS:
        xi=[]
        for pos,n in enumerate(counts,1):
            group=groups[pos]
            chosen=group[:n]
            if lock in group and lock not in chosen:
                chosen=chosen[:-1]+[lock]
            xi.extend(chosen)
        rank=sorted(xi,key=lambda i:(-s[i],i))
        cap=lock if lock is not None else rank[0]
        vice=next(i for i in rank if i!=cap)
        bench=ids-set(xi)
        keeper=next(i for i in bench if catalog[i]["element_type"]==1)
        outfield=sorted(bench-{keeper},key=lambda i:(-s[i],i))
        points=sum(s[i] for i in xi)+s[cap]
        utility=points+cfg["vice_weight"]*s[vice]+cfg["bench_gk_weight"]*s[keeper]
        utility+=sum(w*s[i] for w,i in zip(cfg["bench_weights"],outfield))
        key=(-round(utility,9),tuple(sorted(xi)),cap)
        if best is None or key<best[0]:
            best=(key,{"gameweek":snapshot["gameweeks"][j],
                       "lineup":{"starting_ids":sorted(xi),"bench_order":[keeper]+outfield,
                                 "captain_id":cap,"vice_captain_id":vice,"objective_points":round(points,4)},
                       "weighted_utility":round(utility,6)})
    return best[1]


def _run(catalog,ids,snapshot):
    rows=[_weekly(catalog,ids,snapshot,j) for j in range(len(snapshot["gameweeks"]))]
    if any(r is None for r in rows):
        return None
    return rows,sum(r["weighted_utility"]*snapshot["policy"]["decay"]**j for j,r in enumerate(rows))


def lineups(data,squad,snapshot):
    catalog=_catalog(data)
    ids=_squad(catalog,squad)
    rows=[_weekly(catalog,ids,snapshot,j) for j in range(len(snapshot["gameweeks"]))]
    result={**_meta(snapshot),"weeks":rows,
            "missing_gameweeks":[gw for gw,row in zip(snapshot["gameweeks"],rows) if row is None],
            "discounted_utility":None if any(r is None for r in rows) else
                round(sum(r["weighted_utility"]*snapshot["policy"]["decay"]**j for j,r in enumerate(rows)),4)}
    if not _legal(catalog,ids):
        result["warnings"].append("Existing squad exceeds current club quota; real-world club moves can cause exceptions.")
    return result


def transfers(data,squad,snapshot,bank_m=None,selling_prices=None,free_transfers=None,
              transfers_already_made=None,max_moves=2,limit=7,shortlist_per_position=8):
    catalog=_catalog(data)
    ids=_squad(catalog,squad)
    if type(max_moves) is not int or not 1<=max_moves<=2 or type(limit) is not int or not 1<=limit<=20:
        raise ValueError("max_moves 1–2 and limit 1–20")
    if type(shortlist_per_position) is not int or not 2<=shortlist_per_position<=8:
        raise ValueError("shortlist_per_position must be 2–8")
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
    cfg=snapshot["policy"]
    output={**_meta(snapshot),"baseline_utility":None,"plans":[],
            "candidates_evaluated":0,"missing_squad_player_ids":[],
            "search_complete":False,"shortlisted_player_ids":[],
            "decision_note":"Bounded single/double normal-transfer shortlist. Rankings depend on supplied scores, budget and policy; not global optimum. No account writes."}
    missing=[i for i in sorted(ids) if i not in snapshot["scores"] or None in snapshot["scores"][i]]
    output["missing_squad_player_ids"]=missing
    base=_run(catalog,ids,snapshot)
    if base is None:
        output["warnings"].append("Incomplete baseline scores or captain locks not in held squad; no recommendation.")
        return output
    output["baseline_utility"]=round(base[1],4)
    bands=defaultdict(list)
    for i,values in snapshot["scores"].items():
        p=catalog[i]
        if (i not in ids and None not in values and (not cfg["available_incoming_only"] or p.get("status")=="a")
                and type(p.get("now_cost")) is int and p.get("element_type") in QUOTAS):
            bands[(p["element_type"],p["now_cost"]//5)].append(i)
    val=lambda i:sum(v*cfg["decay"]**j for j,v in enumerate(snapshot["scores"][i]))
    bypos=defaultdict(set)
    for (pos,_),pool in bands.items():
        bypos[pos].update(sorted(pool,key=lambda i:(-val(i),i))[:3])
    for pos,pool in bypos.items():
        bypos[pos]=set(sorted(pool,key=lambda i:(-val(i),i))[:shortlist_per_position]+
                       sorted(pool,key=lambda i:(catalog[i]["now_cost"],-val(i),i))[:2])
    output["shortlisted_player_ids"]=sorted(set().union(*bypos.values())) if bypos else []
    locked={i for i in snapshot["captain_ids"] if i is not None}
    swaps=[(o,i) for o in sorted(ids-locked) for i in sorted(bypos[catalog[o]["element_type"]])]
    swaps.sort(key=lambda m:(-(val(m[1])-val(m[0])),m))
    seen=set()
    plans=[]
    complete=True
    deadline=monotonic()+5.0
    for n in range(1,max_moves+1):
        if transfers_already_made is not None and transfers_already_made+n>20:
            continue
        for moves in combinations(swaps,n):
            if monotonic()>deadline or output["candidates_evaluated"]>=6000:
                complete=False
                break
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
            ft_cost=cfg["free_transfer_value"]*min(n,free_transfers) if free_transfers is not None else None
            net=gross-hit-ft_cost if hit is not None else None
            if (net if net is not None else gross)<cfg["min_gain"]:
                continue
            plans.append({"out_ids":list(key[0]),"in_ids":list(key[1]),"buy_cost_m":cost/10,
                          "bank_after_m":after/10 if after is not None else None,
                          "hit_points":hit,"free_transfer_opportunity_cost":ft_cost,
                          "gross_utility_gain":round(gross,4),"net_utility_gain":round(net,4) if net is not None else None,
                          "feasibility":"conditional_known_inputs" if after is not None and hit is not None
                          and transfers_already_made is not None else "conditional_unknown",
                          "weeks":run[0]})
        if not complete:
            break
    plans.sort(key=lambda p:(-(p["net_utility_gain"] if p["net_utility_gain"] is not None else p["gross_utility_gain"]),
                             len(p["out_ids"]),p["out_ids"],p["in_ids"]))
    output.update(plans=plans[:limit],search_complete=complete)
    if not complete:
        output["warnings"].append("Search hit time/evaluation budget; results are partial.")
    return output
