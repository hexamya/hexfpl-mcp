"""Synthetic market and allowance tests: no network or private accounts."""
from datetime import datetime, timedelta, timezone

import pytest
from pydantic import TypeAdapter

from hexfpl_mcp import server
from hexfpl_mcp.schemas import (PricePredictionsResult, PlayerPriceHistoryResult,
                                TransferMarketResult, ManagerTransferStatus, PlayerRisksResult)
from hexfpl_mcp.market import price_predictions, price_history, transfer_market, player_risks
from hexfpl_mcp.transfer_status import manager_transfer_status

NOW = datetime(2026, 12, 10, 21, tzinfo=timezone.utc)


def iso(delta):
    return (NOW + timedelta(**delta)).isoformat()


def player(pid, percent=None, **kw):
    return {"id": pid, "web_name": f"P{pid}", "team": 1, "element_type": 3,
            "now_cost": 75, "selected_by_percent": "10", "status": "a",
            "scout_risks": [], "price_change_percent": "51", "price_change_locked_until": None,
            "price_change_calibrating": False, "price_change_hourly_rate": 140,
            "price_change_projections": [] if percent is None else [
                {"offset": 1, "projected_percent": str(percent), "likelihood": 5},
                {"offset": 2, "projected_percent": "130"}], **kw}


# Avoid duplicate keyword construction when overriding baseline fields.
def p(pid, percent=None, **kw):
    row = player(pid, percent)
    row.update(kw)
    return row


def data(*players):
    return {"elements": list(players), "teams": [{"id": 1, "short_name": "TST"}],
            "element_types": [{"id": 3, "singular_name_short": "MID"}],
            "game_config": {"settings": {"price_change_deadlines": [
                iso({"hours": -1}), iso({"hours": 3}), iso({"hours": 27})]}}}


def check(schema, result):
    TypeAdapter(schema).validate_python(result)
    return result


def test_price_projection_offset_lock_and_missing():
    snapshot = data(p(1, 100), p(2, -105), p(3, 99.8), p(4, 140, price_change_locked_until=iso({"hours": 4})),
                    p(5), p(6, 105, price_change_calibrating=True), p(7, 0.8),
                    p(8, 120, price_change_locked_until="invalid"))
    r = check(PricePredictionsResult, price_predictions(snapshot, now=NOW))
    assert r["projection_offset"] == 1 and r["deadline_utc"] == iso({"hours": 3})
    assert [x["player_id"] for x in r["rises"]] == [1, 3]
    assert [x["player_id"] for x in r["falls"]] == [2]
    assert r["rises"][1]["state"] == "near_threshold"
    assert r["locked_count"] == 1 and r["unknown_or_calibrating_count"] == 3
    r = price_predictions(snapshot, player_ids=[4, 5, 7], now=NOW)
    assert [x["state"] for x in r["requested_players"]] == ["locked", "unknown", "below_threshold"]
    assert price_predictions(snapshot, horizon=1, now=NOW)["projection_offset"] == 2
    snapshot["game_config"]["settings"]["price_change_deadlines"][0] = "invalid"
    assert price_predictions(snapshot, now=NOW)["data_status"] == "unavailable"


def test_price_history_fixtures_not_daily():
    snapshot = data(p(1, cost_change_start=-3, cost_change_event=1))
    summary = {"history": [
        {"fixture": 3, "round": 2, "kickoff_time": iso({"days": -3}), "value": 74},
        {"fixture": 1, "round": 1, "kickoff_time": iso({"days": -10}), "value": 76},
        {"fixture": 2, "round": 2, "kickoff_time": iso({"days": -4}), "value": None},
        {"fixture": 4, "round": 3, "kickoff_time": iso({"days": 1}), "value": 99}]}
    r = check(PlayerPriceHistoryResult, price_history(snapshot, 1, summary, now=NOW, limit=2))
    assert r["season_price_change_m"] == -0.3 and r["event_price_change_m"] == 0.1
    assert [row["reported_price_m"] for row in r["observations"]] == [None, 7.4]
    assert r["truncated"] and r["excluded_row_count"] == 1 and r["missing_price_count"] == 1
    assert price_history(snapshot, 1, {}, now=NOW)["history_status"] == "unavailable"


def test_market_null_and_rank():
    snapshot = data(p(1, transfers_in_event=50, transfers_out_event=10),
                    p(2, transfers_in_event=10, transfers_out_event=70),
                    p(3, transfers_in_event=100, transfers_out_event=None))
    r = check(TransferMarketResult, transfer_market(snapshot, now=NOW))
    assert [x["player_id"] for x in r["most_bought"]] == [3, 1, 2]
    assert r["net_in"][0]["net_transfers_event"] == 40
    assert r["net_out"][0]["net_transfers_event"] == -60
    assert r["known_net_count"] == 2


def test_risk_flags_and_missing():
    snapshot = data(p(1, status="i", scout_risks=[{"property": "suspension_risk"}]),
                    p(2, status="d", chance_of_playing_next_round=75),
                    p(3, scout_risks=None), p(4, price_change_locked_until=iso({"hours": 1})),
                    p(5, status="u"), p(6, status="n", scout_risks=[{"property": "loan_ineligible"}]))
    r = check(PlayerRisksResult, player_risks(snapshot, now=NOW))
    assert r["matched_count"] == 5
    assert r["players_with_complete_risk_data"] == 5
    r = player_risks(snapshot, player_ids=[3], now=NOW)
    assert not r["players"][0]["risk_data_complete"] and r["players"][0]["scout_risk_properties"] is None
    assert player_risks(snapshot, categories=["loan_ineligible"], now=NOW)["players"][0]["player_id"] == 6


def schedule(opened):
    return {"events": [{"id": gw, "deadline_time": iso({"days": gw - opened, "hours": 1})}
                       for gw in range(1, 39)]}


def row(gw, transfers=0, hits=0):
    return {"event": gw, "event_transfers": transfers, "event_transfers_cost": hits, "bank": 16, "value": 1040}


def status(rows, chips=(), first=1, opened=None, spent=None):
    opened = opened if opened is not None else rows[-1]["event"] + 1
    return check(ManagerTransferStatus, manager_transfer_status(42, schedule(opened),
                 {"id": 42, "started_event": first}, {"current": rows, "chips": list(chips)},
                 transfers_already_made=spent, now=NOW))


def test_free_transfers_and_hits():
    assert status([row(1, 100)])["free_transfers_at_start"] == 1
    assert status([row(gw) for gw in range(1, 9)])["free_transfers_at_start"] == 5
    r = status([row(1), row(2), row(3, 3, 4)], spent=2)
    assert r["free_transfers_at_start"] == 1 and r["remaining_free_transfers_if_normal"] == 0
    assert r["hit_points_so_far_if_normal"] == 4 and r["bank_at_last_deadline_m"] == 1.6
    assert status([row(1)])["remaining_free_transfers_if_normal"] is None


@pytest.mark.parametrize("chip", ["wildcard", "freehit"])
def test_chips_retain_not_bank(chip):
    r = status([row(1), row(2), row(3, 12), row(4, 1)], [{"event": 3, "name": chip}])
    assert r["free_transfers_at_start"] == 2
    assert r["history_weeks"][2]["free_transfers_next"] == 2


def test_late_join_missing_conflict_and_unlimited():
    assert status([row(8)], first=8)["free_transfers_at_start"] == 1
    assert status([], first=8, opened=8)["status"] == "unlimited_first_deadline"
    assert status([row(1), row(3)])["status"] == "unknown"
    assert status([row(1), row(2, 2, 0)])["free_transfers_at_start"] is None
    assert status([row(1)], opened=3)["status"] == "unknown"
    assert status([row(1), row(1)])["status"] == "unknown"


def test_invalid_filters():
    snapshot = data(p(1))
    for kwargs in ({"player_ids": [2]}, {"player_ids": [1, 1]}, {"limit": 101}, {"horizon": -1}, {"min_progress_pct": float("nan")}):
        with pytest.raises(ValueError):
            price_predictions(snapshot, now=NOW, **kwargs)
    with pytest.raises(ValueError):
        player_risks(snapshot, categories=["fake"], now=NOW)


def test_all_tool_wrappers_use_mocked_fpl(monkeypatch):
    snapshot = data(p(1, 110, transfers_in_event=2, transfers_out_event=1))
    snapshot.update(schedule(2))
    class Fake:
        def bootstrap(self): return snapshot
        def player(self, player_id): return {"history": []}
        def entry(self, entry_id): return {"id": entry_id, "started_event": 1}
        def entry_history(self, entry_id): return {"current": [row(1)], "chips": []}
    monkeypatch.setattr(server, "client", Fake())
    check(PricePredictionsResult, server.get_price_predictions(player_ids=[1]))
    check(PlayerPriceHistoryResult, server.get_player_price_history(1))
    check(TransferMarketResult, server.get_transfer_market())
    check(ManagerTransferStatus, server.get_manager_transfer_status(42))
    check(PlayerRisksResult, server.get_player_risks(player_ids=[1]))
