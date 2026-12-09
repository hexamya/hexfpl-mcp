"""Independent, read-only normal-transfer scenarios; no private account inference."""
from collections import Counter

from .squad import QUOTAS, _budget_tenths


def _money(value):
    return None if value is None else value / 10


def _id(value):
    return type(value) is int and value > 0


def _amount(value):
    if value is None:
        return None
    if isinstance(value, bool):
        raise ValueError("Money must be a nonnegative GBP million amount in 0.1m increments")
    amount = _budget_tenths(value)
    if amount > 10000:
        raise ValueError("Money amount exceeds supported range")
    return amount


def validate_inputs(squad, scenarios, bank_m, free_transfers, transfers_already_made):
    if len(squad) != 15 or any(not _id(i) for i in squad) or len(set(squad)) != 15:
        raise ValueError("Supply 15 distinct positive squad player IDs")
    if not 1 <= len(scenarios) <= 5:
        raise ValueError("Supply 1–5 independent scenarios")
    _amount(bank_m)
    if free_transfers is not None and (type(free_transfers) is not int or not 0 <= free_transfers <= 5):
        raise ValueError("Remaining free_transfers must be 0–5 or unknown")
    if transfers_already_made is not None and (type(transfers_already_made) is not int or not 0 <= transfers_already_made <= 20):
        raise ValueError("transfers_already_made must be 0–20 or unknown")
    for scenario in scenarios:
        if not 1 <= len(scenario["moves"]) <= 15:
            raise ValueError("Each scenario requires 1–15 transfers")
        for move in scenario["moves"]:
            if not _id(move["out_id"]) or not _id(move["in_id"]):
                raise ValueError("Player IDs must be positive integers")
            _amount(move["selling_price_m"])


def evaluate(data, squad, scenarios, bank_m=None, free_transfers=None, transfers_already_made=None):
    validate_inputs(squad, scenarios, bank_m, free_transfers, transfers_already_made)
    catalog = {p["id"]: p for p in data["elements"]}
    positions = {p["id"]: p["singular_name_short"] for p in data["element_types"]}
    clubs = {t["id"]: t["short_name"] for t in data["teams"]}
    original = set(squad)
    bank = _amount(bank_m)
    def pos(i):
        return positions.get(catalog.get(i, {}).get("element_type"))
    def price(i):
        v = catalog.get(i, {}).get("now_cost")
        return v if type(v) is int and v >= 0 else None
    def describe(i):
        p = catalog.get(i, {})
        return {"player_id": i, "name": p.get("web_name"), "position": pos(i),
                "club": clubs.get(p.get("team")), "status": p.get("status")}
    rows = []
    for index, scenario in enumerate(scenarios, 1):
        moves = scenario["moves"]
        outs = [m["out_id"] for m in moves]
        ins = [m["in_id"] for m in moves]
        errors, warnings, unknown = [], [], []
        def err(code, **details):
            errors.append({"code": code, **details})
        def warn(code, **details):
            warnings.append({"code": code, **details})
        if len(set(outs)) != len(outs) or len(set(ins)) != len(ins):
            err("duplicate_transfer_player")
        if not set(outs) <= original:
            err("outgoing_not_owned", player_ids=sorted(set(outs) - original))
        if set(ins) & original:
            err("incoming_already_owned", player_ids=sorted(set(ins) & original))
        missing = sorted((original | set(ins) | set(outs)) - set(catalog))
        if missing:
            err("unknown_player_ids", player_ids=missing)
        final = (original - set(outs)) | set(ins)
        if len(final) != 15:
            err("invalid_final_squad_size", actual=len(final))
        if all(pos(i) in QUOTAS for i in final):
            counts = Counter(pos(i) for i in final)
            if dict(counts) != QUOTAS:
                err("invalid_position_quotas", actual=dict(counts), expected=QUOTAS)
        else:
            err("unknown_position")
        if any(catalog.get(i, {}).get("team") not in clubs for i in final):
            err("unknown_club")
        else:
            counts = Counter(catalog[i]["team"] for i in final)
            excess = [{"club_id": c, "club": clubs[c], "count": count}
                      for c, count in sorted(counts.items()) if count > 3]
            if excess:
                err("final_club_limit", clubs=excess)
        sale_values = [_amount(m["selling_price_m"]) for m in moves]
        costs = [price(i) for i in ins]
        proceeds = sum(sale_values) if all(v is not None for v in sale_values) else None
        spend = sum(costs) if all(v is not None for v in costs) else None
        after = bank + proceeds - spend if bank is not None and proceeds is not None and spend is not None else None
        if bank is None:
            unknown.append("bank")
        if proceeds is None:
            unknown.append("selling_prices")
        if spend is None:
            unknown.append("buy_prices")
        if after is not None and after < 0:
            err("insufficient_budget", shortfall_m=_money(-after))
        hit = 4 * max(0, len(moves) - free_transfers) if free_transfers is not None else None
        remaining = max(0, free_transfers - len(moves)) if free_transfers is not None else None
        if free_transfers is None:
            unknown.append("free_transfers")
        if transfers_already_made is None:
            unknown.append("transfers_already_made")
        elif transfers_already_made + len(moves) > 20:
            err("gameweek_transfer_limit", total=transfers_already_made + len(moves))
        for i in ins:
            if i in catalog and catalog[i].get("status") != "a":
                warn("incoming_availability_not_confirmed", player_id=i)
        rows.append({
            "scenario": index, "transfer_count": len(moves),
            "moves": [{"out": describe(m["out_id"]), "in": describe(m["in_id"]),
                       "selling_price_m": _money(sale), "buy_price_m": _money(cost)}
                      for m, sale, cost in zip(moves, sale_values, costs)],
            "resulting_squad": sorted(final),
            "sale_proceeds_m": _money(proceeds), "buy_cost_m": _money(spend),
            "bank_after_m": _money(after), "additional_hit_points": hit,
            "free_transfers_remaining": remaining, "break_even_points_gain": hit,
            "status": "invalid" if errors else "undetermined" if unknown else "feasible_under_assumptions",
            "unknown_inputs": unknown, "errors": errors, "warnings": warnings,
        })
    return {
        "mode": "normal_transfers", "input_source": "caller_supplied_unverified",
        "bank_before_m": _money(bank), "free_transfers_before": free_transfers,
        "transfers_already_made": transfers_already_made,
        "scenarios": rows, "submitted": False,
        "warnings": [
            "Scenarios are independent alternatives from the same initial squad, not sequential transactions.",
            "Normal in-season transfers only; no Wildcard, Free Hit, first-deadline or other special-rule simulation.",
            "Selling prices, bank and remaining free transfers are supplied by the caller and not verified. Buy prices use the current published catalog.",
            "The hit is additional to any prior deductions; break-even assumes other scoring and future transfer opportunities unchanged.",
            "Feasibility is conditional on the stated assumptions and final squad checks; no ownership, deadline or account submission verification.",
        ],
    }
