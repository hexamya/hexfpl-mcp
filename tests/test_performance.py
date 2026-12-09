from hexfpl_mcp.performance import analyze, aggregate
import pytest


def fixture(i, gw, day, finished=True, home=1, away=2):
    return {"id": i, "event": gw, "kickoff_time": f"2026-11-{day:02d}T15:00:00Z",
            "finished": finished, "team_h": home, "team_a": away}


def row(i, minutes=90, points=4, home=True, xg="0.30", xa="0.20"):
    return {"fixture": i, "minutes": minutes, "total_points": points,
            "was_home": home, "expected_goals": xg, "expected_assists": xa}


FIXTURES = [fixture(1, 1, 1), fixture(2, 2, 5), fixture(3, 2, 8),
            fixture(4, 4, 19), fixture(5, 5, 22, False)]
EVENTS = [{"id": i, "finished": i < 5} for i in range(1, 6)]
HISTORY = [row(4, 90, 8, False), row(1, 90, 6), row(3, 0, 0),
           row(2, 45, 2), row(5, 90, 10)]


def test_gameweeks_include_blank_and_double():
    r = analyze(HISTORY, FIXTURES, EVENTS, 1, "gameweeks", 3)
    assert r["completed_gameweeks"] == [2, 3, 4]
    assert r["included_fixture_ids"] == [2, 3, 4]
    assert r["summary"]["totals"]["points"] == 10
    assert r["summary"]["appearances"] == 2
    assert r["summary"]["zero_minute_rows"] == 1
    assert r["summary"]["per_90"]["points"] == pytest.approx(6.6667)


def test_team_matches_and_appearances_are_distinct():
    team = analyze(HISTORY, FIXTURES, EVENTS, 1, "team_matches", 2)
    played = analyze(HISTORY, FIXTURES, EVENTS, 1, "appearances", 2)
    assert team["included_fixture_ids"] == [3, 4]
    assert played["included_fixture_ids"] == [2, 4]


def test_venue_filter_after_window():
    r = analyze(HISTORY, FIXTURES, EVENTS, 1, "gameweeks", 3, "away")
    assert r["window_fixture_ids"] == [2, 3, 4]
    assert r["included_fixture_ids"] == [4]
    assert r["splits"]["home"]["fixture_rows"] == 2
    assert r["summary"]["per_appearance"]["points"] == 8


def test_missing_values_and_zero_minutes():
    result = aggregate([row(1, 0, 0, xg=None), row(2, 0, 0)])
    assert result["totals"]["points"] == 0
    assert result["totals"]["xg"] is None
    assert result["totals"]["xgi"] is None
    assert result["coverage"]["xg"]["known"] == 1
    assert result["per_90"]["points"] is None
    assert result["per_appearance"]["points"] is None
    assert aggregate([])["totals"]["points"] is None
    assert aggregate([row(1, None)])["appearances"] is None


def test_missing_history_not_imputed_and_short_window():
    r = analyze([row(4)], FIXTURES, EVENTS, 1, "gameweeks", 5)
    assert r["available_units"] == 4
    assert r["unmatched_current_club_fixture_ids"] == [1, 2, 3]
    assert r["summary"]["fixture_rows"] == 1
    assert r["warnings"]


def test_duplicate_fixture_rows_not_double_counted():
    r = analyze([row(4), row(4)], FIXTURES, EVENTS, 1, "team_matches", 2)
    assert r["summary"]["fixture_rows"] == 0
    assert r["warnings"]


def test_partial_gameweek_finished_match_is_eligible_only_in_match_windows():
    fixtures = FIXTURES + [fixture(6, 5, 23)]
    history = HISTORY + [row(6)]
    assert analyze(history, fixtures, EVENTS, 1, "gameweeks", 1)["included_fixture_ids"] == [4]
    assert analyze(history, fixtures, EVENTS, 1, "team_matches", 1)["included_fixture_ids"] == [6]


def test_validation():
    with pytest.raises(ValueError):
        analyze([], [], [], 1, "gameweeks", 0)
