# MCP client setup

Status: configuration examples reviewed against published documentation on
2026-12-09. The official Python MCP client is exercised in automated stdio,
loopback HTTP and Docker tests. Third-party desktop applications and coding
agents have not been installed or tested here; these are setup guides, not
certified compatibility claims.

## Install once

Clone the repository, enter it, and create a virtual environment.

Linux/macOS:
```sh
python3 -m venv .venv
.venv/bin/python -m pip install -e .
```

Windows PowerShell:
```powershell
py -3.12 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -e .
```

Replace the placeholder executable in each example with the absolute path
to that environment's Python. On Windows use e.g.
`C:/projects/hexfpl-mcp/.venv/Scripts/python.exe` (forward slashes work
in JSON). No virtual-environment activation is necessary. Merge entries into
existing configuration files rather than replacing unrelated servers.

## Claude Desktop

Use [example](../examples/clients/claude-desktop.json) in
`claude_desktop_config.json` under the application configuration directory
(Windows: %APPDATA%/Claude; macOS: ~/Library/Application Support/Claude).
Fully quit and reopen the app. Inspect the available MCP tools.
Reference: https://py.sdk.modelcontextprotocol.io/get-started/real-host/

## Claude Code

```sh
claude mcp add --transport stdio hexfpl -- /ABSOLUTE/PATH/.venv/bin/python -m hexfpl_mcp.server
claude mcp list
```

For Windows replace the launcher path with the quoted absolute Python path.
Use /mcp in a session to inspect availability. For trusted local HTTP,
start the local server first and use:

```sh
claude mcp add --transport http hexfpl-http http://127.0.0.1:8000/mcp
```

Reference: https://code.claude.com/docs/en/mcp

## Codex

```sh
codex mcp add hexfpl -- /ABSOLUTE/PATH/.venv/bin/python -m hexfpl_mcp.server
codex mcp list
```

Or merge [TOML example](../examples/clients/codex.toml) into
~/.codex/config.toml. For a trusted local HTTP connection:
`codex mcp add hexfpl-http --url http://127.0.0.1:8000/mcp`.
Reference: https://developers.openai.com/codex/mcp

## Cursor

Merge [example](../examples/clients/cursor.json) into .cursor/mcp.json.
Review and enable the server in the client's MCP settings. The configuration
shape is based on the SDK host guide; actual client version and current
product naming/settings may vary.
Reference: https://py.sdk.modelcontextprotocol.io/get-started/real-host/

## VS Code

Merge [example](../examples/clients/vscode.json) into .vscode/mcp.json
for editor-managed MCP configuration. Select MCP: Add Server or the current
MCP customization flow if the installed Copilot harness manages its own
configuration; approve workspace trust and inspect the tool list.
Reference: https://code.visualstudio.com/docs/agents/reference/mcp-configuration

## ChatGPT

A cloud conversation cannot directly reach the user's loopback URL or launch
a local stdio subprocess. Current OpenAI documentation describes public HTTPS
and Secure MCP Tunnel connections through Plugins > Add custom MCP server,
subject to account/workspace eligibility. Neither route is configured or
tested here. Do not expose this development server through a tunnel or
reverse proxy before access, authorization, and deployment security gates
are satisfied. Never forward the stdio personal snapshot tools to a shared
client. ChatGPT tool support does not imply UI support for every MCP resource
or prompt.

References:
- https://developers.openai.com/plugins/deploy/connect-chatgpt
- https://developers.openai.com/api/docs/guides/secure-mcp-tunnels

## Safe verification

Ask the local client to call get_account_status (stdio) with no snapshot
configured: available=false, authenticated=false, live=false, and both
timestamp fields null. Read hexfpl://reference/windows if the client supports
resources, and get the transfer_research prompt with fictional names if
prompts are supported. Prompt retrieval itself performs no network requests;
do not execute the resulting data-tool workflow without provider permission.
Use invalid compare_players IDs [1, 1] to confirm a tool error without
requesting live data. See [evaluation scenarios](client-evaluation.md).

For debugging use MCP Inspector. Check absolute executable paths, restart
the client after config changes, and inspect stderr. stdio may appear silent
while waiting for JSON-RPC; do not add logging to stdout. HTTP is loopback
only and never exposes local account tools. Do not share personal snapshots
with clients you do not trust.
