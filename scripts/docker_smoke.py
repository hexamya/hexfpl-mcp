"""Container smoke tests with no live FPL requests; invoke after docker build."""
import asyncio
import json
import socket
import subprocess
import sys
import time
import uuid

from mcp import ClientSession, StdioServerParameters
from mcp.client.stdio import stdio_client
from mcp.client.streamable_http import streamablehttp_client
from pydantic import AnyUrl


RESTRICTIONS = ["--read-only", "--cap-drop=ALL", "--security-opt=no-new-privileges",
                "--tmpfs", "/tmp:rw,nosuid,nodev,noexec,size=32m"]


def run(*args):
    return subprocess.check_output(["docker", *args], text=True).strip()


async def stdio_smoke(image):
    params = StdioServerParameters(command="docker", args=[
        "run", "--rm", "-i", "--network", "none", *RESTRICTIONS, image,
    ])
    async with stdio_client(params) as (read, write):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = (await session.list_tools()).tools
            assert len(tools) == 53
            assert all(t.outputSchema and t.annotations.readOnlyHint for t in tools)
            result = await session.call_tool("get_account_status", {})
            assert not result.isError, result.content
            assert result.structuredContent["available"] is False
            assert result.structuredContent["as_of_utc"] is None
            ref = await session.read_resource(AnyUrl("hexfpl://reference/metrics"))
            assert "xgi_per_90" in json.loads(ref.contents[0].text)["discovery_sort_metrics"]


async def http_smoke(url):
    async with streamablehttp_client(url) as (read, write, _):
        async with ClientSession(read, write) as session:
            await session.initialize()
            tools = (await session.list_tools()).tools
            assert len(tools) == 50
            assert {"get_my_team", "get_my_profile", "get_account_status"}.isdisjoint(
                {t.name for t in tools})
            assert len((await session.list_prompts()).prompts) == 3
            assert len((await session.list_resources()).resources) == 3
            invalid = await session.call_tool("compare_players", {"player_ids": [1, 1]})
            assert invalid.isError


def main():
    image = sys.argv[1] if len(sys.argv) > 1 else "hexfpl-mcp:local"
    assert run("image", "inspect", "--format", "{{.Config.User}}", image) == "10001:10001"
    uid = run("run", "--rm", "--network", "none", *RESTRICTIONS,
              "--entrypoint", "python", image, "-c",
              "import os; from importlib.metadata import version; assert version('hexfpl-mcp') == '0.10.0.dev0'; print(os.getuid())")
    assert uid == "10001"
    asyncio.run(asyncio.wait_for(stdio_smoke(image), timeout=40))
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
    name = "hexfpl-smoke-" + uuid.uuid4().hex
    try:
        run("run", "-d", "--name", name, "--network", "host", *RESTRICTIONS,
            image, "--transport", "streamable-http", "--port", str(port))
        deadline = time.monotonic() + 20
        while time.monotonic() < deadline:
            if run("inspect", "--format", "{{.State.Running}}", name) != "true":
                raise RuntimeError("HTTP container exited: " + run("logs", name))
            try:
                with socket.create_connection(("127.0.0.1", port), timeout=0.25):
                    break
            except OSError:
                time.sleep(0.2)
        else:
            raise RuntimeError("HTTP container did not listen")
        asyncio.run(asyncio.wait_for(http_smoke(f"http://127.0.0.1:{port}/mcp"), timeout=30))
    finally:
        subprocess.run(["docker", "rm", "-f", name], check=False)
    print("Container stdio and HTTP smoke tests passed.")


if __name__ == "__main__":
    main()
