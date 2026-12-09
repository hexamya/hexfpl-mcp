import json
import subprocess
import sys
from copy import deepcopy
from pathlib import Path

import pytest

from hexfpl_mcp.backtest import evaluate

ROOT = Path(__file__).parents[1] / "examples"
SNAPSHOTS = json.loads((ROOT / "backtest-snapshots.example.json").read_text())
OUTCOMES = json.loads((ROOT / "backtest-outcomes.example.json").read_text())


def test_paired_metrics_and_coverage():
    r = evaluate(SNAPSHOTS, OUTCOMES)
    assert r["gameweeks"] == [4,5]
    assert r["historical_provenance_verified"] is False
    o = r["overall"]
    assert (o["requested"],o["predicted"],o["observed"],o["paired"]) == (3,2,3,2)
    assert o["paired_coverage_pct"] == 66.6667
    assert o["linear_recency_v1"]["n"] == o["unweighted_mean_v1"]["n"] == 2
    assert o["linear_recency_v1"]["mae"] == pytest.approx((2.6667+abs(4.5333-6))/2,abs=1e-6)
    assert o["unweighted_mean_v1"]["mae"] == 1.0
    assert o["unweighted_mean_v1"]["rmse"] == pytest.approx(2**0.5,abs=1e-6)
    assert o["unweighted_mean_v1"]["bias"] == -1
    assert r["by_gameweek"][1]["missing_prediction"] == 1
    assert r["by_scheduled_fixture_count"][0]["fixture_count"] == 1


def test_outcomes_do_not_change_predictions():
    a = evaluate(SNAPSHOTS,OUTCOMES)
    changed = deepcopy(OUTCOMES)
    changed["outcomes"][0]["points"] = -100
    b = evaluate(list(reversed(SNAPSHOTS)),changed)
    assert [(r["estimate"],r["baseline"]) for r in a["predictions"]] == [(r["estimate"],r["baseline"]) for r in b["predictions"]]
    assert a["overall"] != b["overall"]


def test_no_pairs_and_zero_baseline():
    r = evaluate(SNAPSHOTS,{"season":"2024/25","outcomes":[]})
    assert r["overall"]["paired"] == 0
    assert r["overall"]["linear_recency_v1"]["mae"] is None
    assert r["overall"]["mae_skill_pct"] is None
    o = {"season":"2024/25","outcomes":[OUTCOMES["outcomes"][0]]}
    r = evaluate([SNAPSHOTS[0]],o)
    assert r["overall"]["unweighted_mean_v1"]["mae"] == 0
    assert r["overall"]["mae_skill_pct"] is None


def test_extra_outcomes_counted_not_paired():
    o = deepcopy(OUTCOMES)
    o["outcomes"].append({**o["outcomes"][0],"player_id":99})
    r = evaluate(SNAPSHOTS,o)
    assert r["ignored_outcomes"] == 1 and r["overall"]["paired"] == 2


@pytest.mark.parametrize("failure",["duplicate_snapshot","season","duplicate_outcome","early_outcome","future_outcome","wrong_round","noninteger","future_history","chronology"])
def test_reject_bad_data(failure):
    s,o = deepcopy(SNAPSHOTS),deepcopy(OUTCOMES)
    if failure == "duplicate_snapshot":
        s.append(s[0])
    elif failure == "season":
        o["season"] = "2025/26"
    elif failure == "duplicate_outcome":
        o["outcomes"].append(o["outcomes"][0])
    elif failure == "early_outcome":
        o["outcomes"][0]["finalized_at_utc"] = "2024-09-14T09:00:00Z"
    elif failure == "future_outcome":
        o["outcomes"][0]["finalized_at_utc"] = "2099-09-14T09:00:00Z"
    elif failure == "wrong_round":
        o["outcomes"][0]["gameweek"] = 1
    elif failure == "noninteger":
        o["outcomes"][0]["points"] = 1.5
    elif failure == "future_history":
        s[0]["players"][0]["history"][0]["available_at_utc"] = "2024-09-12T00:00:00Z"
    elif failure == "chronology":
        s[0]["deadline_utc"] = "2024-09-22T10:00:00Z"
    with pytest.raises(ValueError):
        evaluate(s,o)


def test_cli():
    result = subprocess.run([sys.executable,"-m","hexfpl_mcp.backtest",
        "--snapshots",str(ROOT/"backtest-snapshots.example.json"),
        "--outcomes",str(ROOT/"backtest-outcomes.example.json")],
        capture_output=True,text=True,check=True)
    assert json.loads(result.stdout)["overall"]["paired"] == 2


def test_cli_input_hashes():
    import hashlib
    snapshots = ROOT / "backtest-snapshots.example.json"
    outcomes = ROOT / "backtest-outcomes.example.json"
    r = subprocess.run([sys.executable,"-m","hexfpl_mcp.backtest",
        "--snapshots",str(snapshots),"--outcomes",str(outcomes)],
        capture_output=True,text=True,check=True)
    provenance = json.loads(r.stdout)["reproducibility"]
    assert provenance["snapshots_sha256"] == hashlib.sha256(snapshots.read_bytes()).hexdigest()
    assert provenance["outcomes_sha256"] == hashlib.sha256(outcomes.read_bytes()).hexdigest()
