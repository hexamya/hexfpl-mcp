"""Public FPL entry snapshots; no authentication, writes or private account inference."""
from datetime import datetime, timezone

from .analytics import cards
from .performance import number


def validate_entry(entry_id):
    if isinstance(entry_id, bool) or not isinstance(entry_id, int) or entry_id < 1:
        raise ValueError("entry_id must be a positive integer")


def validate_gameweek(gameweek):
    if isinstance(gameweek, bool) or not isinstance(gameweek, int) or not 1 <= gameweek <= 38:
        raise ValueError("gameweek must be between 1 and 38")


def money_m(value):
    parsed = number(value)
    return round(parsed / 10, 3) if parsed is not None else None


def select(record, fields):
    return {key: record.get(key) for key in fields}


def provenance(endpoints):
    return {"source": "FPL public entry endpoints",
            "endpoints": endpoints,
            "analyzed_at_utc": datetime.now(timezone.utc).isoformat(),
            "cache_max_age_seconds": 120,
            "scope": "public reported snapshot, not authenticated account state",
            "note": "Analysis time is not upstream publication time."}


def normalize_profile(entry_id, data):
    validate_entry(entry_id)
    if data.get("id") is not None and data["id"] != entry_id:
        raise ValueError("Entry response does not match requested entry")
    return {"entry_id": entry_id, "team_name": data.get("name"),
            "overall_points": data.get("summary_overall_points"),
            "overall_rank": data.get("summary_overall_rank"),
            "gameweek_points": data.get("summary_event_points"),
            "gameweek_rank": data.get("summary_event_rank"),
            "current_event": data.get("current_event"),
            "started_event": data.get("started_event"),
            "last_deadline": {
                "bank_m": money_m(data.get("last_deadline_bank")),
                "team_value_m": money_m(data.get("last_deadline_value")),
                "total_transfers": data.get("last_deadline_total_transfers")},
            "provenance": provenance(["entry/{entry_id}/"]),
            "warnings": ["Financial values are last-deadline values, not current funds or selling prices.",
                         "Rank and points may be provisional. Private account data is not available."]}


def normalize_week(record):
    result = select(record, ("event", "points", "total_points", "rank", "overall_rank",
                             "percentile_rank", "event_transfers", "event_transfers_cost",
                             "points_on_bench"))
    result["bank_m"] = money_m(record.get("bank"))
    result["team_value_m"] = money_m(record.get("value"))
    return result


def normalize_team(entry_id, gameweek, payload, bootstrap):
    validate_entry(entry_id)
    validate_gameweek(gameweek)
    snapshot = payload.get("entry_history") or {}
    if snapshot.get("event") is not None and snapshot["event"] != gameweek:
        raise ValueError("Picks response does not match requested gameweek")
    catalog = {p["id"]: p for p in cards(bootstrap)}
    picks = payload.get("picks")
    if not isinstance(picks, list):
        raise ValueError("Picks unavailable for requested gameweek")
    warnings = ["Public locked gameweek picks, not the currently editable squad.",
                "Position 1–11 represents the reported starting order; multiplier and automatic substitutions are separate. Do not infer captaincy or starts from multiplier.",
                "Player club, availability, and list price are from the current-season catalog, not the historical deadline."]
    if len(picks) != 15:
        warnings.append("The reported squad does not contain 15 picks.")
    if len({p.get("element") for p in picks}) != len(picks):
        warnings.append("Duplicate player IDs in reported picks.")
    positions = [p.get("position") for p in picks]
    if len(positions) != 15 or set(positions) != set(range(1, 16)):
        warnings.append("Reported squad positions are incomplete or inconsistent.")
    missing = []
    players = []
    for pick in sorted(picks, key=lambda p: (p.get("position") is None, p.get("position") or 0)):
        pid = pick.get("element")
        player = catalog.get(pid)
        if player is None:
            missing.append(pid)
        pos = pick.get("position")
        players.append({"player_id": pid, "position": pos,
                        "reported_starting_xi": 1 <= pos <= 11 if isinstance(pos, int) and 1 <= pos <= 15 else None,
                        "multiplier": pick.get("multiplier"),
                        "is_captain": pick.get("is_captain"),
                        "is_vice_captain": pick.get("is_vice_captain"),
                        "current_catalog": select(player, ("name", "team", "team_id", "position", "price_m", "status", "ownership_pct")) if player is not None else None})
    if missing:
        warnings.append("Some picks are absent from the current player catalog; IDs retained.")
    event = next((e for e in bootstrap.get("events", []) if e.get("id") == gameweek), {})
    checked = event.get("data_checked")
    finished = event.get("finished")
    score_status = ("finished_and_checked" if finished is True and checked is True
                    else "provisional" if finished is False or checked is False
                    else "unknown")
    automatic = payload.get("automatic_subs")
    return {"entry_id": entry_id, "gameweek": gameweek,
            "snapshot_type": "public_locked_gameweek", "score_status": score_status,
            "active_chip": payload.get("active_chip"),
            "picks": players,
            "captain_ids": [p["player_id"] for p in players if p["is_captain"] is True],
            "vice_captain_ids": [p["player_id"] for p in players if p["is_vice_captain"] is True],
            "automatic_substitutions": [select(s, ("element_in", "element_out", "event")) for s in automatic] if isinstance(automatic, list) else None,
            "reported_gameweek": normalize_week(snapshot),
            "unknown_player_ids": missing,
            "provenance": provenance(["entry/{entry_id}/event/{gameweek}/picks/", "bootstrap-static/"]),
            "warnings": warnings}


def normalize_history(entry_id, payload, transfers=None, transfer_limit=50):
    validate_entry(entry_id)
    if not 1 <= transfer_limit <= 200:
        raise ValueError("transfer_limit must be between 1 and 200")
    raw_weeks = payload.get("current")
    raw_past = payload.get("past")
    raw_chips = payload.get("chips")
    weeks = sorted((normalize_week(w) for w in raw_weeks),
                   key=lambda w: (w["event"] is None, w["event"] or 0)) if isinstance(raw_weeks, list) else None
    warnings = ["Reported gameweek scores and ranks may be provisional; points and transfer costs are separate fields.",
                "History does not establish current free transfers or remaining chips.",
                "Past season records are summaries, not player-level historical data."]
    if weeks is None or raw_past is None or raw_chips is None:
        warnings.append("One or more history sections are unavailable.")
    transfer_log = None
    if transfers is not None:
        if not isinstance(transfers, list):
            raise ValueError("Unexpected transfer history response")
        ordered = sorted(transfers, key=lambda t: (t.get("event") or 0, t.get("time") or ""), reverse=True)
        transfer_log = {"reported_count": len(ordered), "returned_count": min(transfer_limit, len(ordered)),
                        "truncated": len(ordered) > transfer_limit,
                        "records": [{**select(t, ("event", "element_in", "element_out", "time")),
                                     "buy_price_m": money_m(t.get("element_in_cost")),
                                     "sell_price_m": money_m(t.get("element_out_cost"))}
                                    for t in ordered[:transfer_limit]]}
        warnings.append("Transfer prices are reported transaction-time values, not today's selling prices.")
    costs = [number(w["event_transfers_cost"]) for w in weeks] if weeks is not None else None
    counts = [number(w["event_transfers"]) for w in weeks] if weeks is not None else None
    return {"entry_id": entry_id, "gameweeks": weeks,
            "reported_gameweek_count": len(weeks) if weeks is not None else None,
            "reported_transfer_cost": sum(costs) if costs is not None and all(c is not None for c in costs) else None,
            "reported_transfer_count": sum(counts) if counts is not None and all(c is not None for c in counts) else None,
            "past_seasons": [select(s, ("season_name", "total_points", "rank")) for s in raw_past] if isinstance(raw_past, list) else None,
            "chips_played": [select(c, ("name", "event")) for c in raw_chips] if isinstance(raw_chips, list) else None,
            "transfer_log": transfer_log,
            "provenance": provenance(["entry/{entry_id}/history/"] + (["entry/{entry_id}/transfers/"] if transfers is not None else [])),
            "warnings": warnings}
