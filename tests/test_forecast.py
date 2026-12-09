import json
from copy import deepcopy
from pathlib import Path

import pytest
from pydantic import TypeAdapter

from hexfpl_mcp.forecast import predict
from hexfpl_mcp.schemas import ForecastResult

SAMPLE = json.loads((Path(__file__).parents[1] / "examples" / "forecast-snapshot.example.json").read_text())


def test_weighted_baseline_double_and_optimizer_contract():
    r = predict(SAMPLE)
    p = r["predictions"][0]
    assert p["sample_size"] == 3 and p["known_minutes"] == 180
    assert p["training_fixture_ids"] == [1, 2, 3]
    assert p["estimated_points"] == 10.6667 and p["baseline_points"] == 8
    assert r["score_candidates"] == [{"player_id":1,"score":10.6667}]
    assert r["historically_validated"] is False
    assert TypeAdapter(ForecastResult).validate_python(r) == r


def test_blank_and_unknown_schedule_distinct():
    s = deepcopy(SAMPLE)
    p = s["players"][0]
    p["target_fixture_ids"] = []
    p["history"] = []
    p["history_complete"] = False
    r = predict(s)
    assert r["predictions"][0]["status"] == "scheduled_blank"
    assert r["score_candidates"][0]["score"] == 0
    p["target_fixture_ids"] = None
    r = predict(s)
    assert r["predictions"][0]["estimated_points"] is None and not r["score_candidates"]


def test_missing_and_incomplete_data():
    s = deepcopy(SAMPLE)
    p = s["players"][0]
    p["history"][0]["points"] = None
    p["history_complete"] = False
    r = predict(s)["predictions"][0]
    assert r["status"] == "unavailable"
    assert set(r["reasons"]) == {"missing_points","history_coverage_unconfirmed"}


def test_window_sorted_and_negative_points():
    s = deepcopy(SAMPLE)
    s["players"][0]["history"].reverse()
    s["players"][0]["history"][1]["points"] = -2
    r = predict(s, window=2, min_history=2)["predictions"][0]
    assert r["training_fixture_ids"] == [2,3]
    assert r["estimated_points"] == 12


@pytest.mark.parametrize("field,value", [
    ("available_at_utc","2024-09-11T00:00:00Z"),
    ("available_at_utc","2024-08-16T00:00:00Z"),
    ("gameweek",4), ("kickoff_utc","2024-08-17T15:00:00"),
    ("fixture_id",10),
])
def test_temporal_and_target_leakage_guards(field,value):
    s = deepcopy(SAMPLE)
    s["players"][0]["history"][0][field] = value
    with pytest.raises(ValueError):
        predict(s)


def test_duplicate_and_late_snapshot_rejected():
    s = deepcopy(SAMPLE)
    s["players"][0]["history"].append(s["players"][0]["history"][0])
    with pytest.raises(ValueError):
        predict(s)
    s = deepcopy(SAMPLE)
    s["as_of_utc"] = s["deadline_utc"]
    with pytest.raises(ValueError):
        predict(s)


def test_minimum_history_and_parameter_validation():
    assert predict(SAMPLE,window=5,min_history=4)["predictions"][0]["status"] == "unavailable"
    with pytest.raises(ValueError):
        predict(SAMPLE,window=2,min_history=3)
