"""Read-only, current-season market intelligence from published FPL data."""
from datetime import datetime, timezone
from typing import Literal

from .performance import number, timestamp
from .manager import money_m, validate_entry
from .analytics import Position

RiskCategory = Literal["suspension_risk", "loan_ineligible", "suspended", "injured",
                       "doubtful", "unavailable", "not_in_squad", "price_locked"]
RISK_CATEGORIES = set(RiskCategory.__args__)
STATUS_RISKS = {"s": "suspended", "i": "injured", "d": "doubtful",
                "u": "unavailable", "n": "not_in_squad"}


def _integer(value):
    n = number(value)
    return int(n) if n is not None and n >= 0 and n.is_integer() else None


def _price(value):
    n = _integer(value)
    return money_m(n) if n is not None else None


def _utc(value):
    parsed = timestamp(value)
    return parsed.astimezone(timezone.utc) if parsed is not None else None


def _now(now):
    if now is None:
        return datetime.now(timezone.utc)
    if now.tzinfo is None:
        raise ValueError("now must be timezone aware")
    return now.astimezone(timezone.utc)


def provenance(now, source="FPL bootstrap-static"):
    return {"source": source, "analyzed_at_utc": now.isoformat(),
            "cache_max_age_seconds": 120,
            "note": "Analysis time is not the upstream publication time."}


def _selection(data, player_ids, position, limit):
    if type(limit) is not int or not 1 <= limit <= 100:
        raise ValueError("limit must be 1–100 per list")
    if position is not None and position not in Position.__args__:
        raise ValueError("Unknown position")
    if player_ids is not None:
        if not 1 <= len(player_ids) <= 100:
            raise ValueError("Supply 1–100 player IDs")
        for pid in player_ids:
            validate_entry(pid)
        if len(set(player_ids)) != len(player_ids):
            raise ValueError("Duplicate player IDs")
    elements = data.get("elements")
    if not isinstance(elements, list):
        raise ValueError("Player catalog unavailable")
    players = {p["id"]: p for p in elements}
    if player_ids is not None and set(player_ids) - players.keys():
        raise ValueError("Unknown player IDs: " + str(sorted(set(player_ids) - players.keys())))
    teams = {t["id"]: t["short_name"] for t in data.get("teams", [])}
    positions = {t["id"]: t["singular_name_short"] for t in data.get("element_types", [])}
    for p in players.values():
        pos = positions.get(p.get("element_type"))
        if player_ids is not None and p["id"] not in player_ids:
            continue
        if position is not None and pos != position:
            continue
        yield p, {"player_id": p["id"], "name": p.get("web_name"),
                  "team": teams.get(p.get("team")), "position": pos,
                  "price_m": _price(p.get("now_cost")),
                  "ownership_pct": number(p.get("selected_by_percent"))}


def price_predictions(data, *, horizon=0, player_ids=None, position=None,
                      min_progress_pct=None, limit=30, now=None):
    """horizon 0 = next published future price deadline; indices are never re-numbered."""
    now = _now(now)
    if type(horizon) is not int or not 0 <= horizon <= 14:
        raise ValueError("horizon must be 0–14")
    threshold = 99.0 if min_progress_pct is None else number(min_progress_pct)
    if threshold is None or not 0 <= threshold <= 100:
        raise ValueError("min_progress_pct must be 0–100")
    settings = ((data.get("game_config") or {}).get("settings") or {})
    raw_deadlines = settings.get("price_change_deadlines")
    deadlines = [_utc(d) for d in raw_deadlines] if isinstance(raw_deadlines, list) else []
    # An invalid timestamp could correspond to the next deadline. Do not silently skip it.
    future = [i for i, d in enumerate(deadlines) if d is not None and d > now]
    offset = None
    if deadlines and all(d is not None for d in deadlines) and all(
            a < b for a, b in zip(deadlines, deadlines[1:])) and len(future) > horizon:
        offset = future[horizon]
    deadline = deadlines[offset] if offset is not None else None
    rows, rises, falls, locked, unknown = [], [], [], [], []
    selected = list(_selection(data, player_ids, position, limit))
    for p, identity in selected:
        projected = None
        projections = p.get("price_change_projections")
        if offset is not None and isinstance(projections, list):
            matches = [r for r in projections if isinstance(r, dict) and
                       type(r.get("offset")) is int and r["offset"] == offset]
            if len(matches) == 1:
                projected = number(matches[0].get("projected_percent"))
        lock = _utc(p.get("price_change_locked_until"))
        # Explicit malformed locks are uncertain, not "unlocked".
        lock_known = "price_change_locked_until" in p and (
            p["price_change_locked_until"] is None or lock is not None)
        calibrating = p.get("price_change_calibrating")
        calibrating = calibrating if type(calibrating) is bool else None
        is_locked = lock is not None and deadline is not None and lock > deadline
        if is_locked:
            state = "locked"
        elif projected is None or deadline is None or not lock_known:
            state = "unknown"
        elif calibrating is True:
            state = "calibrating"
        elif abs(projected) >= 100:
            state = "threshold_reached"
        elif abs(projected) >= threshold and projected != 0:
            state = "near_threshold"
        else:
            state = "below_threshold"
        row = {**identity, "current_progress_pct": number(p.get("price_change_percent")),
               "projected_progress_pct": projected, "net_transfers_per_hour":
               number(p.get("price_change_hourly_rate")), "locked_until_utc":
               lock.isoformat() if lock is not None else None, "calibrating": calibrating,
               "state": state,
               "direction": ("rise" if projected > 0 else "fall" if projected < 0 else "flat")
               if projected is not None else None}
        rows.append(row)
        if state == "locked":
            locked.append(row)
        elif state in ("unknown", "calibrating"):
            unknown.append(row)
        elif projected != 0 and abs(projected) >= threshold:
            (rises if projected > 0 else falls).append(row)
    def order(row):
        return (-abs(row["projected_progress_pct"] or 0), row["player_id"])
    rises.sort(key=order)
    falls.sort(key=order)
    # Explicit player queries report all states, even if below threshold.
    requested = sorted(rows, key=lambda r: r["player_id"])[:limit] if player_ids is not None else []
    return {"deadline_utc": deadline.isoformat() if deadline is not None else None,
            "projection_offset": offset, "horizon": horizon, "threshold_pct": threshold,
            "data_status": "available" if deadline is not None and len(unknown) < len(rows)
            else "unavailable", "players_considered": len(rows),
            "rise_count": len(rises), "fall_count": len(falls), "locked_count": len(locked),
            "unknown_or_calibrating_count": len(unknown),
            "rises": rises[:limit], "falls": falls[:limit], "requested_players": requested,
            "provenance": provenance(now),
            "warnings": ["Projected progress is not a probability or a guarantee of change.",
                         "Missing projections, uncertain locks and calibrating players are not predicted movers.",
                         "A horizon selects a published future price deadline, not a local calendar night."]}


def price_history(data, player_id, summary, *, limit=100, now=None):
    now = _now(now)
    validate_entry(player_id)
    selected = list(_selection(data, [player_id], None, limit))
    p, identity = selected[0]
    history = summary.get("history")
    rows = []
    invalid = 0
    if isinstance(history, list):
        for row in history:
            if not isinstance(row, dict):
                invalid += 1
                continue
            fixture, gw, kickoff = _integer(row.get("fixture")), _integer(row.get("round")), _utc(row.get("kickoff_time"))
            if not fixture or gw is None or not 1 <= gw <= 38 or kickoff is None or kickoff > now:
                invalid += 1
                continue
            rows.append({"fixture_id": fixture, "gameweek": gw, "kickoff_utc": kickoff.isoformat(),
                         "reported_price_m": _price(row.get("value"))})
    # Conflicting duplicate fixtures are not a trustworthy time series.
    counts = {}
    for row in rows:
        counts[row["fixture_id"]] = counts.get(row["fixture_id"], 0) + 1
    invalid += sum(count for count in counts.values() if count > 1)
    rows = [r for r in rows if counts[r["fixture_id"]] == 1]
    rows.sort(key=lambda r: (r["kickoff_utc"], r["fixture_id"]))
    return {"player": identity, "season_price_change_m": money_m(p.get("cost_change_start")),
            "event_price_change_m": money_m(p.get("cost_change_event")),
            "history_status": "available" if rows and any(r["reported_price_m"] is not None for r in rows)
            else "empty" if isinstance(history, list) and not history else "unavailable",
            "observations": rows[-limit:], "observation_count": len(rows),
            "missing_price_count": sum(r["reported_price_m"] is None for r in rows),
            "excluded_row_count": invalid, "truncated": len(rows) > limit,
            "provenance": provenance(now, "FPL bootstrap-static and element-summary"),
            "warnings": ["Values are fixture-history observations, not daily price-change records.",
                         "Kickoff timestamps identify fixtures, not the time when a price changed."]}


def transfer_market(data, *, player_ids=None, position=None, limit=10, now=None):
    now = _now(now)
    rows = []
    for p, identity in _selection(data, player_ids, position, limit):
        incoming, outgoing = _integer(p.get("transfers_in_event")), _integer(p.get("transfers_out_event"))
        rows.append({**identity, "transfers_in_event": incoming, "transfers_out_event": outgoing,
                     "net_transfers_event": incoming - outgoing if incoming is not None and outgoing is not None else None,
                     "transfers_in_season": _integer(p.get("transfers_in")),
                     "transfers_out_season": _integer(p.get("transfers_out"))})
    def rank(field, descending=True, positive=False):
        known = [r for r in rows if r[field] is not None and
                 (not positive or (r[field] > 0 if descending else r[field] < 0))]
        return sorted(known, key=lambda r: ((-1 if descending else 1)*r[field], r["player_id"]))[:limit]
    return {"players_considered": len(rows),
            "known_in_count": sum(r["transfers_in_event"] is not None for r in rows),
            "known_out_count": sum(r["transfers_out_event"] is not None for r in rows),
            "known_net_count": sum(r["net_transfers_event"] is not None for r in rows),
            "most_bought": rank("transfers_in_event"), "most_sold": rank("transfers_out_event"),
            "net_in": rank("net_transfers_event", positive=True),
            "net_out": rank("net_transfers_event", False, positive=True),
            "requested_players": sorted(rows, key=lambda r: r["player_id"])[:limit] if player_ids is not None else [],
            "provenance": provenance(now),
            "warnings": ["Event transfer counters are published FPL snapshot fields, not rolling 24-hour totals.",
                         "Unknown counters are not treated as zero."]}


def player_risks(data, *, player_ids=None, position=None, categories=None, limit=30, now=None):
    now = _now(now)
    if categories is not None and (not categories or len(categories) > len(RISK_CATEGORIES)
                                   or not set(categories) <= RISK_CATEGORIES
                                   or len(set(categories)) != len(categories)):
        raise ValueError("Invalid risk categories")
    wanted = set(categories) if categories is not None else RISK_CATEGORIES
    rows = []
    total = known = 0
    for p, identity in _selection(data, player_ids, position, limit):
        total += 1
        status = p.get("status")
        raw = p.get("scout_risks")
        scout_known = isinstance(raw, list) and all(isinstance(r, dict) and
                            isinstance(r.get("property"), str) for r in raw)
        props = sorted({r["property"] for r in raw}) if scout_known else None
        lock = _utc(p.get("price_change_locked_until"))
        lock_known = "price_change_locked_until" in p and (p["price_change_locked_until"] is None or lock is not None)
        categories_found = set(props or []) & RISK_CATEGORIES
        if status in STATUS_RISKS:
            categories_found.add(STATUS_RISKS[status])
        if lock is not None and lock > now:
            categories_found.add("price_locked")
        coverage = status in {"a", *STATUS_RISKS} and scout_known and lock_known
        known += coverage
        matched = sorted(categories_found & wanted)
        if matched or (player_ids is not None and categories is None):
            chance = _integer(p.get("chance_of_playing_next_round"))
            rows.append({**identity, "status": status, "risk_categories": sorted(categories_found),
                         "matched_categories": matched, "scout_risk_properties": props,
                         "risk_data_complete": coverage, "news": p.get("news"),
                         "chance_of_playing_next_round_pct": chance if chance is not None and chance <= 100 else None,
                         "locked_until_utc": lock.isoformat() if lock is not None and lock > now else None})
    rows.sort(key=lambda r: (r["ownership_pct"] is None, -(r["ownership_pct"] or 0), r["player_id"]))
    return {"players_considered": total, "players_with_complete_risk_data": known,
            "matched_count": len(rows), "players": rows[:limit], "truncated": len(rows) > limit,
            "provenance": provenance(now),
            "warnings": ["FPL status, news and scout risk flags are reported data, not verified medical or disciplinary forecasts.",
                         "No reported flag does not establish that a player is safe."]}
