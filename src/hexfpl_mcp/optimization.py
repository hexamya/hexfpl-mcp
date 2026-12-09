"""Exact fixed-squad XI optimization under caller-supplied additive scores."""
from collections import Counter
from decimal import Decimal, InvalidOperation
from itertools import combinations

from .squad import QUOTAS

POSITIONS = ("GKP", "DEF", "MID", "FWD")
SCALE = 10000


def score_units(value):
    """Integer units of 0.0001, without silent rounding."""
    if isinstance(value, bool):
        raise ValueError("Objective scores must be numeric")
    try:
        d = Decimal(str(value))
        if not d.is_finite() or abs(d) > 1000:
            raise ValueError("Objective scores must be finite and within -1000 to 1000")
        scaled = d * SCALE
        if scaled != scaled.to_integral_value():
            raise ValueError("Objective scores support at most four decimal places")
        return int(scaled)
    except (InvalidOperation, TypeError):
        raise ValueError("Invalid objective score") from None


def validate_inputs(players, must_start=None, must_bench=None):
    if len(players) != 15:
        raise ValueError("Supply exactly 15 scored squad players")
    ids = [p["player_id"] for p in players]
    if any(type(i) is not int or i < 1 for i in ids) or len(set(ids)) != 15:
        raise ValueError("Supply distinct positive player IDs")
    scores = {p["player_id"]: score_units(p["score"]) for p in players}
    locks = []
    for name, values, maximum in (("must_start", must_start, 11), ("must_bench", must_bench, 4)):
        values = [] if values is None else values
        if (len(values) > maximum or any(type(i) is not int or i not in scores for i in values)
                or len(set(values)) != len(values)):
            raise ValueError(f"Invalid {name}: use distinct squad IDs within lineup capacity")
        locks.append(set(values))
    if locks[0] & locks[1]:
        raise ValueError("A player cannot be locked to both starting XI and bench")
    return scores, *locks


def optimize(data, players, must_start=None, must_bench=None):
    scores, required, forbidden = validate_inputs(players, must_start, must_bench)
    ids = sorted(scores)
    catalog = {p["id"]: p for p in data["elements"]}
    positions = {p["id"]: p["singular_name_short"] for p in data["element_types"]}
    teams = {t["id"]: t["short_name"] for t in data["teams"]}
    if any(i not in catalog for i in ids):
        raise ValueError("Unknown current-season player ID")
    pos = {i: positions.get(catalog[i].get("element_type")) for i in ids}
    if Counter(pos.values()) != QUOTAS:
        raise ValueError("Squad must contain 2 GKP, 5 DEF, 5 MID and 3 FWD")
    warnings = [
        "Scores are caller-supplied single-gameweek values, not validated forecasts.",
        "The objective is starting XI score plus one extra captain score (normal captaincy).",
        "Vice-captain and outfield bench order are score-based tie-stable heuristics; no autosub, nonappearance or chip simulation.",
        "No account ownership, deadline, affordability or transfer verification. No changes submitted.",
    ]
    club_counts = Counter(catalog[i].get("team") for i in ids)
    if any(c not in teams for c in club_counts):
        warnings.append("Some squad club affiliations are unknown.")
    if any(count > 3 for c, count in club_counts.items() if c in teams):
        warnings.append("Existing squad exceeds a current club quota; real-world transfers can cause temporary exceptions.")
    order = lambda i: (-scores[i], i)
    best_by_formation = {}
    checked = feasible = 0
    for xi in combinations(ids, 11):
        checked += 1
        chosen = set(xi)
        if not required <= chosen or forbidden & chosen:
            continue
        counts = Counter(pos[i] for i in xi)
        if (counts["GKP"] != 1 or not 3 <= counts["DEF"] <= 5
                or not 2 <= counts["MID"] <= 5 or not 1 <= counts["FWD"] <= 3):
            continue
        feasible += 1
        ranked = sorted(xi, key=order)
        captain, vice = ranked[:2]
        base = sum(scores[i] for i in xi)
        total = base + scores[captain]
        formation = "-".join(str(counts[p]) for p in POSITIONS[1:])
        # Primary objective, then lexicographically smallest XI IDs.
        key = (-total, xi, captain)
        row = (key, formation, xi, captain, vice, base, total)
        if formation not in best_by_formation or key < best_by_formation[formation][0]:
            best_by_formation[formation] = row

    def describe(i):
        p = catalog[i]
        return {"player_id": i, "name": p.get("web_name"), "position": pos[i],
                "club": teams.get(p.get("team")), "status": p.get("status"),
                "score": scores[i] / SCALE}

    def display(row):
        _, formation, xi, captain, vice, base, total = row
        bench = set(ids) - set(xi)
        gkp = next(i for i in bench if pos[i] == "GKP")
        bench_order = [gkp] + sorted(bench - {gkp}, key=order)
        starting_ids = sorted(xi, key=lambda i: (POSITIONS.index(pos[i]), i))
        return {
            "formation": formation, "starting_xi": [describe(i) for i in starting_ids],
            "bench": [describe(i) for i in bench_order], "captain_id": captain,
            "vice_captain_id": vice, "base_score": base / SCALE,
            "captain_bonus": scores[captain] / SCALE, "objective_value": total / SCALE,
        }

    ranked_formations = sorted(best_by_formation.values(), key=lambda r: r[0])
    best = display(ranked_formations[0]) if ranked_formations else None
    if best and any(p["status"] != "a" for p in best["starting_xi"]):
        warnings.append("Some optimized starters are not marked available; revise scores or use must_bench.")
    if not best:
        warnings.append("No legal starting XI satisfies the supplied locks.")
    return {
        "status": "optimal" if best else "infeasible",
        "objective": "sum_starting_scores_plus_captain_score",
        "score_source": "caller_supplied_unverified",
        "combinations_checked": checked, "feasible_lineups": feasible,
        "best": best,
        "formation_alternatives": [
            {"formation": row[1], "starting_ids": list(row[2]),
             "captain_id": row[3], "objective_value": row[6] / SCALE}
            for row in ranked_formations
        ],
        "must_start": sorted(required), "must_bench": sorted(forbidden),
        "submitted": False, "warnings": warnings,
    }
