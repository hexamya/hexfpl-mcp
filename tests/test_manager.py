import httpx
import pytest

from hexfpl_mcp.client import FPLClient
from hexfpl_mcp.manager import normalize_profile, normalize_team, normalize_history


BOOTSTRAP = {
    "teams": [{"id": 1, "short_name": "TST"}],
    "element_types": [{"id": 3, "singular_name_short": "MID"}],
    "elements": [{"id": i, "web_name": f"Player {i}", "team": 1,
                  "element_type": 3, "now_cost": 65} for i in range(1, 15)],
    "events": [{"id": 5, "finished": True, "data_checked": False}],
}


def test_public_profile_minimizes_personal_data():
    result = normalize_profile(123, {"id": 123, "name": "Test team",
                                   "summary_overall_rank": 12345,
                                   "last_deadline_bank": 0, "last_deadline_value": 1015,
                                   "player_first_name": "SyntheticIdentityXYZ", "email": "private@example.test"})
    assert result["overall_rank"] == 12345
    assert result["last_deadline"]["bank_m"] == 0
    assert result["last_deadline"]["team_value_m"] == 101.5
    assert "SyntheticIdentityXYZ" not in str(result)
    assert "private@example.test" not in str(result)
    assert "player_first_name" not in result and "email" not in result
    assert normalize_profile(123, {})["last_deadline"]["bank_m"] is None
    with pytest.raises(ValueError):
        normalize_profile(123, {"id": 456})


def test_locked_picks_keep_order_captain_and_multiplier_separate():
    payload = {"entry_history": {"event": 5, "bank": 12, "value": 1005, "points": 66},
               "active_chip": "3xc", "automatic_subs": [{"element_in": 12, "element_out": 1, "event": 5}],
               "picks": [{"element": i, "position": i, "multiplier": 3 if i == 2 else 0 if i == 1 else 1,
                          "is_captain": i == 1, "is_vice_captain": i == 2} for i in range(15, 0, -1)]}
    r = normalize_team(123, 5, payload, BOOTSTRAP)
    assert len(r["picks"]) == 15
    assert r["picks"][0]["reported_starting_xi"] is True
    assert r["picks"][0]["multiplier"] == 0
    assert r["picks"][11]["reported_starting_xi"] is False
    assert r["captain_ids"] == [1] and r["vice_captain_ids"] == [2]
    assert r["automatic_substitutions"][0]["element_in"] == 12
    assert r["active_chip"] == "3xc" and r["score_status"] == "provisional"
    assert r["unknown_player_ids"] == [15] and r["picks"][-1]["current_catalog"] is None
    assert r["reported_gameweek"]["bank_m"] == 1.2
    assert r["picks"][0]["current_catalog"]["price_m"] == 6.5


def test_missing_picks_and_mismatched_gameweek():
    with pytest.raises(ValueError):
        normalize_team(1, 5, {}, BOOTSTRAP)
    with pytest.raises(ValueError):
        normalize_team(1, 5, {"entry_history": {"event": 6}, "picks": []}, BOOTSTRAP)
    r = normalize_team(1, 5, {"picks": []}, BOOTSTRAP)
    assert r["automatic_substitutions"] is None and r["reported_gameweek"]["points"] is None
    assert any("15 picks" in w for w in r["warnings"])


def test_history_totals_order_and_transaction_prices():
    history = {"current": [{"event": 5, "points": 50, "event_transfers": 2, "event_transfers_cost": 4},
                           {"event": 4, "points": 60, "event_transfers": 1, "event_transfers_cost": 0}],
               "past": [{"season_name": "2025/26", "rank": 12, "total_points": 2000, "extra": "omit"}],
               "chips": [{"name": "wildcard", "event": 3}]}
    transfers = [{"event": 4, "element_in": 1, "element_out": 2, "element_in_cost": 65},
                 {"event": 5, "element_in": 3, "element_out": 4, "element_in_cost": 80, "element_out_cost": 72}]
    r = normalize_history(123, history, transfers, 1)
    assert [w["event"] for w in r["gameweeks"]] == [4, 5]
    assert r["reported_transfer_cost"] == 4 and r["reported_transfer_count"] == 3
    assert r["chips_played"] == [{"name": "wildcard", "event": 3}]
    assert "extra" not in r["past_seasons"][0]
    assert r["transfer_log"]["truncated"] is True
    assert r["transfer_log"]["records"][0]["sell_price_m"] == 7.2
    assert r["transfer_log"]["records"][0]["buy_price_m"] == 8


def test_history_missing_vs_empty():
    r = normalize_history(1, {})
    assert r["gameweeks"] is None and r["reported_transfer_cost"] is None
    empty = normalize_history(1, {"current": [], "past": [], "chips": []}, [])
    assert empty["reported_transfer_cost"] == 0 and empty["transfer_log"]["reported_count"] == 0
    assert normalize_history(1, {"current": [{"event": 1}]})["reported_transfer_cost"] is None


def test_client_paths_cache_and_no_auth():
    paths = []
    def handler(request):
        assert "authorization" not in request.headers
        paths.append(request.url.path)
        return httpx.Response(200, json=[] if request.url.path.endswith("transfers/") else {})
    c = FPLClient(transport=httpx.MockTransport(handler))
    try:
        c.entry(123)
        c.entry(123)
        c.entry_picks(123, 5)
        c.entry_history(123)
        c.entry_transfers(123)
        assert paths == ["/api/entry/123/", "/api/entry/123/event/5/picks/",
                         "/api/entry/123/history/", "/api/entry/123/transfers/"]
    finally:
        c.close()


@pytest.mark.parametrize("status,error", [(401, ValueError), (403, ValueError),
                                          (404, ValueError), (429, RuntimeError), (500, RuntimeError)])
def test_entry_errors(status, error):
    c = FPLClient(transport=httpx.MockTransport(lambda req: httpx.Response(status, json={"secret": "hidden"})))
    try:
        with pytest.raises(error) as exc:
            c.entry(1)
        assert "hidden" not in str(exc.value)
    finally:
        c.close()


@pytest.mark.parametrize("entry_id,gw", [(0, 1), (-1, 1), (1, 0), (1, 39)])
def test_invalid_inputs_do_not_request(entry_id, gw):
    def fail(request):
        pytest.fail("Unexpected network call")
    c = FPLClient(transport=httpx.MockTransport(fail))
    try:
        with pytest.raises(ValueError):
            c.entry_picks(entry_id, gw)
    finally:
        c.close()
