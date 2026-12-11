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


def test_fixture_dispatch_matches_public_argument_name():
    rows = execute(BUNDLE, "get_fixtures", {"gameweek": 15, "clubs": ["HUL"]})
    assert {row["id"] for row in rows} == {82, 83}
    with pytest.raises(ValueError):
        execute(BUNDLE, "get_fixtures", {"gameweek": 15, "unexpected": True})


def test_upstream_error_and_unknown_club_are_distinct():
    from hexfpl_mcp.alias_eval import run_case
    broken = dict(BUNDLE, fixture_failure=True)
    case = dict(BUNDLE["cases"][0], expected_status="upstream_error")
    messages = iter([
        {"content": None, "tool_calls": [{"id": "test", "type": "function",
            "function": {"name": case["tool"], "arguments": json.dumps(case["args"])}}]},
        {"content": "Fixture data unavailable."},
    ])
    report = run_case(broken, case, lambda _: next(messages))
    assert all(report["checks"].values())
    assert report["end_to_end_pass"] is None
    assert execute(broken, "get_next_fixture", {"club": "Unknown FC"})["status"] == "not_found"


def test_dgw_fixture_id_correct_but_opponent_wrong_fails():
    case = next(c for c in BUNDLE["cases"] if c["id"] == "holdout-hull-dgw")
    output = execute(BUNDLE, case["tool"], case["args"])
    trace = [{"tool": case["tool"], "args": case["args"], "result": output}]
    assert all(evaluate_trace(case, trace).values())
    output["fixtures"][0]["opponent_id"] = 901
    # Even internally consistent but wrong opponent must fail.
    output["fixtures"][0]["away_id"] = 901
    assert not evaluate_trace(case, trace)["correct_entity"]


def test_dgw_pairs_not_just_unordered_opponents():
    case = next(c for c in BUNDLE["cases"] if c["id"] == "holdout-hull-dgw")
    output = execute(BUNDLE, case["tool"], case["args"])
    output["fixtures"][0]["id"], output["fixtures"][1]["id"] = output["fixtures"][1]["id"], output["fixtures"][0]["id"]
    trace = [{"tool": case["tool"], "args": case["args"], "result": output}]
    assert not evaluate_trace(case, trace)["correct_entity"]


def test_dgw_missing_opponent_expectations_fails_closed():
    case = deepcopy(next(c for c in BUNDLE["cases"] if c["id"] == "holdout-hull-dgw"))
    del case["expected_fixture_opponents"]
    output = execute(BUNDLE, case["tool"], case["args"])
    assert not evaluate_trace(case, [{"tool": case["tool"], "args": case["args"],
                                      "result": output}])["correct_entity"]
