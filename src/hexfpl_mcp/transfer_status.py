"""Reconstruct free transfers at an open deadline under standard 2026/27 rules."""
from datetime import datetime, timezone

from .manager import money_m, validate_entry
from .performance import timestamp

MAX_FREE_TRANSFERS = 5
TRANSFER_CHIPS = {"wildcard", "freehit"}
OTHER_CHIPS = {"bboost", "3xc"}


def _week(value):
    return type(value) is int and 1 <= value <= 38


def _count(value):
    return type(value) is int and value >= 0


def manager_transfer_status(entry_id, data, profile, history, *, transfers_already_made=None, now=None):
    validate_entry(entry_id)
    if transfers_already_made is not None and (
            not _count(transfers_already_made) or transfers_already_made > 20):
        raise ValueError("transfers_already_made must be 0–20 or unknown")
    now = now or datetime.now(timezone.utc)
    if now.tzinfo is None:
        raise ValueError("now must be timezone aware")
    if profile.get("id") not in (None, entry_id):
        raise ValueError("Entry response does not match requested entry")
    warnings = ["Standard 2026/27 transfer rules: maximum five, Wildcard and Free Hit retain saved transfers.",
                "Public history cannot reveal confirmed transfers or an active chip after the last deadline.",
                "Remaining transfers and additional hits are conditional on ordinary transfers and caller-supplied count.",
                "Bank and squad value are last-deadline reports, not current funds or sale prices."]
    result = {"entry_id": entry_id, "open_gameweek": None, "last_locked_gameweek": None,
              "started_gameweek": profile.get("started_event") if _week(profile.get("started_event")) else None,
              "status": "unknown", "free_transfers_at_start": None,
              "caller_reported_transfers_already_made": transfers_already_made,
              "remaining_free_transfers_if_normal": None, "hit_points_so_far_if_normal": None,
              "bank_at_last_deadline_m": None, "team_value_at_last_deadline_m": None,
              "history_weeks": [], "chips_played": None,
              "provenance": {"source": "FPL bootstrap-static, entry and entry history",
                             "analyzed_at_utc": now.astimezone(timezone.utc).isoformat(),
                             "cache_max_age_seconds": 120,
                             "rules": "https://fantasy.premierleague.com/help/faqs"},
              "warnings": warnings}
    events = data.get("events")
    if not isinstance(events, list) or not events:
        warnings.append("Gameweek schedule unavailable.")
        return result
    deadlines = {}
    for event in events:
        if not isinstance(event, dict) or not _week(event.get("id")):
            warnings.append("Invalid gameweek schedule.")
            return result
        gw = event["id"]
        deadline = timestamp(event.get("deadline_time"))
        if deadline is None or gw in deadlines:
            warnings.append("Invalid or duplicate deadline.")
            return result
        deadlines[gw] = deadline
    ordered = sorted(deadlines)
    if ordered != list(range(1, 39)) or any(deadlines[a] >= deadlines[b] for a, b in zip(ordered, ordered[1:])):
        warnings.append("Incomplete or nonchronological season schedule.")
        return result
    opened = next((gw for gw in ordered if deadlines[gw] > now), None)
    last = max((gw for gw in ordered if deadlines[gw] <= now), default=None)
    result["open_gameweek"], result["last_locked_gameweek"] = opened, last
    if opened is None:
        result["status"] = "season_closed"
        return result
    first = result["started_gameweek"]
    if first is None or first > opened:
        warnings.append("Manager's first gameweek is unavailable or inconsistent.")
        return result
    if first == opened:
        result["status"] = "unlimited_first_deadline"
        return result
    rows, chips = history.get("current"), history.get("chips")
    if not isinstance(rows, list) or not isinstance(chips, list):
        warnings.append("Incomplete public history.")
        return result
    by_week, by_chip = {}, {}
    for row in rows:
        if not isinstance(row, dict) or not _week(row.get("event")) or row["event"] in by_week:
            warnings.append("Malformed or duplicate history row.")
            return result
        by_week[row["event"]] = row
    if set(by_week) != set(range(first, opened)):
        warnings.append("Public history does not cover every locked gameweek through the latest deadline.")
        return result
    for chip in chips:
        if not isinstance(chip, dict) or chip.get("event") not in by_week or chip["event"] in by_chip:
            warnings.append("Malformed, duplicate, or not-yet-public chip event.")
            return result
        name = chip.get("name")
        if name not in TRANSFER_CHIPS | OTHER_CHIPS or (chip["event"] == first and name in TRANSFER_CHIPS):
            warnings.append("Unrecognized or inconsistent chip history.")
            return result
        by_chip[chip["event"]] = name
    # In the opening gameweek transfers are unlimited; after its deadline one FT arrives.
    available = 0
    trace = []
    for gw in range(first, opened):
        row, chip = by_week[gw], by_chip.get(gw)
        spent = row.get("event_transfers")
        hit = row.get("event_transfers_cost")
        if not _count(spent) or not _count(hit):
            warnings.append("Transfer counts or costs are missing.")
            return result
        before = None if gw == first else available
        if gw == first:
            expected_hit = 0
            available = 1
        elif chip in TRANSFER_CHIPS:
            expected_hit = 0
        else:
            expected_hit = max(0, spent - available) * 4
            available = min(MAX_FREE_TRANSFERS, max(0, available - spent) + 1)
        # Detect special allocations/rule changes or inconsistent data instead of asserting an exact answer.
        if expected_hit != hit:
            warnings.append("Reported hits conflict with standard-rule reconstruction; count is unknown.")
            return result
        trace.append({"gameweek": gw, "chip": chip, "free_transfers_before": before,
                      "reported_transfers": spent, "reported_hit_points": hit,
                      "free_transfers_next": available})
    result.update(status="reconstructed_standard_rules", free_transfers_at_start=available,
                  history_weeks=trace, chips_played=[{"event": gw, "name": by_chip[gw]} for gw in sorted(by_chip)],
                  bank_at_last_deadline_m=money_m(by_week[last].get("bank")),
                  team_value_at_last_deadline_m=money_m(by_week[last].get("value")))
    if transfers_already_made is not None:
        result["remaining_free_transfers_if_normal"] = max(0, available - transfers_already_made)
        result["hit_points_so_far_if_normal"] = 4 * max(0, transfers_already_made - available)
    return result
