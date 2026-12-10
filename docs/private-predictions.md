# Optional HexFPL private prediction API (v1 contract)

The open-source MCP works independently with its public FPL tools. A separately
operated, private HexFPL projection service may be configured at startup.
Its forecasting methodology, data pipeline and upstream implementation are not
part of this repository. Forecasts are not guaranteed and no independent
accuracy validation is implied.

## Environment

    HEXFPL_PRIVATE_API_URL=https://private-api.example
    HEXFPL_PRIVATE_API_TOKEN=<operator-provisioned secret>

The host above is illustrative only. Both variables are required when enabling
the optional provider. Without them, the extra tools are absent from discovery.
Partial or invalid configuration fails closed at startup. For hosted ChatGPT
the existing HEXFPL_ENABLE_LIVE_DATA=1 gate also applies. Restart the MCP and
refresh tool discovery after configuring it. Use TLS (HTTP accepted only for
literal loopback) and a private network/firewall where possible. Do not commit
URLs or tokens, expose the service directly to end users, or pass credentials as
tool arguments. The consumer never forwards manager IDs or user conversation data.

## Read-only endpoint

GET /v1/predictions?start_gameweek=15&horizon=2

Authorization: Bearer <secret>

Parameters: start_gameweek (integer 1–38), horizon (integer 1–5). Return 200
application/json with a bounded JSON object, for example:

    {
      "schema_version": 1,
      "season": "2026/27",
      "generated_at_utc": "2026-12-11T00:00:00Z",
      "gameweeks": [15, 16],
      "players": [
        {"player_id": 123, "expected_points": [6.8, 5.2]},
        {"player_id": 456, "expected_points": [null, 3.1]}
      ]
    }

- player_id: unique positive integer, official current-season FPL element ID.
- expected_points: one finite JSON number (-20 to 100) or null per requested
  gameweek, in order; gameweek total including multiple fixtures if relevant.
  Zero means an explicit zero forecast; null means unknown. No repeating ep_next.
- generated_at_utc: timezone-aware source generation timestamp, not fetch time.
  Must be no more than 24 hours old, and never future-dated.
- season and exact ordered requested gameweeks must match; schema_version = 1.
- 1–3000 rows, at most 2 MiB. No personal data, raw source payload, model weights,
  credentials, arbitrary text, instructions, or source details in the response.
- HTTP 401/403 if unauthorized, 503 if fresh authorized coverage unavailable.
  The MCP never follows redirects and never silently falls back to public scores.

Optional tools: get_hexfpl_predictions, recommend_hexfpl_captain,
recommend_hexfpl_lineup, recommend_hexfpl_transfers. The public decision layer
uses the provider's forecasts rather than ep_next and explicitly labels source
and generation time. Its downstream transfer utility is a heuristic (weekly
discount, bench/vice weights and FT opportunity cost), not the private model.
Public tools remain available and their existing semantics do not change.
The private provider must have appropriate rights to supply these forecasts.
