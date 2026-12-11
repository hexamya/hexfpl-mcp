import json
from pathlib import Path
from hexfpl_mcp.alias_eval import run_case

BUNDLE = json.loads((Path(__file__).parents[1] / "examples/alias-evals.json").read_text(encoding="utf-8"))


def test_model_trace_without_network():
    case = next(c for c in BUNDLE["cases"] if c["id"] == "club-HUL-1")
    messages = iter([
        {"content": None, "tool_calls": [{"id": "test", "type": "function",
            "function": {"name": "get_next_fixture", "arguments": json.dumps(case["args"])}}]},
        {"content": "Synthetic answer"},
    ])
    report = run_case(BUNDLE, case, lambda _: next(messages))
    assert all(report["checks"].values())
    assert report["final_answer_grounded"] is None


def test_model_wrong_entity_is_not_credited():
    case = next(c for c in BUNDLE["cases"] if c["id"] == "club-HUL-1")
    messages = iter([
        {"content": None, "tool_calls": [{"id": "test", "type": "function",
            "function": {"name": "get_next_fixture", "arguments": '{"club":"Man City"}'}}]},
        {"content": "Wrong answer"},
    ])
    report = run_case(BUNDLE, case, lambda _: next(messages))
    assert report["checks"]["tool_selection"]
    assert not report["checks"]["faithful_arguments"]
    assert not report["checks"]["correct_entity"]
