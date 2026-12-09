"""Deterministic fixture-level player analysis; no prediction or imputation."""
from datetime import datetime, timezone
from math import isfinite
from typing import Literal

Window = Literal["gameweeks", "team_matches", "appearances"]
Venue = Literal["all", "home", "away"]
METRICS = {
    "minutes": "minutes",
    "points": "total_points",
    "starts": "starts",
    "goals": "goals_scored",
    "assists": "assists",
    "xg": "expected_goals",
    "xa": "expected_assists",
    "clean_sheets": "clean_sheets",
    "xgc": "expected_goals_conceded",
    "defensive_contributions": "defensive_contribution",
    "bonus": "bonus",
    "bps": "bps",
    "ict": "ict_index",
}
RATE_METRICS = ("points", "goals", "assists", "xg", "xa", "xgi", "xgc", "defensive_contributions")


def validate_window(window: Window, n: int, venue: Venue = "all") -> None:
    if window not in ("gameweeks", "team_matches", "appearances"):
        raise ValueError("Unknown window")
    if not 1 <= n <= 38:
        raise ValueError("n must be between 1 and 38")
    if venue not in ("all", "home", "away"):
        raise ValueError("Unknown venue")


def number(value):
    if value is None or isinstance(value, bool):
        return None
    try:
        parsed = float(value)
    except (TypeError, ValueError, OverflowError):
        return None
    return parsed if isfinite(parsed) else None


def timestamp(value):
    try:
        dt = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return dt if dt.tzinfo is not None else None
    except (TypeError, ValueError):
        return None


def aggregate(rows):
    """Strict totals; no silent partial sums. Empty sample is unavailable."""
    values = {name: [number(r.get(field)) for r in rows] for name, field in METRICS.items()}
    values["xgi"] = [x + a if x is not None and a is not None else None
                     for x, a in zip(values["xg"], values["xa"])]
    totals = {name: round(sum(v), 4) if v and all(x is not None for x in v) else None
              for name, v in values.items()}
    coverage = {name: {"known": sum(x is not None for x in v), "rows": len(rows)}
                for name, v in values.items()}
    mins = totals["minutes"]
    known_minutes = values["minutes"]
    appearances = (sum(x > 0 for x in known_minutes)
                   if all(x is not None for x in known_minutes) else None)
    rates = {name: round(totals[name] * 90 / mins, 4)
             if mins is not None and mins > 0 and totals[name] is not None else None
             for name in RATE_METRICS}
    per_appearance = {name: round(totals[name] / appearances, 4)
                      if appearances and totals[name] is not None else None
                      for name in RATE_METRICS}
    return {"fixture_rows": len(rows), "appearances": appearances,
            "zero_minute_rows": sum(x == 0 for x in known_minutes),
            "unknown_minute_rows": sum(x is None for x in known_minutes),
            "totals": totals, "per_90": rates, "per_appearance": per_appearance,
            "coverage": coverage}


def analyze(history, fixtures, events, team_id, window: Window = "gameweeks",
            n: int = 5, venue: Venue = "all"):
    """Select a time window first, then apply a venue filter to that window."""
    validate_window(window, n, venue)
    warnings = []
    completed = {f["id"]: f for f in fixtures if f.get("finished") is True}
    finished_gws = sorted({e["id"] for e in events if e.get("finished") is True})
    records = {}
    duplicates = set()
    missing_kickoff = 0
    for row in history:
        fid = row.get("fixture")
        if fid not in completed:
            continue
        f = completed[fid]
        if fid in records:
            duplicates.add(fid)
            continue
        kickoff = timestamp(f.get("kickoff_time") or row.get("kickoff_time"))
        if kickoff is None:
            missing_kickoff += 1
            continue
        records[fid] = (kickoff, fid, {**row, "fixture": fid, "round": f.get("event"),
                                       "kickoff_time": kickoff.isoformat()})
    for fid in duplicates:
        records.pop(fid, None)
    ordered = [r for _, _, r in sorted(records.values(), key=lambda item: item[:2])]
    if duplicates:
        warnings.append("Duplicate fixture history excluded.")
    if missing_kickoff:
        warnings.append("History rows without usable kickoff timestamps excluded.")
    selected_gws = finished_gws[-n:] if window == "gameweeks" else []
    if window == "gameweeks":
        selected = [r for r in ordered if r["round"] in selected_gws]
        units = len(selected_gws)
    elif window == "team_matches":
        selected = ordered[-n:]
        units = len(selected)
        warnings.append("Team-match window uses documented player fixture rows, including zero minutes; missing rows and historical club membership are not inferred.")
    else:
        selected = [r for r in ordered if (number(r.get("minutes")) or 0) > 0][-n:]
        units = len(selected)
        if any(number(r.get("minutes")) is None for r in ordered):
            warnings.append("Unknown-minute rows excluded from appearance window.")
    if units < n:
        warnings.append("Fewer eligible window units available than requested.")
    # Current-club fixtures are a coverage diagnostic only, not inferred historical membership.
    if window == "gameweeks":
        relevant = [f for f in completed.values() if f.get("event") in selected_gws]
    else:
        cutoff = timestamp(selected[0]["kickoff_time"]) if selected else None
        relevant = [f for f in completed.values()
                    if cutoff is not None and timestamp(f.get("kickoff_time")) is not None
                    and timestamp(f.get("kickoff_time")) >= cutoff]
    unmatched = sorted(f["id"] for f in relevant
                       if team_id in (f.get("team_h"), f.get("team_a"))
                       and f["id"] not in records)
    if unmatched:
        warnings.append("Some completed current-club fixtures lack usable history; possible transfer or missing data. They are not counted as zero minutes.")
    filtered = [r for r in selected if venue == "all" or
                r.get("was_home") is (venue == "home")]
    if venue != "all" and any(r.get("was_home") is None for r in selected):
        warnings.append("Unknown venue rows excluded from venue filter.")
    if any(number(r.get("minutes")) is None for r in filtered):
        warnings.append("Some fixture minutes are unknown.")
    return {"window": window, "requested_n": n, "available_units": units,
            "venue": venue, "completed_gameweeks": selected_gws,
            "window_fixture_ids": [r["fixture"] for r in selected],
            "included_fixture_ids": [r["fixture"] for r in filtered],
            "unmatched_current_club_fixture_ids": unmatched,
            "summary": aggregate(filtered),
            "splits": {name: aggregate([r for r in selected if r.get("was_home") is home])
                       for name, home in (("home", True), ("away", False))},
            "warnings": warnings}
