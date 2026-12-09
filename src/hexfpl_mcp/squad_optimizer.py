"""Bounded MILP for a new FPL squad. No inferred scores or account access."""
from collections import Counter
from math import isfinite
from threading import Lock

from .optimization import score_units, SCALE, POSITIONS
from .squad import QUOTAS, _budget_tenths

_SOLVER_LOCK = Lock()
MAX_CANDIDATES = 200
TIME_LIMIT = 15


def validate_inputs(players, budget_m, must_include=None, exclude=None):
    if not 15 <= len(players) <= MAX_CANDIDATES:
        raise ValueError("Supply 15–200 scored candidates")
    ids = [p["player_id"] for p in players]
    if any(type(i) is not int or i <= 0 for i in ids) or len(set(ids)) != len(ids):
        raise ValueError("Candidate IDs must be distinct positive integers")
    scores = {p["player_id"]: score_units(p["score"]) for p in players}
    budget = _budget_tenths(budget_m)
    if not 0 < budget <= 10000:
        raise ValueError("Budget must be positive and at most GBP 1000m")
    locks = []
    for name, values, cap in (("must_include", must_include, 15), ("exclude", exclude, MAX_CANDIDATES)):
        values = [] if values is None else values
        if len(values) > cap or any(type(i) is not int or i not in scores for i in values) or len(set(values)) != len(values):
            raise ValueError(f"Invalid {name}: use distinct candidate IDs")
        locks.append(set(values))
    if locks[0] & locks[1]:
        raise ValueError("Conflicting candidate locks")
    return scores, budget, *locks


def require_solver():
    try:
        import numpy as np
        from scipy.optimize import milp, Bounds, LinearConstraint
    except ImportError:
        raise ValueError("Squad optimizer requires the optional solver extra: pip install 'hexfpl-mcp[solver]'") from None
    return np, milp, Bounds, LinearConstraint


def optimize_squad(data, players, budget_m=100.0, must_include=None, exclude=None):
    scores, budget, required, forbidden = validate_inputs(players, budget_m, must_include, exclude)
    np, milp, Bounds, LinearConstraint = require_solver()
    ids = sorted(scores)
    n = len(ids)
    catalog = {p["id"]: p for p in data["elements"]}
    positions = {p["id"]: p["singular_name_short"] for p in data["element_types"]}
    teams = {t["id"]: t["short_name"] for t in data["teams"]}
    if any(i not in catalog for i in ids):
        raise ValueError("Unknown current-season candidate ID")
    pos = {i: positions.get(catalog[i].get("element_type")) for i in ids}
    club = {i: catalog[i].get("team") for i in ids}
    cost = {i: catalog[i].get("now_cost") for i in ids}
    if any(pos[i] not in QUOTAS or club[i] not in teams or type(cost[i]) is not int or cost[i] < 0 for i in ids):
        raise ValueError("Candidate price, position or club is missing or invalid")

    # Binary blocks: squad membership, starting XI, captain.
    weights = np.array([scores[i] for i in ids], dtype=float)
    objective = np.concatenate((np.zeros(n), -weights, -weights))
    rows, lower, upper = [], [], []
    def add(row, lo, hi):
        rows.append(row)
        lower.append(lo)
        upper.append(hi)
    def block(b, values, lo, hi):
        row = np.zeros(3*n)
        row[b*n:(b+1)*n] = values
        add(row, lo, hi)

    block(0, [1]*n, 15, 15)
    block(0, [cost[i] for i in ids], -np.inf, budget)
    for p, quota in QUOTAS.items():
        block(0, [int(pos[i] == p) for i in ids], quota, quota)
    for c in sorted(set(club.values())):
        block(0, [int(club[i] == c) for i in ids], 0, 3)
    block(1, [1]*n, 11, 11)
    for p, lo, hi in (("GKP",1,1), ("DEF",3,5), ("MID",2,5), ("FWD",1,3)):
        block(1, [int(pos[i] == p) for i in ids], lo, hi)
    block(2, [1]*n, 1, 1)
    for j in range(n):
        row = np.zeros(3*n)
        row[n+j], row[j] = 1, -1
        add(row, -np.inf, 0)
        row = np.zeros(3*n)
        row[2*n+j], row[n+j] = 1, -1
        add(row, -np.inf, 0)
    lb, ub = np.zeros(3*n), np.ones(3*n)
    for j,i in enumerate(ids):
        if i in required:
            lb[j] = 1
        if i in forbidden:
            ub[j] = 0
    # Avoid concurrent solver calls in a shared process; no unbounded queue.
    if not _SOLVER_LOCK.acquire(blocking=False):
        raise ValueError("Squad solver is busy; retry later")
    try:
        result = milp(c=objective, integrality=np.ones(3*n), bounds=Bounds(lb, ub),
                      constraints=LinearConstraint(np.array(rows), lower, upper),
                      options={"time_limit": TIME_LIMIT, "mip_rel_gap": 0.0})
    finally:
        _SOLVER_LOCK.release()

    warnings = [
        "Scores are caller-supplied single-gameweek values, not verified predictions.",
        "Optimality is limited to the supplied candidate pool and objective; bench scores have no objective weight.",
        "New squad at current catalog list prices; no sale prices, transfer hits, chips, account or deadline verification.",
        "Tied optimal squads may differ by solver version. Vice and bench order are score-based heuristics.",
    ]
    raw_status = int(result.status)
    status = {0:"solver_error", 1:"time_limit_no_solution", 2:"infeasible"}.get(raw_status, "solver_error")
    best = None
    bound = getattr(result, "mip_dual_bound", None)
    bound = -float(bound)/SCALE if bound is not None and isfinite(bound) else None
    gap = getattr(result, "mip_gap", None)
    gap = float(gap) if gap is not None and isfinite(gap) and gap >= 0 else None
    vector = getattr(result, "x", None)
    if raw_status in (0,1) and vector is not None:
        x = np.asarray(vector)
        if x.shape == (3*n,) and np.all(np.isfinite(x)) and np.all(np.abs(x-np.rint(x)) <= 1e-6) and np.all((np.rint(x) >= 0) & (np.rint(x) <= 1)):
            chosen = {ids[j] for j in range(n) if x[j] > .5}
            xi = {ids[j] for j in range(n) if x[n+j] > .5}
            captains = {ids[j] for j in range(n) if x[2*n+j] > .5}
            counts = Counter(pos[i] for i in xi)
            total_cost = sum(cost[i] for i in chosen)
            legal = (len(chosen)==15 and Counter(pos[i] for i in chosen)==QUOTAS
                     and max(Counter(club[i] for i in chosen).values(), default=0)<=3
                     and total_cost<=budget and required<=chosen and not forbidden&chosen
                     and len(xi)==11 and xi<=chosen and len(captains)==1 and captains<=xi
                     and counts["GKP"]==1 and 3<=counts["DEF"]<=5
                     and 2<=counts["MID"]<=5 and 1<=counts["FWD"]<=3)
            if legal:
                captain = next(iter(captains))
                base = sum(scores[i] for i in xi)
                value = (base + scores[captain])/SCALE
                # Solver's reported optimum is accepted only if its objective matches
                # the independently reconstructed integer objective.
                consistent = result.fun is not None and abs(float(result.fun) + base + scores[captain]) <= 1e-3
                if raw_status == 0 and not consistent:
                    warnings.append("Solver objective did not match the reconstructed objective.")
                else:
                    status = "optimal" if raw_status==0 else "feasible_time_limit"
                    order = lambda i: (-scores[i], i)
                    def describe(i):
                        p = catalog[i]
                        return {"player_id":i, "name":p.get("web_name"), "position":pos[i],
                                "club":teams[club[i]], "status":p.get("status"), "score":scores[i]/SCALE}
                    bench = chosen-xi
                    gkp = next(i for i in bench if pos[i]=="GKP")
                    best = {"formation":"-".join(str(counts[p]) for p in POSITIONS[1:]),
                            "starting_xi":[describe(i) for i in sorted(xi,key=lambda i:(POSITIONS.index(pos[i]),i))],
                            "bench":[describe(i) for i in [gkp]+sorted(bench-{gkp},key=order)],
                            "captain_id":captain, "vice_captain_id":min(xi-{captain}, key=order),
                            "base_score":base/SCALE, "captain_bonus":scores[captain]/SCALE,
                            "objective_value":value,
                            "squad_ids":sorted(chosen), "cost_m":total_cost/10,
                            "budget_remaining_m":(budget-total_cost)/10}
                    if any(catalog[i].get("status")!="a" for i in xi):
                        warnings.append("Some selected starters are not marked available; revise scores or exclude them.")
        if best is None:
            status = "solver_error"
            warnings.append("Solver incumbent failed independent validation; no squad returned.")
    return {"status":status, "solver":"scipy_highs_milp", "solver_status_code":raw_status,
            "candidate_count":n, "budget_m":budget/10, "time_limit_seconds":TIME_LIMIT,
            "objective":"sum_starting_scores_plus_captain_score",
            "score_source":"caller_supplied_unverified", "best":best,
            "objective_upper_bound":bound, "relative_gap":gap,
            "must_include":sorted(required), "exclude":sorted(forbidden),
            "submitted":False, "warnings":warnings}
