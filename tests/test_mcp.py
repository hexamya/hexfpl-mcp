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
                initialized = await session.initialize()
                assert initialized.instructions.startswith("Current-season FPL facts require successful HexFPL tool results")
                assert "Preserve user entities" in initialized.instructions[:512]
                response = await session.list_tools()
                fixture = next(t for t in response.tools if t.name == "get_next_fixture")
                assert "mode" in fixture.inputSchema["properties"]
                assert all(tool.outputSchema and tool.outputSchema["type"] == "object"
                           and tool.outputSchema.get("properties") for tool in response.tools)
                schemas = {t.name: t.outputSchema for t in response.tools}
                assert "players" in schemas["compare_players"]["properties"]
                assert "bank_m" in schemas["get_my_team"]["properties"]
                assert "result" in schemas["search_players"]["properties"]
                assert all(tool.annotations and tool.annotations.readOnlyHint is True and tool.annotations.destructiveHint is False for tool in response.tools)
                assert {t.name for t in response.tools if t.annotations.openWorldHint is False} == {"get_account_status", "get_my_profile", "get_my_team", "estimate_points"}
                assert {tool.name for tool in response.tools} == {
                    "get_clubs", "resolve_entity", "get_next_fixture", "analyze_player_replacement",
                    "search_players", "get_gameweek", "get_player_stats",
                    "get_fixtures", "get_live_points", "find_differentials", "compare_players",
                    "get_fixture_outlook", "get_manager_profile", "get_manager_team",
                    "get_manager_history", "preview_lineup",
                    "get_price_predictions", "get_player_price_history", "get_transfer_market",
                    "get_manager_transfer_status", "get_player_risks",
                    "get_manager_context", "get_manager_chips", "get_expected_points", "recommend_transfers", "plan_manager_squad",
                    "get_manager_live_status", "get_effective_ownership", "get_live_rank", "get_safety_score", "analyze_manager_rank_risk",
                    "get_manager_leagues", "get_league_standings", "get_manager_cup_matches", "get_h2h_matches", "compare_managers", "analyze_transfer_performance", "get_player_career", "get_player_opponent_history",
                    "optimize_multiweek_lineup", "optimize_multiweek_transfers",
                    "get_club_stats", "compare_clubs", "get_advanced_player_stats", "rank_players_by_metric",
                    "get_account_status", "get_my_profile", "get_my_team", "analyze_captains", "evaluate_transfer_scenarios", "optimize_starting_xi", "optimize_squad", "estimate_points",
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


def test_discovery_tools_use_one_snapshot_per_call(monkeypatch):
    from hexfpl_mcp import server

    class FakeClient:
        calls = 0
        def bootstrap(self):
            self.calls += 1
            return {"teams": [{"id": 1, "short_name": "TST"}],
                    "element_types": [{"id": 3, "singular_name_short": "MID"}],
                    "elements": [{"id": 1, "web_name": "Player", "team": 1,
                                  "element_type": 3, "now_cost": 60, "minutes": 450,
                                  "expected_goals": "2", "expected_assists": "1",
                                  "selected_by_percent": "4", "status": "a"}]}
    fake = FakeClient()
    monkeypatch.setattr(server, "client", fake)
    assert server.search_players(position="MID", sort_by="xgi_per_90")[0]["id"] == 1
    assert fake.calls == 1
    assert server.find_differentials(sort_by="xgi_per_90")[0]["id"] == 1
    assert fake.calls == 2


def test_fixture_tools_share_snapshot(monkeypatch):
    from hexfpl_mcp import server

    class FakeClient:
        calls = []
        def bootstrap(self):
            self.calls.append("bootstrap")
            return {"teams": [{"id": 1, "short_name": "A"}, {"id": 2, "short_name": "B"}],
                    "events": [{"id": 10, "is_next": True}]}
        def fixtures(self):
            self.calls.append("fixtures")
            return [{"id": 1, "event": 10, "team_h": 1, "team_a": 2,
                     "team_h_difficulty": 2, "team_a_difficulty": 4,
                     "finished": False, "started": False}]

    fake = FakeClient()
    monkeypatch.setattr(server, "client", fake)
    result = server.get_fixture_outlook(n=1)
    assert result["clubs"][0]["average_fdr"] == 2
    assert result["provenance"]["source"] == "FPL bootstrap-static, fixtures"
    assert fake.calls == ["bootstrap", "fixtures"]
    assert server.get_fixtures(10)[0]["away_fdr"] == 4


def test_manager_tools_public_only(monkeypatch):
    from hexfpl_mcp import server
    import pytest

    class FakeClient:
        calls = []
        def entry(self, i):
            self.calls.append(("entry", i))
            return {"id": i, "summary_overall_points": 123}
        def entry_picks(self, i, gw):
            self.calls.append(("picks", i, gw))
            return {"picks": [], "entry_history": {"event": gw}}
        def bootstrap(self):
            return {"teams": [], "element_types": [], "elements": [], "events": []}
        def entry_history(self, i):
            self.calls.append(("history", i))
            return {"current": [], "past": [], "chips": []}
        def entry_transfers(self, i):
            self.calls.append(("transfers", i))
            return []

    fake = FakeClient()
    monkeypatch.setattr(server, "client", fake)
    assert server.get_manager_profile(42)["overall_points"] == 123
    assert server.get_manager_team(42, 3)["snapshot_type"] == "public_locked_gameweek"
    assert server.get_manager_history(42)["transfer_log"] is None
    assert ("transfers", 42) not in fake.calls
    assert server.get_manager_history(42, True)["transfer_log"]["reported_count"] == 0
    with pytest.raises(ValueError):
        server.get_manager_history(42, True, 201)


def test_preview_lineup_uses_only_bootstrap(monkeypatch):
    from hexfpl_mcp import server
    class FakeClient:
        def bootstrap(self):
            return {"teams": [], "element_types": [], "elements": [], "events": []}
    monkeypatch.setattr(server, "client", FakeClient())
    result = server.preview_lineup(list(range(1, 16)), list(range(1, 12)), 1, 2,
                                  [12, 13, 14, 15])
    assert result["valid"] is False and result["submitted"] is False
    assert any(e["code"] == "unknown_players" for e in result["errors"])


def test_account_tools_disabled_by_default(monkeypatch):
    from hexfpl_mcp import server
    from hexfpl_mcp.account import AccountUnavailable, CONFIG
    import pytest
    monkeypatch.delenv(CONFIG, raising=False)
    assert not server.get_account_status()["authenticated"]
    assert not server.get_account_status()["available"]
    with pytest.raises(AccountUnavailable):
        server.get_my_team()
    with pytest.raises(AccountUnavailable):
        server.get_my_profile()


def test_account_tool_roundtrip_over_stdio(tmp_path):
    import json
    import os
    from datetime import datetime, timezone

    path = tmp_path / "account.json"
    path.write_text(json.dumps({
        "schema_version": 1, "entry_id": 42, "season": "2026/27",
        "as_of_utc": datetime.now(timezone.utc).isoformat(), "gameweek": 15,
        "bank_tenths": 12, "free_transfers": 2,
        "picks": [{"player_id": i, "position": i, "is_captain": i == 1,
                   "is_vice_captain": i == 2} for i in range(1, 16)]
    }), encoding="utf-8")

    async def check():
        env = {**os.environ, "HEXFPL_ACCOUNT_SNAPSHOT": str(path)}
        params = StdioServerParameters(command=sys.executable,
                                       args=["-m", "hexfpl_mcp.server"], env=env)
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                response = await session.call_tool("get_my_team", {})
                assert not response.isError
                payload = response.structuredContent
                assert payload is not None
                assert payload["bank_m"] == 1.2 and payload["entry_id"] == 42
                assert payload["authenticated"] is False and len(payload["picks"]) == 15
                failure = await session.call_tool("compare_players", {"player_ids": [1, 1]})
                assert failure.isError

    asyncio.run(asyncio.wait_for(check(), timeout=30))


def test_native_resources_and_prompts_over_stdio():
    import json
    from pydantic import AnyUrl

    async def check():
        params = StdioServerParameters(command=sys.executable, args=["-m", "hexfpl_mcp.server"])
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                resources = await session.list_resources()
                assert {str(r.uri) for r in resources.resources} == {
                    "hexfpl://reference/metrics", "hexfpl://reference/windows",
                    "hexfpl://reference/workflows",
                }
                for resource in resources.resources:
                    result = await session.read_resource(AnyUrl(str(resource.uri)))
                    assert isinstance(json.loads(result.contents[0].text), dict)
                prompts = await session.list_prompts()
                assert {p.name for p in prompts.prompts} == {
                    "transfer_research", "differential_research", "manager_review",
                }
                cases = [
                    ("transfer_research", {"player_a": "Player A", "player_b": "Player B", "horizon": "4"}, "compare_players"),
                    ("differential_research", {"position": "MID"}, "find_differentials"),
                    ("manager_review", {"entry_id": "123", "gameweek": "15"}, "get_manager_team"),
                ]
                for name, args, expected in cases:
                    result = await session.get_prompt(name, args)
                    assert expected in result.messages[0].content.text

    asyncio.run(asyncio.wait_for(check(), timeout=30))


def test_native_prompt_validation():
    from hexfpl_mcp.native import parse_int, validate_label
    import pytest
    for value in ("0", "11", "-1", "abc"):
        with pytest.raises(ValueError):
            parse_int(value, 1, 10, "horizon")
    with pytest.raises(ValueError):
        validate_label("")


def test_account_status_unavailable_over_stdio(tmp_path):
    import os

    async def check(path):
        env = {**os.environ, "HEXFPL_ACCOUNT_SNAPSHOT": path}
        params = StdioServerParameters(command=sys.executable,
                                       args=["-m", "hexfpl_mcp.server"], env=env)
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as session:
                await session.initialize()
                result = await session.call_tool("get_account_status", {})
                assert not result.isError, result.content
                assert result.structuredContent["available"] is False
                assert result.structuredContent["as_of_utc"] is None
                assert result.structuredContent["age_seconds"] is None

    asyncio.run(asyncio.wait_for(check(""), timeout=30))
    asyncio.run(asyncio.wait_for(check(str(tmp_path / "absent.json")), timeout=30))
