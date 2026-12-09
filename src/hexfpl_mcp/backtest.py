"""Chronological, paired offline evaluation of fixed point-in-time baselines."""
import argparse
import hashlib
from importlib.metadata import version, PackageNotFoundError
import json
from datetime import datetime, timezone
from math import sqrt
from pathlib import Path

from .forecast import predict, _time, _positive_id, MODEL_VERSION

MAX_FILE_BYTES = 64 * 1024 * 1024


def _metrics(pairs, index):
    if not pairs:
        return {"n": 0, "mae": None, "rmse": None, "bias": None}
    errors = [p[index] - p[2] for p in pairs]
    n = len(errors)
    return {"n": n, "mae": round(sum(abs(e) for e in errors)/n, 6),
            "rmse": round(sqrt(sum(e*e for e in errors)/n), 6),
            "bias": round(sum(errors)/n, 6)}


def _summary(rows):
    paired = [(r["estimate"], r["baseline"], r["actual"]) for r in rows
              if r["estimate"] is not None and r["baseline"] is not None and r["actual"] is not None]
    n = len(rows)
    predicted = sum(r["estimate"] is not None and r["baseline"] is not None for r in rows)
    observed = sum(r["actual"] is not None for r in rows)
    model = _metrics(paired, 0)
    baseline = _metrics(paired, 1)
    # Compute relative skill from unrounded errors.
    baseline_abs = sum(abs(b-a) for _,b,a in paired)
    skill = 100*(1-sum(abs(m-a) for m,_,a in paired)/baseline_abs) if baseline_abs else None
    return {"requested": n, "predicted": predicted, "observed": observed,
            "paired": len(paired), "missing_prediction": n-predicted,
            "missing_outcome": n-observed,
            "prediction_coverage_pct": round(100*predicted/n, 4) if n else None,
            "paired_coverage_pct": round(100*len(paired)/n, 4) if n else None,
            "linear_recency_v1": model, "unweighted_mean_v1": baseline,
            "mae_skill_pct": round(skill,6) if skill is not None else None}


def evaluate(snapshots, outcome_data, window=5, min_history=3, *, now=None):
    """One season, one frozen snapshot per target round, fixed hyperparameters.

    All forecasts are computed before outcomes are joined. This does not verify
    caller attestations or establish historical data provenance.
    """
    now = now or datetime.now(timezone.utc)
    if not isinstance(snapshots, list) or not 1 <= len(snapshots) <= 38:
        raise ValueError("Supply 1–38 snapshots from one season")
    forecasts = []
    for s in snapshots:
        forecasts.append(predict(s, window, min_history, now=now))
    season = forecasts[0]["season"]
    if any(p["season"] != season for p in forecasts):
        raise ValueError("Evaluate one season per run")
    forecasts.sort(key=lambda p:p["target_gameweek"])
    rounds = [p["target_gameweek"] for p in forecasts]
    if len(set(rounds)) != len(rounds):
        raise ValueError("Only one snapshot per target gameweek is permitted")
    deadlines = [_time(p["deadline_utc"], "deadline") for p in forecasts]
    captures = [_time(p["as_of_utc"], "snapshot time") for p in forecasts]
    if any(a >= b for a,b in zip(deadlines,deadlines[1:])) or any(a >= b for a,b in zip(captures,captures[1:])):
        raise ValueError("Snapshot times and deadlines must increase with gameweeks")
    if any(d >= now for d in deadlines):
        raise ValueError("Historical target deadlines must be in the past")
    by_round = dict(zip(rounds, deadlines))
    if outcome_data["season"] != season:
        raise ValueError("Outcome season does not match snapshots")
    outcomes = outcome_data["outcomes"]
    if not isinstance(outcomes, list) or len(outcomes) > 40000:
        raise ValueError("At most 40000 outcome records")
    actuals = {}
    for row in outcomes:
        gw, pid = row["gameweek"], row["player_id"]
        if type(gw) is not int or gw not in by_round or not _positive_id(pid):
            raise ValueError("Outcome must refer to an evaluated gameweek and valid player ID")
        key = (gw,pid)
        if key in actuals:
            raise ValueError("Duplicate outcome for player/gameweek")
        final = _time(row["finalized_at_utc"], "outcome finalization")
        if not by_round[gw] < final <= now:
            raise ValueError("Outcome must be finalized after its deadline and not in the future")
        points = row["points"]
        if type(points) is not int or not -5000 <= points <= 5000:
            raise ValueError("Final gameweek points must be integer; omit unknown outcomes")
        actuals[key] = points
    rows = []
    for f in forecasts:
        gw = f["target_gameweek"]
        for p in f["predictions"]:
            rows.append({"gameweek":gw, "player_id":p["player_id"],
                         "target_fixture_count":p["target_fixture_count"],
                         "prediction_status":p["status"],
                         "estimate":p["estimated_points"], "baseline":p["baseline_points"],
                         "actual":actuals.get((gw,p["player_id"]))})
    keys = {(r["gameweek"],r["player_id"]) for r in rows}
    return {"season":season, "method":"fixed_parameter_walk_forward_replay",
            "model":MODEL_VERSION, "baseline":"unweighted_mean_v1",
            "window":window, "min_history":min_history,
            "data_source":"caller_supplied_unverified_snapshots_and_outcomes",
            "historical_provenance_verified":False,
            "gameweeks":rounds, "overall":_summary(rows),
            "by_gameweek":[{"gameweek":gw, **_summary([r for r in rows if r["gameweek"]==gw])}
                           for gw in rounds],
            "by_scheduled_fixture_count":[{"fixture_count":count, **_summary([r for r in rows if r["target_fixture_count"]==count])}
                                          for count in (0,1,2,3,4,5,None) if any(r["target_fixture_count"]==count for r in rows)],
            "ignored_outcomes":len(set(actuals)-keys), "predictions":rows,
            "warnings":[
                "Both models scored on identical player/gameweek pairs with both predictions and final outcomes; missing pairs are not zero-filled.",
                "Metrics are micro-averaged over paired player/gameweeks, not equally weighted rounds. Bias = prediction minus actual. Positive MAE skill favors recency.",
                "These are fixed-parameter chronological replays, not proof of authentic pre-deadline capture, dataset quality, statistical significance or future accuracy.",
                "Never choose parameters on the same held-out outcomes used to report final performance. No tuning or model selection is performed here.",
                "Declared schedule may change; actual gameweek points include all realized fixtures. Fixture-count strata use the pre-deadline schedule.",
            ]}


def _read(path):
    with Path(path).open("rb") as fh:
        data = fh.read(MAX_FILE_BYTES+1)
    if len(data)>MAX_FILE_BYTES:
        raise ValueError("Input file exceeds 64 MiB")
    return json.loads(data), hashlib.sha256(data).hexdigest()


def main():
    parser = argparse.ArgumentParser(description="Offline HexFPL chronological baseline evaluation")
    parser.add_argument("--snapshots", required=True, help="JSON array of frozen snapshots")
    parser.add_argument("--outcomes", required=True, help="Separate final outcome JSON")
    parser.add_argument("--window", type=int, default=5)
    parser.add_argument("--min-history", type=int, default=3)
    args = parser.parse_args()
    try:
        snapshots, snapshots_hash = _read(args.snapshots)
        outcomes, outcomes_hash = _read(args.outcomes)
        result = evaluate(snapshots, outcomes, args.window, args.min_history)
        try:
            package_version = version("hexfpl-mcp")
        except PackageNotFoundError:
            package_version = None
        result["reproducibility"] = {
            "package_version": package_version,
            "snapshots_sha256": snapshots_hash,
            "outcomes_sha256": outcomes_hash,
            "hash_note": "Hashes identify exact input bytes; do not verify rights or authentic capture times.",
        }
    except (OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError):
        parser.error("Invalid or unreadable evaluation input; check docs/backtesting.md and the example files")
    print(json.dumps(result, indent=2, allow_nan=False))


if __name__ == "__main__":
    main()
