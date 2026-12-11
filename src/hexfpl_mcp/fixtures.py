"""Fixture intelligence using published FPL ratings, not predicted outcomes."""
from datetime import datetime, timezone
from typing import Literal

from .analytics import _club_ids
from .performance import number, timestamp

FixtureSort = Literal["average_fdr", "fixture_count", "easy_fixtures", "club"]


def validate_range(start_gameweek, n):
    if not 1 <= start_gameweek <= 38 or not 1 <= n <= 10 or start_gameweek + n - 1 > 38:
        raise ValueError("Choose a range of 1–10 gameweeks within GW1–38")


def difficulty(value):
    rating = number(value)
    return int(rating) if rating in (1, 2, 3, 4, 5) else None


def _unique(fixtures):
    # Identical duplicates are harmless; conflicting duplicates are ambiguous.
    unique = {}
    for f in fixtures:
        fid = f["id"]
        if fid in unique and unique[fid] != f:
            raise ValueError(f"Conflicting fixture records for ID {fid}")
        unique[fid] = f
    return list(unique.values())


def _sort_key(f):
    kickoff = timestamp(f.get("kickoff_time"))
    return (f.get("event") is None, f.get("event") or 0,
            kickoff is None, kickoff.timestamp() if kickoff else 0, f["id"])


def _status(f):
    if f.get("finished") is True:
        return "finished"
    if f.get("started") is True or f.get("finished_provisional") is True:
        return "started_or_provisional"
    if f.get("event") is None:
        return "unassigned_gameweek"
    if not f.get("kickoff_time"):
        return "kickoff_tbc"
    return "scheduled" if f.get("started") is False else "unknown"


def _fixture_card(f, teams):
    return {"id": f["id"], "gameweek": f.get("event"),
            "home": teams.get(f["team_h"]), "away": teams.get(f["team_a"]),
            "home_id": f["team_h"], "away_id": f["team_a"],
            "kickoff_utc": f.get("kickoff_time"),
            "home_fdr": difficulty(f.get("team_h_difficulty")),
            "away_fdr": difficulty(f.get("team_a_difficulty")),
            "finished": f.get("finished"), "status": _status(f)}


def fixture_list(data, fixtures, start_gameweek, n=1, clubs=None):
    """Backward-compatible match list with optional range and club filter."""
    validate_range(start_gameweek, n)
    selected = _club_ids(data, clubs)
    teams = {t["id"]: t["short_name"] for t in data["teams"]}
    result = [f for f in _unique(fixtures)
              if f.get("event") in range(start_gameweek, start_gameweek + n)
              and (selected is None or selected.intersection((f["team_h"], f["team_a"])))]
    return [_fixture_card(f, teams) for f in sorted(result, key=_sort_key)]


def chronological_fixture_list(data, fixtures, club_id, *, now=None):
    """Earliest published future kickoff(s), never infer unassigned/TBC dates."""
    now = datetime.now(timezone.utc) if now is None else now
    teams = {t["id"]: t["short_name"] for t in data["teams"]}
    pending, uncertain = [], 0
    for f in _unique(fixtures):
        if club_id not in (f["team_h"], f["team_a"]):
            continue
        if f.get("finished") is True or f.get("started") is True or f.get("finished_provisional") is True:
            continue
        kickoff = timestamp(f.get("kickoff_time"))
        if kickoff is None or kickoff < now or f.get("started") is not False:
            uncertain += 1
            continue
        pending.append((kickoff, f))
    warnings = []
    if uncertain:
        warnings.append("Some unfinished fixtures have unknown kickoff or status; earliest published future match may not be the actual next match.")
    if not pending:
        return [], "kickoff_unknown" if uncertain else "no_upcoming_fixture", warnings
    first = min(k for k, _ in pending)
    rows = [_fixture_card(f, teams) for k, f in sorted(pending, key=lambda x: (x[0], x[1]["id"])) if k == first]
    if any(f["gameweek"] is None for f in rows):
        warnings.append("Earliest published match has no assigned FPL gameweek.")
    return rows, "partial_schedule" if uncertain else "available", warnings


def _team_fixture(f, club_id, teams):
    home = f["team_h"] == club_id
    opponent = f["team_a"] if home else f["team_h"]
    return {"fixture_id": f["id"], "opponent_id": opponent,
            "opponent": teams.get(opponent), "venue": "H" if home else "A",
            "fdr": difficulty(f.get("team_h_difficulty" if home else "team_a_difficulty")),
            "kickoff_utc": f.get("kickoff_time"), "status": _status(f)}


def analyze_fixtures(data, fixtures, start_gameweek=None, n=5, clubs=None,
                     sort_by: FixtureSort = "average_fdr"):
    """Compare club schedules over the same published gameweek horizon."""
    if not 1 <= n <= 10:
        raise ValueError("n must be between 1 and 10")
    if sort_by not in ("average_fdr", "fixture_count", "easy_fixtures", "club"):
        raise ValueError("Unknown fixture sort metric")
    requested_n = n
    if start_gameweek is None:
        next_events = [e["id"] for e in data.get("events", []) if e.get("is_next") is True]
        if len(next_events) != 1:
            raise ValueError("No unique next gameweek; supply start_gameweek explicitly")
        start_gameweek = next_events[0]
        n = min(n, 39 - start_gameweek)
    validate_range(start_gameweek, n)
    weeks = list(range(start_gameweek, start_gameweek + n))
    selected = _club_ids(data, clubs)
    teams = {t["id"]: t["short_name"] for t in data["teams"]}
    fixture_rows = sorted(_unique(fixtures), key=_sort_key)
    rows = []
    for club_id, club in teams.items():
        if selected is not None and club_id not in selected:
            continue
        club_fixtures = [f for f in fixture_rows if club_id in (f["team_h"], f["team_a"])]
        unassigned = [_team_fixture(f, club_id, teams) for f in club_fixtures
                      if f.get("event") is None and f.get("finished") is not True]
        schedule = []
        for gw in weeks:
            matches = [_team_fixture(f, club_id, teams) for f in club_fixtures if f.get("event") == gw]
            count = len(matches)
            schedule.append({"gameweek": gw, "fixture_count": count,
                             "type": "blank" if count == 0 else "single" if count == 1 else "double" if count == 2 else "multiple",
                             "fixtures": matches})
        matches = [f for week in schedule for f in week["fixtures"]]
        ratings = [f["fdr"] for f in matches if f["fdr"] is not None]
        complete = bool(matches) and len(ratings) == len(matches)
        rows.append({"club_id": club_id, "club": club, "schedule": schedule,
                     "fixture_count": len(matches),
                     "home_count": sum(f["venue"] == "H" for f in matches),
                     "away_count": sum(f["venue"] == "A" for f in matches),
                     "blank_gameweeks": [w["gameweek"] for w in schedule if w["fixture_count"] == 0],
                     "double_gameweeks": [w["gameweek"] for w in schedule if w["fixture_count"] == 2],
                     "multiple_fixture_gameweeks": [w["gameweek"] for w in schedule if w["fixture_count"] >= 2],
                     "rated_fixture_count": len(ratings),
                     "average_fdr": round(sum(ratings) / len(ratings), 3) if complete else None,
                     "easy_fixtures": sum(r <= 2 for r in ratings) if complete else None,
                     "hard_fixtures": sum(r >= 4 for r in ratings) if complete else None,
                     "unassigned_fixtures": unassigned})
    rows.sort(key=lambda r: r["club_id"])
    if sort_by == "club":
        rows.sort(key=lambda r: r["club"])
    elif sort_by == "average_fdr":
        rows.sort(key=lambda r: (r["average_fdr"] is None, r["average_fdr"] or 0))
    else:
        rows.sort(key=lambda r: (r[sort_by] is None, -(r[sort_by] or 0)))
    warnings = ["Schedule is as published; blank and double gameweeks may change. "
                "Unassigned fixtures are not included in the selected horizon.",
                "FDR is ordinal and its fixture-weighted mean is a descriptive heuristic, not expected points. "
                "Compare fixture count and rating coverage separately."]
    if n != requested_n:
        warnings.append("Default horizon shortened at the end of the season.")
    if any(r["rated_fixture_count"] < r["fixture_count"] for r in rows):
        warnings.append("Some published FDR values are missing or invalid; affected summary metrics are null.")
    if any(r["unassigned_fixtures"] for r in rows):
        warnings.append("Some fixtures have no assigned gameweek; their future placement is unknown.")
    return {"start_gameweek": start_gameweek, "requested_n": requested_n,
            "gameweeks": weeks, "sort_by": sort_by, "clubs": rows, "warnings": warnings}
