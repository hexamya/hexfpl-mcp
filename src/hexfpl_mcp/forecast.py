"""Offline point-in-time baseline forecasts, not a calibrated or validated xP model."""
from datetime import datetime, timezone
import re

from .performance import timestamp

MODEL_VERSION = "linear_recency_v1"
MAX_PLAYERS = 200
MAX_HISTORY = 60


def _positive_id(value):
    return type(value) is int and 0 < value <= 10**12


def _time(value, label):
    dt = timestamp(value) if isinstance(value, str) and len(value) <= 40 else None
    if dt is None:
        raise ValueError(f"Invalid timezone-aware {label}")
    return dt.astimezone(timezone.utc)


def predict(snapshot, window=5, min_history=3, *, now=None):
    """Use only caller-attested pre-deadline data, never query a mutable live catalog."""
    if type(window) is not int or type(min_history) is not int or not 1 <= min_history <= window <= 20:
        raise ValueError("Require 1 <= min_history <= window <= 20")
    season = snapshot["season"]
    if not isinstance(season, str) or not re.fullmatch(r"[0-9]{4}/[0-9]{2}", season) or int(season[5:]) != (int(season[:4])+1)%100:
        raise ValueError("Season must be YYYY/YY")
    gw = snapshot["target_gameweek"]
    if type(gw) is not int or not 1 <= gw <= 38:
        raise ValueError("Target gameweek must be 1–38")
    cutoff = _time(snapshot["as_of_utc"], "snapshot time")
    deadline = _time(snapshot["deadline_utc"], "deadline")
    if cutoff >= deadline or cutoff > (now or datetime.now(timezone.utc)):
        raise ValueError("Snapshot must be captured before deadline and not in the future")
    players = snapshot["players"]
    if not 1 <= len(players) <= MAX_PLAYERS:
        raise ValueError("Supply 1–200 players")
    ids = [p["player_id"] for p in players]
    if any(not _positive_id(i) for i in ids) or len(set(ids)) != len(ids):
        raise ValueError("Distinct positive player IDs required")
    results = []
    for p in sorted(players, key=lambda p:p["player_id"]):
        complete = p["history_complete"]
        if type(complete) is not bool:
            raise ValueError("history_complete must be boolean")
        target_ids = p["target_fixture_ids"]
        if target_ids is not None and (len(target_ids) > 5 or any(not _positive_id(i) for i in target_ids)
                                       or len(set(target_ids)) != len(target_ids)):
            raise ValueError("Target fixtures must be 0–5 distinct IDs or null")
        if len(p["history"]) > MAX_HISTORY:
            raise ValueError("At most 60 historical fixture rows per player")
        seen, rows = set(), []
        for row in p["history"]:
            fid, event = row["fixture_id"], row["gameweek"]
            if not _positive_id(fid) or fid in seen:
                raise ValueError("Invalid or duplicate history fixture ID")
            seen.add(fid)
            if type(event) is not int or not 1 <= event < gw:
                raise ValueError("History must belong to a gameweek before the target")
            kickoff = _time(row["kickoff_utc"], "history kickoff")
            available = _time(row["available_at_utc"], "history availability")
            if not kickoff < available <= cutoff:
                raise ValueError("History must be available at snapshot time, after kickoff")
            points, minutes = row["points"], row["minutes"]
            if points is not None and (type(points) is not int or not -1000 <= points <= 1000):
                raise ValueError("Points must be integer or null")
            if minutes is not None and (type(minutes) is not int or not 0 <= minutes <= 130):
                raise ValueError("Minutes must be 0–130 or null")
            rows.append((kickoff, fid, points, minutes))
        if target_ids is not None and seen.intersection(target_ids):
            raise ValueError("Target and history fixture IDs must not overlap")
        sample = sorted(rows, key=lambda r:(r[0],r[1]))[-window:]
        k = len(sample)
        count = None if target_ids is None else len(target_ids)
        mean = weighted = forecast = baseline = None
        reasons = []
        if not complete:
            reasons.append("history_coverage_unconfirmed")
        if k < min_history:
            reasons.append("insufficient_history")
        if any(r[2] is None for r in sample):
            reasons.append("missing_points")
        if count is None:
            reasons.append("target_schedule_unknown")
        if not reasons:
            points = [r[2] for r in sample]
            mean = sum(points)/k
            weighted = sum(i*v for i,v in enumerate(points,1))/(k*(k+1)/2)
            forecast, baseline = round(count*weighted,4), round(count*mean,4)
        # A declared complete, empty target schedule has zero match points,
        # independent of historical coverage. It is conditional on that schedule.
        if count == 0:
            forecast = baseline = 0.0
            status = "scheduled_blank"
        else:
            status = "estimated" if forecast is not None else "unavailable"
        results.append({
            "player_id":p["player_id"], "status":status, "reasons":reasons,
            "target_fixture_count":count, "history_complete":complete,
            "sample_size":k, "training_fixture_ids":[r[1] for r in sample],
            "known_minutes":sum(r[3] for r in sample) if sample and all(r[3] is not None for r in sample) else None,
            "mean_points_per_fixture":round(mean,4) if mean is not None else None,
            "weighted_points_per_fixture":round(weighted,4) if weighted is not None else None,
            "estimated_points":forecast, "baseline_points":baseline,
        })
    return {
        "model":MODEL_VERSION, "baseline":"unweighted_mean_v1",
        "season":season, "target_gameweek":gw,
        "as_of_utc":cutoff.isoformat(), "deadline_utc":deadline.isoformat(),
        "window":window, "min_history":min_history,
        "data_source":"caller_supplied_unverified_snapshot",
        "historically_validated":False,
        "predictions":results,
        "score_candidates":[{"player_id":r["player_id"],"score":r["estimated_points"]}
                            for r in results if r["estimated_points"] is not None],
        "warnings":[
            "Experimental conditional estimates, not calibrated expected points or measured predictive accuracy.",
            "Timestamps and schedule/history completeness are caller attestations, not independently verified; retrospective leakage cannot be ruled out.",
            "Historical rows should represent final player fixture points known at capture, including documented nonappearances. Missing rows are not inferred as zero.",
            "Each assigned target fixture gets the same historical mean; opponent strength, injuries, expected minutes, transfers, correlation and schedule changes are not modeled.",
            "Optimizer candidates omit unavailable estimates. Do not fill missing scores with zero; use only season-matched IDs and verify coverage before optimizing.",
        ],
    }
