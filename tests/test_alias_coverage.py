"""Offline independent expected IDs for multilingual alias regression."""
import json
from pathlib import Path
import pytest
from hexfpl_mcp.workflows import resolve, next_fixture

BUNDLE = json.loads((Path(__file__).parents[1] / "examples/alias-evals.json").read_text(encoding="utf-8"))


@pytest.mark.parametrize("case", BUNDLE["cases"], ids=lambda c: c["id"])
def test_alias_case(case):
    data = BUNDLE["data"]
    if case["tool"] == "get_next_fixture":
        result = next_fixture(data, BUNDLE["fixtures"], **case["args"])
    else:
        result = resolve(data, **case["args"])
    assert result["status"] == case["expected_status"]
    identity = result.get("identity", result)
    if "expected_player_id" in case:
        assert len(identity["players"]) == 1
        assert identity["players"][0]["id"] == case["expected_player_id"]
        assert identity["players"][0]["club_id"] == case["expected_club_id"]
    elif "expected_club_id" in case:
        assert len(identity["clubs"]) == 1
        assert identity["clubs"][0]["id"] == case["expected_club_id"]
        assert result["fixtures"][0]["opponent_id"] == case["expected_opponent_id"]
