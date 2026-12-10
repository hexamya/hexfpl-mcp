"""Real loopback transport smoke and access-boundary checks; no FPL requests."""
import asyncio
import json
import os
import socket
import subprocess
import sys
import time
from datetime import datetime, timezone

import httpx
import pytest
from mcp import ClientSession
from mcp.client.streamable_http import streamablehttp_client
from pydantic import AnyUrl


def test_http_port_validation():
    from hexfpl_mcp.server import create_http_server

    for port in (0, -1, 65536, True):
        with pytest.raises(ValueError):
            create_http_server(port)


def test_http_roundtrip_and_local_account_isolation(tmp_path):
    # Deliberately configure valid private data. HTTP must not publish it.
    path = tmp_path / "account.json"
    path.write_text(json.dumps({
        "schema_version": 1, "entry_id": 987654321, "season": "2026/27",
        "as_of_utc": datetime.now(timezone.utc).isoformat(), "gameweek": 15,
        "picks": [{"player_id": i, "position": i, "is_captain": i == 1,
                   "is_vice_captain": i == 2} for i in range(1, 16)]
    }), encoding="utf-8")
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    url = f"http://127.0.0.1:{port}/mcp"
    env = {**os.environ, "HEXFPL_ACCOUNT_SNAPSHOT": str(path)}
    with (tmp_path / "server.log").open("w+") as log:
        process = subprocess.Popen(
            [sys.executable, "-m", "hexfpl_mcp.server", "--transport", "streamable-http",
             "--port", str(port)], env=env, stdout=log, stderr=log,
        )
        try:
            deadline = time.monotonic() + 15
            while time.monotonic() < deadline:
                if process.poll() is not None:
                    log.seek(0)
                    pytest.fail("HTTP startup failed: " + log.read())
                try:
                    with socket.create_connection(("127.0.0.1", port), timeout=0.25):
                        break
                except OSError:
                    time.sleep(0.1)
            else:
                pytest.fail("HTTP server did not listen")

            async def check():
                async with streamablehttp_client(url) as (read, write, _):
                    async with ClientSession(read, write) as session:
                        await session.initialize()
                        tools = (await session.list_tools()).tools
                        assert len(tools) == 22
                        assert {"get_account_status", "get_my_profile", "get_my_team"}.isdisjoint(
                            {tool.name for tool in tools})
                        assert all(tool.outputSchema and tool.annotations.readOnlyHint for tool in tools)
                        forecast_tool = next(t for t in tools if t.name == "estimate_points")
                        assert forecast_tool.annotations.openWorldHint is False
                        prediction = await session.call_tool("estimate_points", {"snapshot": {"season":"2024/25","target_gameweek":4,"as_of_utc":"2024-09-10T12:00:00Z","deadline_utc":"2024-09-14T10:00:00Z","players":[{"player_id":1,"history_complete":True,"target_fixture_ids":[10,11],"history":[{"fixture_id":1,"gameweek":1,"kickoff_utc":"2024-08-17T15:00:00Z","available_at_utc":"2024-08-18T12:00:00Z","points":2,"minutes":90},{"fixture_id":2,"gameweek":2,"kickoff_utc":"2024-08-24T15:00:00Z","available_at_utc":"2024-08-25T12:00:00Z","points":0,"minutes":0},{"fixture_id":3,"gameweek":3,"kickoff_utc":"2024-08-31T15:00:00Z","available_at_utc":"2024-09-01T12:00:00Z","points":10,"minutes":90}]}]}})
                        assert not prediction.isError, prediction.content
                        assert prediction.structuredContent["score_candidates"][0]["score"] == 10.6667
                        assert len((await session.list_resources()).resources) == 3
                        assert len((await session.list_prompts()).prompts) == 3
                        response = await session.read_resource(AnyUrl("hexfpl://reference/metrics"))
                        assert "xgi_per_90" in json.loads(response.contents[0].text)["discovery_sort_metrics"]
                        prompt = await session.get_prompt("manager_review", {"entry_id": "123", "gameweek": "15"})
                        assert "get_manager_team" in prompt.messages[0].content.text
                        denied = await session.call_tool("get_my_team", {})
                        assert denied.isError and "987654321" not in str(denied)
                        invalid = await session.call_tool("compare_players", {"player_ids": [1, 1]})
                        assert invalid.isError

            asyncio.run(asyncio.wait_for(check(), timeout=30))
            headers = {"Accept": "application/json, text/event-stream",
                       "Content-Type": "application/json"}
            payload = {"jsonrpc": "2.0", "id": 1, "method": "initialize",
                       "params": {"protocolVersion": "2025-11-25", "capabilities": {},
                                  "clientInfo": {"name": "test", "version": "1"}}}
            with httpx.Client(timeout=5, trust_env=False) as http:
                bad_origin = http.post(url, headers={**headers, "Origin": "https://untrusted.example"}, json=payload)
                assert bad_origin.status_code == 403
                bad_host = http.post(url, headers={**headers, "Host": "untrusted.example"}, json=payload)
                assert bad_host.status_code == 421
        finally:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait(timeout=5)
