"""Explainable captain research, using observations rather than predicted points."""
from statistics import median, pstdev
from typing import Literal

from .analytics import cards
from .fixtures import analyze_fixtures
from .performance import analyze, number

CaptainMetric = Literal["points_per_fixture", "points_per_90", "xgi_per_90", "haul_rate_pct"]


def validate_candidates(player_ids, n, min_minutes, rank_by):
    if not 2 <= len(player_ids) <= 8 or len(set(player_ids)) != len(player_ids) or any(
        type(i) is not int or i < 1 for i in player_ids
    ):
        raise ValueError("Supply 2–8 distinct positive player IDs")
    if type(n) is not int or not 1 <= n <= 10:
        raise ValueError("n must be between 1 and 10")
    if type(min_minutes) is not int or not 0 <= min_minutes <= 3600:
        raise ValueError("min_minutes must be between 0 and 3600")
    if rank_by not in ("points_per_fixture", "points_per_90", "xgi_per_90", "haul_rate_pct"):
        raise ValueError("Unknown captain ranking metric")


def next_event(data):
    events = [e for e in data.get("events", []) if e.get("is_next") is True]
    if len(events) != 1 or type(events[0].get("id")) is not int or not 1 <= events[0]["id"] <= 38:
        raise ValueError("No unique upcoming gameweek")
    if events[0].get("finished") is True:
        raise ValueError("Upcoming gameweek is already marked finished")
    return events[0]


def assess(data, fixtures, histories, player_ids, n=5, min_minutes=270,
           rank_by: CaptainMetric = "points_per_fixture"):
    validate_candidates(player_ids, n, min_minutes, rank_by)
    event = next_event(data)
    gw = event["id"]
    catalog = {p["id"]: p for p in cards(data)}
    if any(i not in catalog for i in player_ids):
        raise ValueError("Unknown current-season player ID")
    clubs = sorted({catalog[i]["team_id"] for i in player_ids})
    schedules = analyze_fixtures(data, fixtures, gw, 1, [str(c) for c in clubs])
    by_club = {row["club_id"]: row for row in schedules["clubs"]}
    # Only completed rounds before the next gameweek. Not a historical backtest.
    past_events = [e for e in data["events"] if e["id"] < gw]
    past_fixtures = [f for f in fixtures if f.get("event") is not None and f["event"] < gw]
    candidates = []
    for pid in player_ids:
        p = catalog[pid]
        if pid not in histories or not isinstance(histories[pid], list):
            raise ValueError("Missing player history")
        history = histories[pid]
        recent = analyze(history, past_fixtures, past_events, p["team_id"], "gameweeks", n)
        summary = recent["summary"]
        selected = set(recent["included_fixture_ids"])
        scores = [number(r.get("total_points")) for r in history if r.get("fixture") in selected]
        complete = bool(scores) and len(scores) == len(selected) and all(s is not None for s in scores)
        observed = {
            "points_per_fixture": round(sum(scores) / len(scores), 4) if complete else None,
            "median_points": round(median(scores), 4) if complete else None,
            "points_stddev": round(pstdev(scores), 4) if complete else None,
            "haul_rate_pct": round(100 * sum(s >= 10 for s in scores) / len(scores), 4) if complete else None,
            "low_return_rate_pct": round(100 * sum(s <= 2 for s in scores) / len(scores), 4) if complete else None,
            "points_per_90": summary["per_90"]["points"],
            "xgi_per_90": summary["per_90"]["xgi"],
        }
        schedule = by_club[p["team_id"]]
        fixtures_next = schedule["schedule"][0]["fixtures"]
        exclusions = []
        if not fixtures_next:
            exclusions.append("no_assigned_fixture")
        if any(f["status"] in ("finished", "started_or_provisional") for f in fixtures_next):
            exclusions.append("target_fixture_already_started")
        if p["status"] != "a":
            exclusions.append("not_marked_available")
        mins = summary["totals"]["minutes"]
        if mins is None or mins < min_minutes or mins <= 0:
            exclusions.append("insufficient_known_minutes")
        if recent["unmatched_current_club_fixture_ids"]:
            exclusions.append("incomplete_current_club_history")
        if not complete or observed[rank_by] is None:
            exclusions.append("missing_ranking_data")
        candidates.append({
            "player": p, "recent": recent, "observed": observed,
            "next_fixtures": fixtures_next, "fixture_count": schedule["fixture_count"],
            "average_fdr": schedule["average_fdr"],
            "unassigned_fixture_count": len(schedule["unassigned_fixtures"]),
            "rank_eligible": not exclusions, "exclusions": exclusions,
            "rank": None,
        })
    # Published difficulty and ownership remain evidence, not arbitrary scoring weights.
    candidates.sort(key=lambda c: (not c["rank_eligible"],
                                   -(c["observed"][rank_by] or 0) if c["rank_eligible"] else 0,
                                   c["player"]["id"]))
    last_value, last_rank = None, None
    for index, row in enumerate(candidates, 1):
        if row["rank_eligible"]:
            value = row["observed"][rank_by]
            if last_rank is None or value != last_value:
                last_rank = index
            row["rank"] = last_rank
            last_value = value
    return {
        "gameweek": gw, "deadline_utc": event.get("deadline_time"),
        "requested_n": n, "min_minutes": min_minutes, "rank_by": rank_by,
        "candidates": candidates,
        "method": "descriptive_historical_ranking",
        "warnings": [
            "Ranks use one selected historical metric, not predicted captain points. Upcoming fixture count and FDR are separate evidence.",
            "Rates use documented completed fixture rows, including zero-minute rows; a haul means at least 10 points in one fixture, not one gameweek.",
            "Current status is not a guarantee of starting. Blanks, doubles and unassigned fixtures may change.",
            "Incomplete history for the current club may reflect a real-world transfer. Excluded players remain visible.",
            "No captain multiplier, ownership leverage, calibrated risk probability or automatic captain selection.",
        ],
    }
