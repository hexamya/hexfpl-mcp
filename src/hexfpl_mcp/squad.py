"""Validate explicit FPL lineup plans without changing an account."""
from collections import Counter
from datetime import datetime, timezone
from decimal import Decimal, InvalidOperation

from .performance import timestamp

QUOTAS = {"GKP": 2, "DEF": 5, "MID": 5, "FWD": 3}


def _budget_tenths(value):
    try:
        amount = Decimal(str(value)) * 10
        if not amount.is_finite() or amount < 0 or amount != amount.to_integral_value():
            raise ValueError("Budget must be nonnegative in increments of GBP 0.1m")
        return int(amount)
    except InvalidOperation:
        raise ValueError("Invalid budget") from None


def _deadline(data, gameweek, now):
    if gameweek is None:
        return {"gameweek": None, "deadline_utc": None, "status": "not_requested"}
    event = next((e for e in data.get("events", []) if e.get("id") == gameweek), {})
    dt = timestamp(event.get("deadline_time"))
    return {"gameweek": gameweek, "deadline_utc": dt.isoformat() if dt else None,
            "status": "unknown" if dt is None else "passed" if now >= dt else "upcoming"}


def preview(data, squad, starting_ids, captain_id, vice_captain_id, bench_order,
            gameweek=None, new_squad_budget_m=None, *, now=None):
    """Bench order: substitute goalkeeper first, followed by outfield priorities 1–3."""
    errors, warnings = [], []
    def error(code, **details):
        errors.append({"code": code, **details})
    def warn(code, **details):
        warnings.append({"code": code, **details})

    groups = {"squad": (squad, 15), "starting_ids": (starting_ids, 11), "bench_order": (bench_order, 4)}
    for name, (ids, size) in groups.items():
        if len(ids) != size:
            error("wrong_count", group=name, expected=size, actual=len(ids))
        if len(set(ids)) != len(ids):
            error("duplicate_player", group=name)
        if any(type(i) is not int or i <= 0 for i in ids):
            error("invalid_player_id", group=name)
    if any(type(i) is not int or i <= 0 for i in (captain_id, vice_captain_id)):
        error("invalid_captain_id")
    s, starters, bench = set(squad), set(starting_ids), set(bench_order)
    if starters & bench or starters | bench != s:
        error("lineup_not_partition_of_squad")
    if captain_id == vice_captain_id:
        error("captain_and_vice_must_differ")
    if captain_id not in starters or vice_captain_id not in starters:
        error("captain_and_vice_must_start")
    if gameweek is not None and (type(gameweek) is not int or not 1 <= gameweek <= 38):
        error("invalid_gameweek")
        deadline = {"gameweek": gameweek, "deadline_utc": None, "status": "unknown"}
    else:
        deadline = _deadline(data, gameweek, now or datetime.now(timezone.utc))
    if deadline["status"] == "passed":
        warn("deadline_passed")
    elif gameweek is not None and deadline["status"] == "unknown":
        warn("deadline_unknown")

    positions = {p["id"]: p["singular_name_short"] for p in data["element_types"]}
    teams = {t["id"]: t["short_name"] for t in data["teams"]}
    catalog = {p["id"]: p for p in data["elements"]}
    referenced = s | starters | bench | {captain_id, vice_captain_id}
    unknown = sorted(i for i in referenced if i not in catalog)
    if unknown:
        error("unknown_players", player_ids=unknown)

    def position(i):
        return positions.get(catalog.get(i, {}).get("element_type"))

    known_squad = all(position(i) in QUOTAS for i in s)
    known_starters = all(position(i) in QUOTAS for i in starters)
    formation = None
    if not known_squad or not known_starters:
        error("unknown_position")
    if known_squad:
        counts = Counter(position(i) for i in squad)
        if dict(counts) != QUOTAS:
            error("invalid_squad_position_quotas", actual=dict(counts), expected=QUOTAS)
    if known_starters:
        counts = Counter(position(i) for i in starting_ids)
        formation = "-".join(str(counts[p]) for p in ("DEF", "MID", "FWD"))
        if counts["GKP"] != 1 or not 3 <= counts["DEF"] <= 5 or not 2 <= counts["MID"] <= 5 or not 1 <= counts["FWD"] <= 3:
            error("invalid_starting_formation", actual=dict(counts))
    if len(bench_order) == 4 and (position(bench_order[0]) != "GKP" or
                                  any(position(i) not in ("DEF", "MID", "FWD") for i in bench_order[1:])):
        error("invalid_bench_order", expected="goalkeeper first, then three outfield players")

    club_counts = Counter(catalog[i].get("team") for i in s if i in catalog)
    excess = [{"club_id": k, "club": teams.get(k), "count": v}
              for k, v in club_counts.items() if k in teams and v > 3]
    clubs_known = all(i in catalog and catalog[i].get("team") in teams for i in s)
    if not clubs_known:
        if new_squad_budget_m is not None:
            error("unknown_club")
        else:
            warn("unknown_club")
    if excess:
        if new_squad_budget_m is not None:
            error("new_squad_club_limit", clubs=excess)
        else:
            warn("existing_squad_club_limit", clubs=excess,
                 note="May be legal after a real-world club transfer; correct at next fantasy transfer.")

    prices = [catalog.get(i, {}).get("now_cost") for i in squad]
    total = sum(prices) if len(squad) == 15 and len(s) == 15 and all(type(p) is int and p >= 0 for p in prices) else None
    budget = None
    if new_squad_budget_m is not None:
        try:
            budget = _budget_tenths(new_squad_budget_m)
        except ValueError:
            error("invalid_budget")
        if total is None:
            error("unknown_squad_cost")
        elif budget is not None and total > budget:
            error("budget_exceeded", cost_m=total / 10, budget_m=budget / 10)
    else:
        warn("existing_squad_finances_not_validated",
             note="Current list prices are not selling prices or available funds.")
    if any(catalog.get(i, {}).get("status") not in ("a", None) for i in starters):
        warn("starter_availability_flag",
             player_ids=[i for i in starting_ids if catalog.get(i, {}).get("status") not in ("a", None)])
    if any(catalog.get(i, {}).get("status") is None for i in starters):
        warn("starter_availability_unknown")
    def describe(i):
        p = catalog.get(i, {})
        return {"player_id": i, "name": p.get("web_name"), "position": position(i),
                "club": teams.get(p.get("team")), "status": p.get("status"),
                "captain": i == captain_id, "vice_captain": i == vice_captain_id}

    return {"mode": "new_squad_at_list_prices" if new_squad_budget_m is not None else "existing_squad",
            "valid": not errors, "formation": formation,
            "starting_xi": [describe(i) for i in starting_ids],
            "bench": [{"role": "substitute_goalkeeper" if index == 0 else f"outfield_priority_{index}",
                       **describe(i)} for index, i in enumerate(bench_order)],
            "captain_id": captain_id, "vice_captain_id": vice_captain_id,
            "current_list_cost_m": total / 10 if total is not None else None,
            "budget_m": budget / 10 if budget is not None else None,
            "budget_remaining_m": (budget - total) / 10 if budget is not None and total is not None else None,
            "deadline": deadline, "errors": errors, "warnings": warnings,
            "submitted": False,
            "note": "Valid means the specified checks pass, not that the account or deadline permits submission. No transfers, chips, ownership verification, predicted points, or mutations."}
