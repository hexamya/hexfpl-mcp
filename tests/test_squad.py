from datetime import datetime, timezone
from copy import deepcopy

import pytest

from hexfpl_mcp.squad import preview

POSITIONS = ["GKP"] * 2 + ["DEF"] * 5 + ["MID"] * 5 + ["FWD"] * 3
DATA = {"teams": [{"id": i, "short_name": f"T{i}"} for i in range(1, 6)],
        "element_types": [{"id": i, "singular_name_short": p} for i, p in enumerate(("GKP", "DEF", "MID", "FWD"), 1)],
        "elements": [{"id": i, "web_name": f"P{i}", "team": (i - 1) % 5 + 1,
                      "element_type": ("GKP", "DEF", "MID", "FWD").index(p) + 1,
                      "now_cost": 60, "status": "a"} for i, p in enumerate(POSITIONS, 1)],
        "events": [{"id": 10, "deadline_time": "2026-12-12T12:00:00Z"}]}
SQUAD = list(range(1, 16))
STARTERS = [1, 3, 4, 5, 8, 9, 10, 11, 12, 13, 14]
BENCH = [2, 15, 6, 7]


def run(data=DATA, **kwargs):
    args = dict(squad=SQUAD, starting_ids=STARTERS, captain_id=13,
                vice_captain_id=8, bench_order=BENCH)
    args.update(kwargs)
    return preview(data, **args)


def codes(r, field="errors"):
    return {e["code"] for e in r[field]}


def test_legal_lineup_and_order():
    r = run()
    assert r["valid"] and r["formation"] == "3-5-2"
    assert r["submitted"] is False
    assert [p["player_id"] for p in r["bench"]] == BENCH
    assert r["bench"][0]["role"] == "substitute_goalkeeper"
    assert r["bench"][1]["role"] == "outfield_priority_1"
    assert r["current_list_cost_m"] == 90
    assert r["budget_remaining_m"] is None


@pytest.mark.parametrize("starters,bench,formation", [
    ([1,3,4,5,8,9,10,11,13,14,15], [2,6,7,12], "3-4-3"),
    ([1,3,4,5,6,8,9,10,11,13,14], [2,7,12,15], "4-4-2"),
    ([1,3,4,5,6,8,9,10,13,14,15], [2,7,11,12], "4-3-3"),
    ([1,3,4,5,6,8,9,10,11,12,13], [2,7,14,15], "4-5-1"),
    ([1,3,4,5,6,7,8,9,10,11,13], [2,12,14,15], "5-4-1"),
    ([1,3,4,5,6,7,8,9,10,13,14], [2,11,12,15], "5-3-2"),
    ([1,3,4,5,6,7,8,9,13,14,15], [2,10,11,12], "5-2-3"),
])
def test_all_other_legal_formations(starters, bench, formation):
    r = run(starting_ids=starters, bench_order=bench)
    assert r["valid"] and r["formation"] == formation


def test_two_defenders_is_invalid():
    r = run(starting_ids=[1,3,4,8,9,10,11,12,13,14,15], bench_order=[2,5,6,7])
    assert not r["valid"] and "invalid_starting_formation" in codes(r)


def test_captains_and_bench():
    assert "captain_and_vice_must_differ" in codes(run(vice_captain_id=13))
    assert "captain_and_vice_must_start" in codes(run(captain_id=15))
    assert "invalid_bench_order" in codes(run(bench_order=[15,2,6,7]))
    assert "lineup_not_partition_of_squad" in codes(run(bench_order=[2,13,6,7]))
    assert "duplicate_player" in codes(run(bench_order=[2,6,6,7]))


def test_unknown_and_wrong_position_quotas():
    assert "unknown_players" in codes(run(squad=SQUAD[:-1]+[999]))
    data = deepcopy(DATA)
    data["elements"][14]["element_type"] = 3
    assert "invalid_squad_position_quotas" in codes(run(data))


def test_budget_and_club_exception():
    assert run(new_squad_budget_m=100)["budget_remaining_m"] == 10
    assert "budget_exceeded" in codes(run(new_squad_budget_m=89.9))
    assert "invalid_budget" in codes(run(new_squad_budget_m=100.01))
    data = deepcopy(DATA)
    data["elements"][1]["team"] = 1
    old = run(data)
    assert old["valid"] and "existing_squad_club_limit" in codes(old, "warnings")
    new = run(data, new_squad_budget_m=100)
    assert not new["valid"] and "new_squad_club_limit" in codes(new)


def test_deadline_status_is_separate_from_structure():
    before = datetime(2026, 12, 12, 11, tzinfo=timezone.utc)
    after = datetime(2026, 12, 12, 12, tzinfo=timezone.utc)
    assert run(gameweek=10, now=before)["deadline"]["status"] == "upcoming"
    r = run(gameweek=10, now=after)
    assert r["valid"] and r["deadline"]["status"] == "passed"
    assert "deadline_passed" in codes(r, "warnings")
    assert run(gameweek=11)["deadline"]["status"] == "unknown"


def test_injury_warning_not_invalid_lineup():
    data = deepcopy(DATA)
    data["elements"][0]["status"] = "i"
    r = run(data)
    assert r["valid"] and "starter_availability_flag" in codes(r, "warnings")
