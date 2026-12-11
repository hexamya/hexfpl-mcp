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
      "fetched_at_utc": "2026-12-11T00:03:00Z",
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
- generated_at_utc: verified source generation timestamp, or null if unknown.
- fetched_at_utc: the time the publisher received the forecast, if known.
- recorded_at_utc: the time a producer recorded the forecast, if known.
  At least one of the three timestamps is required. Known timestamps must be
  timezone-aware, in chronological order, and at or before the current time.
  The oldest known timestamp must be no more than 24 hours old. A recent
  observation cannot establish an unknown source generation time.
- season and exact ordered requested gameweeks must match; schema_version = 1.
- 1–3000 rows, at most 2 MiB. No personal data, raw source payload, model weights,
  credentials, arbitrary text, instructions, or source details in the response.
- HTTP 401/403 if unauthorized, 503 if fresh authorized coverage unavailable.
  The MCP never follows redirects and never silently falls back to public scores.

Only one optional tool is registered: get_hexfpl_predictions. It retrieves
forecast rows with optional player ID/position filters, ID or total-xP sort and
pagination; it does not select a captain, lineup, or transfers. Current catalog
players without predictions are returned as null. Generation, fetch and
recording times are identified separately.

The public optimize_multiweek_lineup and optimize_multiweek_transfers tools
are always registered in live public-data mode, with or without the private
provider. They consume explicit caller score arrays, not private API calls.
An AI can use forecasts as supplied, combine them with other evidence, adjust
scores to reflect a strategy, or use a completely different forecast source.
Optional per-week captain locks and configurable utility weights let the caller
express preferences. No model performance claim is made. The private provider
must have appropriate rights to supply these forecasts.

Future data contracts (ownership, rank distributions, historical and advanced
stats) can be added separately when their source coverage and authorization are
verified; they are not implemented by this contract.
