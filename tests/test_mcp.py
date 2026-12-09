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
                    "get_fixtures", "get_live_points", "find_differentials",
                }

    asyncio.run(asyncio.wait_for(check(), timeout=30))
