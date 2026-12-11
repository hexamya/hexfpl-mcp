import json
from pathlib import Path
from copy import deepcopy

import pytest

from hexfpl_mcp.alias_eval import (evaluate_trace, execute, review_groundedness,
                                    answer_digest, tool_catalog, SUPPORTED)

BUNDLE = json.loads((Path(__file__).parents[1] / "examples/identity-holdout.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", BUNDLE["cases"], ids=lambda c: c["id"])
def test_hand_authored_holdout(case):
    result = execute(BUNDLE, case["tool"], case["args"])
    trace = [{"tool": case["tool"], "args": case["args"], "result": result}]
    assert all(evaluate_trace(case, trace).values()), (case["id"], result)


def test_wrong_arguments_and_correct_result_cannot_be_combined():
    case = BUNDLE["cases"][0]
    good = execute(BUNDLE, case["tool"], case["args"])
    wrong = {"club": "Man City", "mode": "next_chronological"}
    trace = [{"tool": case["tool"], "args": case["args"], "result": {"status": "upstream_error"}},
             {"tool": case["tool"], "args": wrong, "result": good}]
    checks = evaluate_trace(case, trace)
    assert checks["faithful_arguments"] and not checks["correct_entity"]


def test_false_negative_status_with_nonempty_identity_is_rejected():
    case = BUNDLE["cases"][6]
    result = execute(BUNDLE, "resolve_entity", {"query": "Konsa", "kind": "player"})
    result.update(status="not_found", query="Son")
    assert not evaluate_trace(case, [{"tool": case["tool"], "args": case["args"], "result": result}])["correct_entity"]


def test_extra_filter_is_not_silently_ignored():
    case = BUNDLE["cases"][0]
    result = execute(BUNDLE, case["tool"], case["args"])
    args = dict(case["args"], gameweek=15)
    assert not evaluate_trace(case, [{"tool": case["tool"], "args": args, "result": result}])["faithful_arguments"]


def test_explicit_canonical_alternative_is_accepted():
    case = BUNDLE["cases"][0]
    args = case["accepted_args"][0]
    result = execute(BUNDLE, case["tool"], args)
    assert all(evaluate_trace(case, [{"tool": case["tool"], "args": args, "result": result}]).values())


def test_review_requires_answer_and_matching_digest():
    answer = "Synthetic answer"
    report = {"answer": answer}
    review = {"answer_sha256": answer_digest(answer), "reviewer": "test reviewer",
              "entity_claims": True, "evidence_claims": True, "uncertainty": True}
    assert review_groundedness(report, review) is True
    assert review_groundedness({"answer": "different"}, review) is None
    assert review_groundedness(report, dict(review, uncertainty=False)) is False
    assert review_groundedness(report, None) is None


def test_production_public_catalog_and_offline_dispatch_boundary():
    tools, instructions = tool_catalog()
    names = {t["function"]["name"] for t in tools}
    assert len(names) == 50
    assert SUPPORTED <= names
    assert "get_my_team" not in names and "get_hexfpl_predictions" not in names
    assert instructions.startswith("Current-season FPL facts")
    assert execute(BUNDLE, "get_manager_profile", {"entry_id": 1}) == {"status": "fixture_not_supported"}
