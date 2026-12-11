"""Validate generated wire contracts and exercise real MCP calls with synthetic data."""
import asyncio
import sys

import pytest
from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from pydantic import TypeAdapter, ValidationError

from hexfpl_mcp.schemas import AccountStatus, LocalTeam, PlayerCard
from hexfpl_mcp.analytics import cards


def test_required_nullable_and_optional_are_distinct():
    status = {"mode": "disabled", "available": False, "authenticated": False, "live": False,
              "as_of_utc": None, "age_seconds": None}
    assert TypeAdapter(AccountStatus).validate_python(status) == status
    with pytest.raises(ValidationError):
        TypeAdapter(AccountStatus).validate_python({k: v for k, v in status.items() if k != "as_of_utc"})
    with pytest.raises(ValidationError):
        TypeAdapter(AccountStatus).validate_python({**status, "authenticated": True})
    with pytest.raises(ValidationError):
        TypeAdapter(LocalTeam).validate_python(status)


def test_player_card_preserves_numeric_strings_and_nulls():
    data = {"teams": [{"id": 1, "short_name": "TST"}],
            "element_types": [{"id": 3, "singular_name_short": "MID"}],
            "elements": [{"id": 1, "web_name": "Player", "team": 1,
                          "element_type": 3, "now_cost": 60, "selected_by_percent": "4.0",
                          "expected_goals": "1.50"}]}
    card = cards(data)[0]
    result = TypeAdapter(PlayerCard).validate_python(card)
    assert result == card and result["xa"] is None
    assert result["ownership_pct"] == "4.0"
    with pytest.raises(ValidationError):
        TypeAdapter(PlayerCard).validate_python({k: v for k, v in card.items() if k != "xa"})


# The subprocess injects a deterministic data provider. No live FPL calls.
SYNTHETIC_SERVER = r'''
from hexfpl_mcp import server

class FakeClient:
    def bootstrap(self):
        return {"teams": [{"id": 1, "short_name": "A"}, {"id": 2, "short_name": "B"}],
                "element_types": [{"id": j, "singular_name_short": p} for j,p in enumerate(("GKP","DEF","MID","FWD"),1)],
                "elements": [{"id": i, "web_name": f"P{i}", "team": 1, "element_type": (3 if i <= 2 or 10 <= i <= 12 else 1 if i <= 4 else 2 if i <= 9 else 4),
                              "now_cost": 60, "minutes": 450, "total_points": i,
                              "expected_goals": "2", "expected_assists": "1",
                              "selected_by_percent": "4", "status": "a", "form": "5"}
                             for i in range(1, 16)],
                "events": [{"id": 1, "finished": True}, {"id": 2, "is_next": True}]}
    def fixtures(self):
        return [{"id": 1, "event": 1, "team_h": 1, "team_a": 2,
                 "finished": True, "team_h_difficulty": 2, "team_a_difficulty": 4,
                 "kickoff_time": "2026-08-01T15:00:00Z"}]
    def player(self, i):
        return {"history": [{"fixture": 1, "minutes": 90, "total_points": i, "was_home": True}]}
    def live(self, gw):
        return {"elements": [{"id": 1, "stats": {"total_points": 5, "minutes": 90}}]}
    def entry(self, i):
        return {"id": i, "name": "Synthetic", "last_deadline_bank": 0}
    def entry_picks(self, i, gw):
        return {"entry_history": {"event": gw},
                "picks": [{"element": p, "position": p, "is_captain": p == 1}
                          for p in range(1, 16)]}
    def h2h_matches(self, league_id, entry_id, gameweek, page):
        return {"results": [], "has_next": False}
    def entry_history(self, i):
        return {"current": [{"event": 1, "event_transfers": 0, "event_transfers_cost": 0}],
                "past": [], "chips": []}
    def entry_transfers(self, i):
        return [{"event": 1, "element_in": 1, "element_out": 2,
                 "element_in_cost": 65, "element_out_cost": 60}]
    def close(self):
        pass

server.client.close()
server.client = FakeClient()
server.main()
'''


def test_public_tool_contracts_over_stdio():
    async def check():
        params = StdioServerParameters(command=sys.executable, args=["-c", SYNTHETIC_SERVER])
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                cases = [
                    ("search_players", {"position": "MID"}, "result"),
                    ("find_differentials", {}, "result"),
                    ("get_gameweek", {}, "next"),
                    ("estimate_points", {"snapshot": {"season":"2024/25","target_gameweek":4,"as_of_utc":"2024-09-10T12:00:00Z","deadline_utc":"2024-09-14T10:00:00Z","players":[{"player_id":1,"history_complete":True,"target_fixture_ids":[10,11],"history":[{"fixture_id":1,"gameweek":1,"kickoff_utc":"2024-08-17T15:00:00Z","available_at_utc":"2024-08-18T12:00:00Z","points":2,"minutes":90},{"fixture_id":2,"gameweek":2,"kickoff_utc":"2024-08-24T15:00:00Z","available_at_utc":"2024-08-25T12:00:00Z","points":0,"minutes":0},{"fixture_id":3,"gameweek":3,"kickoff_utc":"2024-08-31T15:00:00Z","available_at_utc":"2024-09-01T12:00:00Z","points":10,"minutes":90}]}]}}, "predictions"),
                    ("analyze_captains", {"player_ids": [1, 2], "n": 1, "min_minutes": 0}, "candidates"),
                    ("evaluate_transfer_scenarios", {"squad": list(range(1,16)), "scenarios": [{"moves": [{"out_id": 1, "in_id": 999, "selling_price_m": None}]}]}, "scenarios"),
                    ("optimize_starting_xi", {"players": [{"player_id": i, "score": float(i)} for i in range(1,16)]}, "best"),
                    ("optimize_squad", {"players": [{"player_id": i, "score": float(i)} for i in range(1,16)]}, "status"),
                    ("get_player_stats", {"player_id": 1}, "analysis"),
                    ("compare_players", {"player_ids": [1, 2]}, "players"),
                    ("get_fixtures", {"gameweek": 1}, "result"),
                    ("get_fixture_outlook", {"start_gameweek": 1, "n": 1}, "clubs"),
                    ("get_live_points", {"gameweek": 1, "player_ids": [1]}, "result"),
                    ("get_manager_profile", {"entry_id": 1}, "last_deadline"),
                    ("get_manager_cup_matches", {"entry_id": 1}, "matches"),
                    ("get_h2h_matches", {"league_id": 1}, "matches"),
                    ("get_manager_team", {"entry_id": 1, "gameweek": 1}, "picks"),
                    ("get_manager_history", {"entry_id": 1, "include_transfers": True}, "transfer_log"),
                    ("preview_lineup", {"squad": list(range(1,16)), "starting_ids": list(range(1,12)),
                                        "captain_id": 1, "vice_captain_id": 2, "bench_order": [12,13,14,15]}, "errors"),
                ]
                for name, args, key in cases:
                    result = await session.call_tool(name, args)
                    assert not result.isError, (name, result.content)
                    assert result.structuredContent is not None, name
                    assert key in result.structuredContent, name
                invalid = await session.call_tool("get_manager_profile", {"entry_id": 0})
                assert invalid.isError

    asyncio.run(asyncio.wait_for(check(), timeout=40))
