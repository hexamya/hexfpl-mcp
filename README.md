# HexFPL MCP

A read-only Model Context Protocol server for Fantasy Premier League data and analytics. Unofficial; not affiliated with the Premier League. Uses undocumented public endpoints that may change or become unavailable. Player IDs are season-specific; live scores are provisional. No FPL credentials or LLM API keys required.

## Install and run locally

Requires Python 3.11+. From the project directory:

```sh
python -m pip install -e '.[dev]'
hexfpl-mcp
```

The process speaks MCP over stdio; configure your MCP client to launch `hexfpl-mcp` using its absolute executable path. For local inspection: `npx @modelcontextprotocol/inspector hexfpl-mcp`.

## Tools

- `search_players(query, limit)`
- `get_gameweek()`
- `get_player_stats(player_id)`
- `get_fixtures(gameweek)`
- `get_live_points(gameweek, player_ids)`
- `find_differentials(max_ownership, max_price, min_minutes, limit)` — heuristic based on FPL form, not a forecast.

## Development

Run `python -m pytest -q`. Core tests use mocked responses. Remote Streamable HTTP deployment, manager/team analysis, optimization and predictive modeling are planned, not implemented. Check current FPL usage terms before public deployment.

## License

MIT.
