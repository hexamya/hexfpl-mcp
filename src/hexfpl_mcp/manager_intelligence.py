"""Manager intelligence; public snapshots and explicitly conditional simulations."""
from collections import Counter
from datetime import datetime, timezone
from itertools import combinations
from typing import Literal

from .manager import normalize_team, normalize_profile, validate_entry
from .transfer_status import manager_transfer_status
from .performance import number, timestamp
from .optimization import score_units

Chip = Literal["wildcard", "freehit", "bboost", "3xc"]
CHIPS = Chip.__args__
QUOTAS = {1: 2, 2: 5, 3: 5, 4: 3}
FORMS = [(1, d, m, 10-d-m) for d in range(3, 6) for m in range(2, 6) if 1 <= 10-d-m <= 3]


def _now(now):
    return now or datetime.now(timezone.utc)


def _events(data, now):
    events = data.get("events", [])
    if not isinstance(events, list) or len(events) != 38:
        return []
    deadlines = {}
    for e in events:
        if not isinstance(e, dict) or type(e.get("id")) is not int or not 1 <= e["id"] <= 38:
            return []
        gw, deadline = e["id"], timestamp(e.get("deadline_time"))
        if gw in deadlines or deadline is None:
            return []
        deadlines[gw] = deadline
    if any(deadlines[i] >= deadlines[i+1] for i in range(1,38)):
        return []
    return [gw for gw in range(1,39) if deadlines[gw] > now]


def chip_inventory(data, entry_id, profile, history, now=None):
    now = _now(now)
    validate_entry(entry_id)
    future = _events(data, now)
    opened = future[0] if future else None
    status = manager_transfer_status(entry_id, data, profile, history, now=now)
    # FT conflicts need not invalidate an otherwise complete chip history.
    first, last = profile.get("started_event"), status["last_locked_gameweek"]
    rows, raw = history.get("current"), history.get("chips")
    complete = (type(first) is int and opened is not None and last is not None and 1 <= first <= opened
                and isinstance(rows, list) and all(isinstance(r, dict) for r in rows)
                and all(type(r.get("event")) is int for r in rows)
                and len(rows) == len(set(r.get("event") for r in rows))
                and set(r.get("event") for r in rows) == set(range(first, opened))
                and isinstance(raw, list))
    if type(first) is int and first == opened and isinstance(rows, list) and not rows and isinstance(raw, list) and not raw:
        complete = True
    played = []
    used = set()
    seen = set()
    if isinstance(raw, list):
        for r in raw:
            if not isinstance(r, dict) or type(r.get("event")) is not int or r.get("name") not in CHIPS:
                complete = False
                continue
            gw, chip = r["event"], r["name"]
            if not 1 <= gw <= 38 or gw in seen or opened is None or gw >= opened or (
                    type(first) is int and gw < first):
                complete = False
                continue
            key = (chip, 1 if gw <= 19 else 2)
            if key in used:
                complete = False
            seen.add(gw)
            used.add(key)
            played.append({"event": gw, "name": chip})
    rows_out = []
    for chip in CHIPS:
        half = 1 if opened is not None and opened <= 19 else 2
        reason = "unknown"
        if opened is None:
            reason = "season_closed_or_schedule_unknown"
        elif not complete:
            reason = "incomplete_history"
        elif (chip, half) in used:
            reason = "used_this_half"
        elif chip in ("wildcard", "freehit") and opened == first:
            reason = "first_deadline"
        elif chip == "freehit" and any(r["name"] == chip and r["event"] == opened-1 for r in played):
            reason = "consecutive_free_hit"
        else:
            reason = "available_under_public_history"
        rows_out.append({"chip": chip, "played_gameweeks": sorted(r["event"] for r in played if r["name"] == chip),
                         "open_gameweek_status": reason})
    return {"entry_id": entry_id, "open_gameweek": opened, "history_complete": complete,
            "chips": rows_out, "warnings": ["Standard 2026/27 rules: one of each chip per GW1–19 and GW20–38.",
                       "Current unannounced chip activation is not visible; availability is conditional on public history."]}


def context(client, entry_id, now=None):
    now = _now(now)
    validate_entry(entry_id)
    data, profile, history = client.bootstrap(), client.entry(entry_id), client.entry_history(entry_id)
    ft = manager_transfer_status(entry_id, data, profile, history, now=now)
    gw = ft["last_locked_gameweek"]
    latest, permanent = None, None
    if gw is not None and (profile.get("started_event") or 1) <= gw:
        payload = client.entry_picks(entry_id, gw)
        latest = normalize_team(entry_id, gw, payload, data)
        permanent = latest
        while permanent["active_chip"] == "freehit":
            gw -= 1
            if gw < (profile.get("started_event") or 1):
                permanent = None
                break
            permanent = normalize_team(entry_id, gw, client.entry_picks(entry_id, gw), data)
    return data, {"profile": normalize_profile(entry_id, profile), "transfer_status": ft,
                  "chip_inventory": chip_inventory(data, entry_id, profile, history, now),
                  "last_locked_team": latest, "last_permanent_team": permanent,
                  "warnings": ["Permanent team rolls back published Free Hit squads. It is not the editable current squad.",
                               "Unpublished transfers and current sale prices are unknown."]}


def expected_points(data, fixtures, player_ids=None, limit=30, now=None, *, internal_full=False):
    now = _now(now)
    future = _events(data, now)
    opened = future[0] if future else None
    players = {p["id"]: p for p in data["elements"]}
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("limit must be 1–100")
    if player_ids is not None:
        if not 1 <= len(player_ids) <= 100 or any(type(i) is not int or i not in players for i in player_ids) or len(set(player_ids)) != len(player_ids):
            raise ValueError("Provide 1–100 distinct known player IDs")
    # ep_next belongs to the provider's is_next week, not any arbitrary future week.
    flag = [e["id"] for e in data.get("events", []) if e.get("is_next") is True]
    aligned = opened is not None and flag == [opened]
    matches = Counter()
    seen = set()
    for f in fixtures:
        if f.get("event") == opened and opened is not None:
            if type(f.get("id")) is not int or f["id"] in seen:
                raise ValueError("Missing or duplicate fixture ID")
            seen.add(f["id"])
            matches[f.get("team_h")] += 1
            matches[f.get("team_a")] += 1
    rows = []
    for pid, p in players.items():
        if player_ids is not None and pid not in player_ids:
            continue
        score = number(p.get("ep_next")) if aligned else None
        count = matches[p.get("team")] if aligned else None
        # The provider score is a gameweek total; do not multiply by double fixtures.
        if aligned and count == 0:
            # No scheduled fixture is not proof of a confirmed blank if schedule is incomplete.
            score = None
        if score is not None and (score < 0 or score > 1000):
            score = None
        rows.append({"player_id": pid, "name": p.get("web_name"),
                     "expected_points": round(score, 4) if score is not None else None,
                     "scheduled_fixture_count": count, "status": p.get("status")})
    rows.sort(key=lambda r: (r["expected_points"] is None, -(r["expected_points"] or 0), r["player_id"]))
    return {"gameweek": opened, "provider_week_aligned": aligned,
            "players_considered": len(rows), "known_count": sum(r["expected_points"] is not None for r in rows),
            "players": rows if internal_full else rows[:limit],
            "analyzed_at_utc": now.isoformat(),
            "warnings": ["Published FPL ep_next, not a HexFPL validated forecast. Do not extrapolate to later gameweeks.",
                         "No multiplication for double gameweeks; no scheduled fixture yields unknown rather than a confirmed blank."]}


def _money(x):
    if isinstance(x, bool) or x is None:
        return None
    from decimal import Decimal, InvalidOperation
    try:
        n = Decimal(str(x)) * 10
        if not n.is_finite() or not 0 <= n <= 2000 or n != n.to_integral_value():
            raise ValueError("Prices and bank must be nonnegative tenths of GBP million")
        return int(n)
    except (InvalidOperation, TypeError):
        raise ValueError("Invalid money") from None


def _catalog(data):
    return {p["id"]: p for p in data["elements"]}


def _squad(catalog, ids):
    if (len(ids) != 15 or len(set(ids)) != 15 or any(type(i) is not int or i not in catalog for i in ids)
            or Counter(catalog[i].get("element_type") for i in ids) != QUOTAS):
        raise ValueError("Supply 15 distinct known players with standard FPL position quotas")
    return set(ids)


def _legal(catalog, ids):
    return len(ids) == 15 and Counter(catalog[i]["element_type"] for i in ids) == QUOTAS and max(
        Counter(catalog[i]["team"] for i in ids).values()) <= 3


def _lineup(catalog, ids, scores, chip=None):
    if not ids <= scores.keys():
        return None
    groups = {pos: sorted((i for i in ids if catalog[i]["element_type"] == pos),
                          key=lambda i: (-scores[i], i)) for pos in QUOTAS}
    best = None
    for counts in FORMS:
        xi = sorted(i for pos, n in enumerate(counts, 1) for i in groups[pos][:n])
        ranked = sorted(xi, key=lambda i: (-scores[i], i))
        captain, vice = ranked[:2]
        bench = sorted(ids-set(xi), key=lambda i: (catalog[i]["element_type"] != 1, -scores[i], i))
        value = sum(scores[i] for i in (ids if chip == "bboost" else xi)) + scores[captain]*(2 if chip == "3xc" else 1)
        key = (-value, xi)
        if best is None or key < best[0]:
            best = (key, {"starting_ids": xi, "bench_order": bench, "captain_id": captain,
                          "vice_captain_id": vice, "objective_points": value / 10000})
    return best[1]


def _scores(rows, catalog):
    if len(rows) > 200 or len(set(r["player_id"] for r in rows)) != len(rows):
        raise ValueError("Supply at most 200 distinct scored players")
    result = {}
    for r in rows:
        i = r["player_id"]
        if type(i) is not int or i not in catalog:
            raise ValueError("Unknown scored player")
        result[i] = score_units(r["score"])
    return result


def recommend(data, squad, scores, *, bank_m=None, selling_prices=None, free_transfers=None,
              transfers_already_made=None, max_moves=2, shortlist_per_position=6, limit=10):
    catalog = _catalog(data)
    ids = _squad(catalog, squad)
    score = _scores(scores, catalog)
    if type(max_moves) is not int or not 1 <= max_moves <= 2 or type(shortlist_per_position) is not int or not 1 <= shortlist_per_position <= 8 or type(limit) is not int or not 1 <= limit <= 20:
        raise ValueError("max_moves 1–2, shortlist 1–8 per position, limit 1–20")
    if free_transfers is not None and (type(free_transfers) is not int or not 0 <= free_transfers <= 5):
        raise ValueError("Remaining FT must be 0–5 or unknown")
    if transfers_already_made is not None and (type(transfers_already_made) is not int or not 0 <= transfers_already_made <= 20):
        raise ValueError("Confirmed transfers must be 0–20 or unknown")
    bank = _money(bank_m)
    sales = {}
    for r in selling_prices or []:
        i = r["player_id"]
        if i not in ids or i in sales:
            raise ValueError("Invalid selling price player")
        sales[i] = _money(r["selling_price_m"])
        if sales[i] is not None and type(catalog[i].get("now_cost")) is int and sales[i] > catalog[i]["now_cost"]:
            raise ValueError("Selling price exceeds current list price")
    baseline = _lineup(catalog, ids, score)
    warnings = ["Conditional shortlist, not a global transfer optimum. Single-week XI plus normal captain; no autosub model.",
                "Scores are objective inputs, not validated projections. Unknown selling prices, funds, FT or transfer count prevent verified feasibility.",
                "Unknown-budget candidates may be listed as conditional; no account writes."]
    output = {"baseline": baseline, "candidates_evaluated": 0, "plans": [], "warnings": warnings,
              "entry_id": None, "squad_source": "caller_supplied", "score_source": "caller_supplied",
              "reconstructed_starting_ft": None}
    if baseline is None:
        warnings.append("Missing squad scores; cannot rank transfers.")
        return output
    # Keep both high-score and cheap candidates so a downgrade can fund a premium.
    candidates = {}
    for pos in QUOTAS:
        pool = [i for i in score if i not in ids and catalog[i]["element_type"] == pos
                and catalog[i].get("status") == "a" and type(catalog[i].get("now_cost")) is int]
        top = sorted(pool, key=lambda i: (-score[i], i))[:shortlist_per_position]
        cheap = sorted(pool, key=lambda i: (catalog[i]["now_cost"], -score[i], i))[:2]
        candidates[pos] = sorted(set(top+cheap))
    swaps = [(o, i) for o in sorted(ids) for i in candidates[catalog[o]["element_type"]]]
    plans = []
    seen = set()
    for n in range(1, max_moves+1):
        if transfers_already_made is not None and transfers_already_made+n > 20:
            continue
        for moves in combinations(swaps, n):
            outs, ins = {o for o, i in moves}, {i for o, i in moves}
            if len(outs) != n or len(ins) != n:
                continue
            key = (tuple(sorted(outs)), tuple(sorted(ins)))
            if key in seen:
                continue
            seen.add(key)
            new = ids-outs | ins
            if not _legal(catalog, new):
                continue
            cost = sum(catalog[i]["now_cost"] for i in ins)
            proceeds = sum(sales[o] for o in outs) if all(sales.get(o) is not None for o in outs) else None
            after = bank+proceeds-cost if bank is not None and proceeds is not None else None
            if after is not None and after < 0:
                continue
            output["candidates_evaluated"] += 1
            lineup = _lineup(catalog, new, score)
            gain = round(lineup["objective_points"]-baseline["objective_points"], 4)
            hit = 4*max(0,n-free_transfers) if free_transfers is not None else None
            net = round(gain-hit,4) if hit is not None else None
            if (net if net is not None else gain) <= 0:
                continue
            plans.append({"out_ids": sorted(outs), "in_ids": sorted(ins), "buy_cost_m": cost/10,
                          "bank_after_m": after/10 if after is not None else None,
                          "additional_hit": hit, "gross_gain": gain, "net_gain": net,
                          "feasibility": "feasible_under_assumptions" if after is not None and hit is not None
                          and transfers_already_made is not None else "conditional_unknown",
                          "lineup": lineup})
    plans.sort(key=lambda p: (-(p["net_gain"] if p["net_gain"] is not None else p["gross_gain"]),
                              len(p["out_ids"]), p["out_ids"], p["in_ids"]))
    output["plans"] = plans[:limit]
    return output


def plan(data, squad, bank_m, free_transfers, weeks, played_chips, now=None):
    catalog = _catalog(data)
    ids = _squad(catalog, squad)
    bank = _money(bank_m)
    if bank is None or type(free_transfers) is not int or not 0 <= free_transfers <= 5:
        raise ValueError("Known bank and starting free transfers (0–5) required")
    future = _events(data, _now(now))
    if not future or future[0] == 1 or not 1 <= len(weeks) <= 5 or [w["gameweek"] for w in weeks] != future[:len(weeks)]:
        raise ValueError("Plan 1–5 consecutive upcoming gameweeks starting with the open deadline after GW1")
    if len(played_chips) > 8:
        raise ValueError("Too many played chips")
    used, fh_weeks, occupied = set(), set(), set()
    for r in played_chips:
        gw, chip = r["event"], r["name"]
        if type(gw) is not int or not 1 <= gw < future[0] or chip not in CHIPS or gw in occupied:
            raise ValueError("Invalid played chip history")
        key = (chip, gw<=19)
        if key in used:
            raise ValueError("Duplicate chip in half")
        used.add(key)
        occupied.add(gw)
        if chip == "freehit":
            fh_weeks.add(gw)
    results, total = [], 0
    for w in weeks:
        gw, chip, moves = w["gameweek"], w.get("chip"), w["moves"]
        if chip is not None:
            key = (chip, gw<=19)
            if chip not in CHIPS or key in used or (gw == 1 and chip in ("wildcard","freehit")) or (
                    chip == "freehit" and gw-1 in fh_weeks):
                raise ValueError("Chip unavailable under supplied history")
            used.add(key)
            if chip == "freehit":
                fh_weeks.add(gw)
        if len(moves) > 15:
            raise ValueError("At most 15 distinct swaps per week")
        outs, ins = {m["out_id"] for m in moves}, {m["in_id"] for m in moves}
        if len(outs) != len(moves) or len(ins) != len(moves) or not outs <= ids or ins & ids or not ins <= catalog.keys():
            raise ValueError("Invalid or overlapping moves")
        saved_ids, saved_bank = ids.copy(), bank
        for m in moves:
            o,i = m["out_id"],m["in_id"]
            sale, buy = _money(m["selling_price_m"]), _money(m["buy_price_m"])
            if sale is None or buy is None or catalog[o]["element_type"] != catalog[i]["element_type"]:
                raise ValueError("Known sale/buy prices and matching positions required")
            bank += sale-buy
        ids = ids-outs | ins
        if bank < 0 or (moves and not _legal(catalog, ids)):
            raise ValueError("Unaffordable or illegal squad")
        score = _scores(w["scores"], catalog)
        lineup = _lineup(catalog, ids, score, chip)
        if lineup is None:
            raise ValueError("Missing weekly scores for squad")
        hit = 0 if chip in ("wildcard","freehit") else 4*max(0,len(moves)-free_transfers)
        next_ft = free_transfers if chip in ("wildcard","freehit") else min(5,max(0,free_transfers-len(moves))+1)
        net = round(lineup["objective_points"]-hit,4)
        total += net
        results.append({"gameweek": gw, "chip": chip, "squad_ids": sorted(ids),
                        "bank_m": bank/10, "free_transfers_before": free_transfers,
                        "free_transfers_next": next_ft, "hit": hit, "net_points": net, "lineup": lineup})
        if chip == "freehit":
            ids, bank = saved_ids, saved_bank
        free_transfers = next_ft
    return {"weeks": results, "total_net_points": round(total,4), "final_squad_ids": sorted(ids),
            "final_bank_m": bank/10, "final_free_transfers": free_transfers,
            "warnings": ["Scenario only: scores, prices, initial squad, FT and played chips are caller supplied.",
                         "No actual future price or point prediction; assume no prior or additional moves in the first planned week. No first-deadline unlimited transfers or autosubs simulated.",
                         "One chip per half; Free Hit restores squad and bank without simulating market price changes; Wildcard/Free Hit retain FT. Nothing submitted."]}


def recommendation_for_entry(client, entry_id, squad=None, scores=None, **options):
    """Convenience orchestration, with explicit snapshot provenance and unknowns."""
    if entry_id is None and squad is None:
        raise ValueError("Provide entry_id or squad")
    source = "caller_supplied"
    if entry_id is not None:
        data, ctx = context(client, entry_id)
        if squad is None:
            team = ctx["last_permanent_team"]
            if team is None:
                raise ValueError("No published permanent squad; provide current squad explicitly")
            squad = [p["player_id"] for p in team["picks"]]
            source = "last_published_permanent_squad"
        starting_ft = ctx["transfer_status"]["free_transfers_at_start"]
    else:
        data, starting_ft = client.bootstrap(), None
    catalog = _catalog(data)
    ids = _squad(catalog, squad)
    score_source = "caller_supplied"
    if scores is None:
        predicted = expected_points(data, client.fixtures(), internal_full=True)
        if not predicted["provider_week_aligned"]:
            raise ValueError("Provider ep_next not aligned; supply explicit scores")
        known = {r["player_id"]: r["expected_points"] for r in predicted["players"] if r["expected_points"] is not None}
        # Fixed, bounded candidate coverage across positions and budgets.
        keep = set(ids)
        for pos in QUOTAS:
            pool = [i for i in known if i not in ids and catalog[i]["element_type"] == pos
                    and catalog[i].get("status") == "a" and type(catalog[i].get("now_cost")) is int]
            keep.update(sorted(pool, key=lambda i: (-known[i], i))[:30])
            keep.update(sorted(pool, key=lambda i: (catalog[i]["now_cost"], -known[i], i))[:6])
        scores = [{"player_id": i, "score": known[i]} for i in sorted(keep) if i in known]
        score_source = "published_fpl_ep_next"
    result = recommend(data, squad, scores, **options)
    result.update(squad_source=source, score_source=score_source,
                  entry_id=entry_id, reconstructed_starting_ft=starting_ft)
    if source != "caller_supplied":
        result["warnings"].append("Published permanent squad may differ from editable squad; confirm all inputs before acting.")
        # Even with caller-provided funds/prices, squad membership is not verified.
        for p in result["plans"]:
            p["feasibility"] = "conditional_unknown"
    if score_source == "published_fpl_ep_next":
        result["warnings"].append("Uses provider ep_next as one-week scores; not a validated HexFPL forecast.")
    return result
