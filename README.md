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
- `get_player_stats(player_id, window, n, venue)`
- `compare_players(player_ids, window, n, venue)`
- `get_fixtures(gameweek)`
- `get_live_points(gameweek, player_ids)`
- `find_differentials(max_ownership, max_price, min_minutes, limit)` — heuristic based on FPL form, not a forecast.

## Recent player analysis (v0.2 development)

Both player tools support three window types:
- `gameweeks` (default): last N finished gameweeks, including blanks and doubles.
- `team_matches`: last N documented finished fixture rows, including zero-minute rows. Missing historical team membership is not inferred.
- `appearances`: last N finished fixtures with positive recorded minutes.

`n` is 1–38 (default 5); `venue` is all, home or away and filters AFTER the window is selected. Compare 2–5 distinct players. Results include totals, per-90 and per-appearance metrics, home/away splits, included fixture IDs, coverage counts and warnings. Missing values are null, not zero. A total is null if any contributing row lacks the metric. Unmatched current-club fixtures are flagged, not counted as appearances or absences.

Examples: compare two transfer targets over five completed gameweeks, or compare their last five appearances to assess on-pitch production. These are descriptive statistics, not forecasts. Compare minutes and coverage before interpreting rates.

## Development

Run `python -m pytest -q`. Core tests use mocked responses. Remote Streamable HTTP deployment, manager/team analysis, optimization and predictive modeling are planned, not implemented. Check current FPL usage terms before public deployment.

## License

MIT.
