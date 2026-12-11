"""Independent adversarial regressions; no network or model API."""
from datetime import datetime, timezone

import pytest

from hexfpl_mcp.analytics import search
from hexfpl_mcp.workflows import resolve, next_fixture, replacement


def player(pid, first, last, short, team=1):
    return {"id": pid, "first_name": first, "second_name": last, "web_name": short,
            "team": team, "element_type": 2, "now_cost": 50}


def data(*players):
    return {"teams": [{"id": 1, "name": "Arsenal", "short_name": "ARS"},
                      {"id": 2, "name": "Hull City", "short_name": "HUL"},
                      {"id": 3, "name": "Man City", "short_name": "MCI"}],
            "element_types": [{"id": 2, "singular_name_short": "DEF"}],
            "events": [{"id": 1, "deadline_time": "2026-08-15T12:00:00Z"},
                       {"id": 14, "is_current": True}, {"id": 15, "is_next": True}],
            "elements": list(players)}


def test_substring_does_not_confirm_identity():
    catalog = data(player(1, "Brennan", "Johnson", "Johnson"))
    assert resolve(catalog, "son", "player")["status"] == "not_found"
    result = resolve(catalog, "Brennan", "player")
    assert result["status"] == "confirmation_required"
    assert result["match_type"] == "partial"
    assert result["players"][0]["id"] == 1


def test_recycled_short_name_does_not_inherit_persian_alias():
    catalog = data(player(9, "Fictional", "Konsa", "Konsa"))
    assert resolve(catalog, "کونسا", "player")["status"] == "not_found"
    assert search(catalog, "کونسا") == []


def test_exact_alias_conflict_is_not_silently_resolved():
    catalog = data(player(9, "Fictional", "Konsa", "Konsa"),
                   player(2, "Ezri", "Konsa Ngoyo", "Ezri"))
    result = resolve(catalog, "Konsa", "player")
    assert result["status"] == "ambiguous"
    assert result["match_type"] == "conflict"
    assert {p["id"] for p in result["players"]} == {2, 9}
    assert search(catalog, "Konsa", limit=1)[0]["id"] == 9
    assert resolve(catalog, "کونسا", "player")["players"][0]["id"] == 2


def test_alias_tracks_current_catalog_club_and_id():
    catalog = data(player(876, "Ezri", "Konsa Ngoyo", "Konsa", team=3))
    result = resolve(catalog, "كونسا", "player")
    assert result["status"] == "resolved"
    assert result["players"][0]["id"] == 876
    assert result["players"][0]["club_name"] == "Man City"


@pytest.mark.parametrize("kind", ["player", "club"])
def test_negative_numeric_reference_not_normalized_into_id(kind):
    catalog = data(player(1, "Test", "Person", "Person"))
    assert resolve(catalog, "-1", kind)["status"] == "not_found"


def match(fid, gw, date, opponent=1, **overrides):
    return {"id": fid, "event": gw, "team_h": 2, "team_a": opponent,
            "kickoff_time": date, "started": False, "finished": False, **overrides}


NOW = datetime(2026, 12, 10, tzinfo=timezone.utc)


def test_next_match_differs_from_next_fpl_round_and_double():
    fixtures = [match(1, 14, "2026-12-11T15:00:00Z"),
                match(2, 15, "2026-12-15T15:00:00Z"),
                match(3, 15, "2026-12-19T15:00:00Z", opponent=3)]
    result = next_fixture(data(), fixtures, "هال سیتی", mode="next_chronological", now=NOW)
    assert result["status"] == "available"
    assert result["gameweek"] == 14
    assert [f["id"] for f in result["fixtures"]] == [1]
    result = next_fixture(data(), fixtures, "Hull City")
    assert result["mode"] == "next_fpl_gameweek"
    assert [f["id"] for f in result["fixtures"]] == [2, 3]
    assert next_fixture(data(), fixtures, "Hull City", 16)["status"] == "no_assigned_fixture"


def test_unassigned_future_and_unknown_kickoff():
    fixtures = [match(1, None, "2026-12-11T15:00:00Z"),
                match(2, 15, None)]
    result = next_fixture(data(), fixtures, "HUL", mode="next_chronological", now=NOW)
    assert result["status"] == "partial_schedule"
    assert result["gameweek"] is None
    assert result["fixtures"][0]["id"] == 1
    assert result["warnings"]
    assert next_fixture(data(), fixtures[1:], "HUL", mode="next_chronological", now=NOW)["status"] == "kickoff_unknown"


def test_season_end_and_invalid_modes():
    catalog = data()
    catalog["events"] = [{"id": 38, "finished": True}]
    assert next_fixture(catalog, [], "HUL")["status"] == "no_upcoming_gameweek"
    assert next_fixture(catalog, [], "HUL", mode="next_chronological", now=NOW)["status"] == "no_upcoming_fixture"
    with pytest.raises(ValueError):
        next_fixture(catalog, [], "HUL", 15, mode="next_chronological")
    with pytest.raises(ValueError):
        next_fixture(catalog, [], "HUL", 39)


def test_finished_and_started_matches_excluded():
    fixtures = [match(1, 14, "2026-12-11T15:00:00Z", finished=True),
                match(2, 14, "2026-12-12T15:00:00Z", started=True),
                match(3, 15, "2026-12-15T15:00:00Z")]
    result = next_fixture(data(), fixtures, "HUL", mode="next_chronological", now=NOW)
    assert [f["id"] for f in result["fixtures"]] == [3]


def test_replacement_does_not_use_partial_identity():
    class NoRequests:
        def fixtures(self):
            raise AssertionError("Unexpected upstream call")

    result = replacement(NoRequests(), data(player(1, "Brennan", "Johnson", "Johnson")), "Brennan")
    assert result["status"] == "confirmation_required"
    assert result["outgoing"] is None


def test_invalid_or_unresolved_club_avoids_fixture_request(monkeypatch):
    from hexfpl_mcp import server
    class Fake:
        def __init__(self):
            self.calls = 0

        def bootstrap(self):
            self.calls += 1
            return data()

        def fixtures(self):
            raise AssertionError("Unexpected fixture request")

    fake = Fake()
    monkeypatch.setattr(server, "client", fake)
    assert server.get_next_fixture("Unknown FC")["status"] == "not_found"
    assert fake.calls == 1
    with pytest.raises(ValueError):
        server.get_next_fixture("HUL", 39)
    assert fake.calls == 1
