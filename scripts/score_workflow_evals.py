"""Offline scoring for recorded traces; human answer review is separate.

Usage: python scripts/score_workflow_evals.py cases.json observations.json
Observations contain id, trace (or legacy tool/args/result), answer and review.
Review requires answer_sha256, reviewer, entity_claims, evidence_claims, uncertainty.
"""
import json
import sys
from hexfpl_mcp.alias_eval import evaluate_trace, review_groundedness


def score(cases, observations):
    by_id = {r["id"]: r for r in observations}
    if len(by_id) != len(observations):
        raise ValueError("Duplicate observation ID")
    rows = []
    for case in cases:
        r = by_id.get(case["id"], {})
        trace = r.get("trace", [r] if "tool" in r else [])
        checks = evaluate_trace(case, trace)
        grounded = review_groundedness(r, r.get("review"))
        rows.append({"id": case["id"], "checks": checks, "grounded": grounded,
                     "tool_pass": all(checks.values()),
                     "pass": all(checks.values()) and grounded is True})
    keys = sorted({k for row in rows for k in row["checks"]})
    return {"cases": len(rows), "passed": sum(r["pass"] for r in rows),
            "reviewed": sum(r["grounded"] is not None for r in rows),
            "tool_passed": sum(r["tool_pass"] for r in rows),
            "metrics": {k: {"passed": sum(r["checks"].get(k) is True for r in rows),
                            "applicable": len(rows)} for k in keys},
            "rows": rows}


if __name__ == "__main__":
    with open(sys.argv[1], encoding="utf-8") as f:
        cases = json.load(f)
    with open(sys.argv[2], encoding="utf-8") as f:
        observations = json.load(f)
    print(json.dumps(score(cases, observations), ensure_ascii=False, indent=2))
