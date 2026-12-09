import asyncio
import sys

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client


def test_tool_discovery():
    async def check():
        params = StdioServerParameters(
            command=sys.executable, args=["-m", "hexfpl_mcp.server"]
        )
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                response = await session.list_tools()
                assert {tool.name for tool in response.tools} == {
                    "search_players", "get_gameweek", "get_player_stats",
                    "get_fixtures", "get_live_points", "find_differentials", "compare_players",
                }

    asyncio.run(asyncio.wait_for(check(), timeout=30))

def test_compare_tool_with_synthetic_data(monkeypatch):
    from hexfpl_mcp import server

    class FakeClient:
        def bootstrap(self):
            return {"teams": [{"id": 1, "short_name": "TST"}],
                    "element_types": [{"id": 3, "singular_name_short": "MID"}],
                    "elements": [{"id": i, "web_name": f"Player {i}", "team": 1,
                                  "element_type": 3, "now_cost": 60}
                                 for i in (1, 2)],
                    "events": [{"id": 1, "finished": True}]}

        def fixtures(self):
            return [{"id": 10, "event": 1, "finished": True, "team_h": 1,
                     "team_a": 2, "kickoff_time": "2026-11-01T15:00:00Z"}]

        def player(self, i):
            return {"history": [{"fixture": 10, "minutes": 90, "total_points": i,
                                 "was_home": True}]}

    monkeypatch.setattr(server, "client", FakeClient())

    result = server.compare_players([1, 2], n=1)
    assert [p["analysis"]["summary"]["totals"]["points"] for p in result["players"]] == [1, 2]
    assert server.get_player_stats(1, n=1)["analysis"]["summary"]["totals"]["points"] == 1
    import pytest
    with pytest.raises(ValueError):
        server.compare_players([1, 1])
    with pytest.raises(ValueError):
        server.compare_players([1, 3])
