"""Offline rubric for recorded model tool traces (not a model runner).

Usage: python scripts/score_workflow_evals.py cases.json observations.json
Each observation has id, tool, args, result, grounded (human-reviewed bool).
Use synthetic catalog expectations only with the matching synthetic snapshot.
"""
import json
import sys


def score(cases, observations):
    by_id = {r["id"]: r for r in observations}
    if len(by_id) != len(observations):
        raise ValueError("Duplicate observation ID")
    rows = []
    for case in cases:
        r = by_id.get(case["id"], {})
        output = r.get("result") or {}
        identity = output.get("identity", output)
        clubs = identity.get("clubs") or []
        players = identity.get("players") or []
        fixtures = output.get("fixtures") or []
        checks = {"tool": r.get("tool") == case["tool"],
                  "arguments": all((r.get("args") or {}).get(k) == v for k,v in case["args"].items()),
                  "status": output.get("status") == case["expected_status"]}
        if "expected_player_id" in case:
            checks["player"] = len(players) == 1 and players[0].get("id") == case["expected_player_id"]
        if "expected_club_id" in case:
            actual = clubs[0].get("id") if len(clubs) == 1 else players[0].get("club_id") if len(players) == 1 else None
            checks["club"] = actual == case["expected_club_id"]
        if "expected_opponent_id" in case:
            checks["opponent"] = len(fixtures) == 1 and fixtures[0].get("opponent_id") == case["expected_opponent_id"]
        if "expected_candidate_ids" in case:
            checks["candidates"] = [x["player"]["id"] for x in output.get("candidates", [])] == case["expected_candidate_ids"]
        checks["grounded"] = r.get("grounded") is True
        rows.append({"id": case["id"], "checks": checks, "pass": all(checks.values())})
    keys = sorted({k for row in rows for k in row["checks"]})
    return {"cases": len(rows), "passed": sum(r["pass"] for r in rows),
            "metrics": {k: {"passed": sum(r["checks"].get(k) is True for r in rows),
                            "applicable": sum(k in r["checks"] for r in rows)} for k in keys},
            "rows": rows}


if __name__ == "__main__":
    with open(sys.argv[1], encoding="utf-8") as f:
        cases = json.load(f)
    with open(sys.argv[2], encoding="utf-8") as f:
        observations = json.load(f)
    print(json.dumps(score(cases, observations), ensure_ascii=False, indent=2))
