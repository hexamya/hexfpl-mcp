# HexFPL MCP

**Development version: 0.9.1.dev0.** Local development preview; live API compatibility and provider authorization have not been verified. See [release audit](docs/release-audit.md) and [changelog](CHANGELOG.md).

A read-only Model Context Protocol server for Fantasy Premier League data and analytics. Unofficial; not affiliated with the Premier League. Uses undocumented public endpoints that may change or become unavailable. Player IDs are season-specific; live scores are provisional. No FPL credentials or LLM API keys required.

## Install and run locally

Requires Python 3.11+. From the project directory:

```sh
python -m pip install -e '.[dev]'
hexfpl-mcp
```

The process speaks MCP over stdio; configure your MCP client to launch `hexfpl-mcp` using its absolute executable path. For local inspection: `npx @modelcontextprotocol/inspector hexfpl-mcp`.

## Client setup

See [client configuration guide](docs/clients.md) for Claude Desktop, Claude Code, Codex, Cursor and VS Code, with copyable JSON/TOML examples. ChatGPT connectivity is documented separately and remains unconfigured. The official Python MCP client is tested in CI; these third-party clients are not yet empirically verified. Use [client evaluation scenarios](docs/client-evaluation.md) to validate a client before use.

## Docker (local development)

```sh
docker build -t hexfpl-mcp:local .
```

Use `docker run --rm -i hexfpl-mcp:local` as the MCP client's stdio subprocess (no TTY). The multi-stage image runs as non-root, and an allowlisted build context excludes local data. Trusted-local HTTP on Linux uses host networking because the CLI binds only to loopback. See [container configuration, security flags and platform limitations](docs/deployment.md). CI builds and smoke-tests both transports; no registry publishing or public deployment.

## Streamable HTTP (local development)

The default transport remains stdio. To launch the local HTTP server:

```sh
hexfpl-mcp --transport streamable-http --port 8000
```

Connect a Streamable HTTP-capable MCP client to `http://127.0.0.1:8000/mcp`. The server uses the SDK v1 stateless JSON response mode. No separate framework or external database is required. HTTP exposes 50 standard non-account tools, three reference resources and three prompts; the three local-account tools are **not registered**, even if a local snapshot is configured. The CLI binds only to loopback. Explicit Host and Origin allowlists enable DNS-rebinding protection. The minimum SDK version is raised to 1.27.2 (includes the 1.23.0 fix for CVE-2025-66416).

This is a trusted-local development transport, not an authenticated public service. Do not tunnel, reverse-proxy or expose it to the internet. Public remote deployment requires authorization, TLS, authentication, request limits and deployment-specific security review. Live FPL access still requires provider permission. CI exercises a real loopback connection, protocol discovery, reference reads, prompt retrieval and rejection of untrusted Host/Origin and local-account tool calls; it makes no live FPL requests.

## MCP-native experience

The server exposes tools, static reference resources and reusable prompts through the official Python MCP SDK. All 53 standard tools carry read-only/non-destructive annotations (behavioral hints, not access controls). Local account tools and the offline forecast are marked closed-world; tools querying public data are open-world. Resources and prompts are network-free and never include account details.

Resources:
- `hexfpl://reference/metrics` — metrics, units and interpretation.
- `hexfpl://reference/windows` — recent-window and sample semantics.
- `hexfpl://reference/workflows` — tool selection and limitations.

Prompts (user-selected workflows, not automatic tool execution):
- `transfer_research(player_a, player_b, horizon="4")`
- `differential_research(position="MID", max_price="7.0", max_ownership="10")`
- `manager_review(entry_id, gameweek)`

Client support for listing resources and prompts varies. The same tools remain callable directly. CI tests discovery, resource reads and prompt retrieval over real stdio. All 53 standard tools publish explicit output schemas derived from TypedDict annotations and validated by the SDK. Streamable HTTP is available in trusted-local mode.

## Structured outputs

All 53 standard tool return contracts live in `src/hexfpl_mcp/schemas.py`. The SDK derives JSON Schema for `tools/list` and validates structured results using Pydantic. Object outputs keep their existing keys; list outputs keep the SDK v1 `{"result": [...]}` envelope in structuredContent. Text output remains supported by the SDK. Required nullable fields are distinct from optional fields; local account authentication flags are always false. Numeric strings in upstream snapshot metrics are preserved, while derived rates are numbers. Variable lineup diagnostic details retain their existing flexible mapping shape.

CI verifies tool discovery schemas and synthetic public-tool round trips over stdio, with no live FPL calls. Clients must inspect the advertised schema and handle MCP errors separately.

## Captain research (v0.4)

`analyze_captains(player_ids, n=5, min_minutes=270, rank_by="points_per_fixture")` compares 2–8 selected players for the published next gameweek. It uses completed prior gameweeks and ranks by a single observed metric: points per documented fixture, points/90, xGI/90, or historical 10+ point fixture frequency. Reports median, population standard deviation, 2-or-fewer point fixture frequency, minutes, coverage, status, upcoming opponent(s), home/away, FDR, and blank/double context. Players with missing ranking data, incomplete current-club history, insufficient minutes, no assigned fixture, started target fixture or non-available status remain visible but unranked.

All observations include documented zero-minute rows where available. Hauls are fixture-level, not gameweek-level; no assumption is made about missing appearances or current club history before transfers. FDR, ownership and fixture count are not combined into an arbitrary score. No expected-points model or automatic captain assignment. See [decision intelligence design](docs/v0.4-design.md).

## Transfer scenarios (v0.4)

Use `evaluate_transfer_scenarios` to compare 1–5 independent normal in-season transfer plans. Each move supplies an outgoing ID, incoming ID and selling price in GBP millions (or null if unknown). Example arguments:

```json
{"squad":[1,2,3,4,5,6,7,8,9,10,11,12,13,14,15],"scenarios":[{"moves":[{"out_id":8,"in_id":16,"selling_price_m":6.0}]}],"bank_m":1.5,"free_transfers":1,"transfers_already_made":0}
```

IDs and prices are illustrative. Buy prices come from the current catalog; selling prices, bank, remaining free transfers and confirmed transfers this gameweek are caller-supplied and unverified. All monetary calculations use integer tenths. Checks final squad quotas, three-per-club limit, ownership within the supplied squad and ordinary 20-transfer cap. Additional hit is four points per transfer beyond remaining free transfers. Unknown inputs remain null and prevent a complete feasibility claim. Scenario statuses: invalid, undetermined, feasible_under_assumptions. No chip, first-deadline, forecast, account verification or execution. See [official rules](https://fantasy.premierleague.com/help/rules) and [FAQs](https://fantasy.premierleague.com/help/faqs).

## Exact starting XI optimization (v0.4)

`optimize_starting_xi(players, must_start=None, must_bench=None)` accepts exactly 15 distinct current-season player IDs with explicit single-gameweek objective scores, one per player: `{"player_id": 1, "score": 6.25}`. Scores may be negative, are bounded to ±1000, and use exact integer units of 0.0001. The catalog provides positions; a full legal squad composition is required.

The objective is the sum of 11 starters' scores plus the captain's score (normal double captaincy). Enumerate all 1,365 XI subsets, reject illegal formations and optional starter/bench locks, and choose the highest objective; tie-break by lexicographically smallest sorted XI IDs and highest scoring captain (lowest ID on ties). Returns the proven optimum for this specified finite problem and the best lineup for each feasible formation. Vice-captain is the next highest-scoring starter; reserve goalkeeper first, then outfield bench in descending score order. Those latter choices are heuristics, not probabilistic autosub optimization. No predictions, chips, new squad budget, transfers, deadlines or account mutations. Players not marked available are flagged rather than silently excluded; use scores and must_bench to express availability assumptions. Infeasible locks return an explicit status, not a guessed lineup.

## New-squad optimization (optional solver)

Install from the repository with `python -m pip install -e '.[solver]'`. The normal installation and default Docker image remain lightweight; the optimizer returns an actionable error if SciPy/NumPy are absent. Development tests install the solver extra dependencies.

`optimize_squad(players, budget_m=100.0, must_include=None, exclude=None)` selects a 15-player squad, starting XI and normal captain from 15–200 explicitly scored candidates. The model uses binary squad, starter and captain indicators, position quotas, maximum three per club, exact integer price units, budget, and inclusion/exclusion locks. Objective is XI score plus captain score; bench score has zero weight. SciPy/HiGHS runs with a 15-second limit, zero requested relative MIP gap, and one solve at a time per process. All incumbents are independently checked for integrality, budget and constraints.

Returns solver status, upper bound and relative gap when available, or explicit infeasibility/time limit/error. A feasible time-limited result is not a proven optimum. Optimality is solver-reported for the supplied candidate pool, not the full league or actual future scores. Equal optima may differ by solver version; vice and bench order are heuristic. No predictions, chip simulation, account writes, transfers or selling-price calculations. See [design](docs/v0.4-design.md).

## Experimental expected-points baseline (offline)

`estimate_points(snapshot, window=5, min_history=3)` estimates next-gameweek points from explicit pre-deadline snapshots, without live requests. Uses linearly recency-weighted historical fixture points times the declared target fixture count, alongside an unweighted mean baseline. Strict timestamp, duplicate and target-overlap checks; unknown forecasts remain null. The output includes optimizer-compatible score candidates for available estimates. This is an unvalidated baseline, not a calibrated predictive model; it does not model injuries, opponent strength or projected minutes. Caller-attested timestamps and coverage cannot establish historical data integrity. See [forecast design](docs/forecast.md) and [synthetic input](examples/forecast-snapshot.example.json).

## Empirical evaluation (v0.5)

See the [historical data source assessment](docs/data-sources.md) and [evaluation protocol](docs/evaluation-protocol.md). CI produces a synthetic backtest report, with exact input hashes. Real historical data authorization, provenance and empirical results remain open gates; no claims of real-world predictive improvement.

## Historical dataset preparation (offline CLI)

`hexfpl-prepare --manifest /path/to/manifest.json --output /path/to/new-output` converts caller-authorized local raw FPL JSON archives to the backtest contract. Explicit pre/post capture references, checked outcomes, prior history coverage and input hashes; no downloads or inferred capture times. See [dataset preparation](docs/dataset-preparation.md). Real data still requires authorization and verified provenance.

## Historical backtesting (offline CLI)

```sh
hexfpl-backtest --snapshots examples/backtest-snapshots.example.json --outcomes examples/backtest-outcomes.example.json > report.json
```

Evaluate fixed-parameter chronological snapshots against separately supplied final points. Report paired MAE, RMSE, bias, relative MAE skill and coverage overall, by round and by scheduled fixture count. No API requests, tuning or imputation. The included sample is synthetic; genuine historical accuracy remains unverified. See [backtesting guide](docs/backtesting.md). The CLI avoids sending bulk data through MCP.

## Market intelligence (v0.6)

- `get_price_predictions`: official published projected progress at a future price deadline, separate rises/falls, optional player IDs and lock/calibration states. Percent is threshold progress, not probability.
- `get_player_price_history`: current list price, season/event price change and fixture-level historical price observations, not a daily archive.
- `get_transfer_market`: most bought/sold and signed net event transfers; not rolling 24h data.
- `get_manager_transfer_status`: reconstruct opening free transfers from complete public history under standard 2026/27 rules. Remaining transfers now need user-supplied confirmed transfer count; no active-chip inference. Unknowns stay unknown.
- `get_player_risks`: FPL status, news, scout risks and price locks; absence of flags is not proof of safety.

All five are read-only and use existing public endpoint/cache boundaries. No new provider or database. See [FPL season updates](https://fantasy.premierleague.com/help/new) and [rules/FAQs](https://fantasy.premierleague.com/help/faqs).

## Manager intelligence (v0.7)

- `get_manager_context`: public manager report with last locked squad, permanent squad (Free Hit rollback), starting FT and chip inventory.
- `get_manager_chips`: conditional chip availability under standard 2026/27 two-half rules.
- `get_expected_points`: provider ep_next for aligned next gameweek only; no later-week extrapolation.
- `recommend_transfers`: bounded single/double shortlist with optimized XI/captain gain, optional entry ID for last permanent squad and provider scores, conditional affordability and hits.
- `plan_manager_squad`: simulate 1–5 consecutive future weeks with caller-supplied scores, sale/buy prices, bank, FT and chip history. Free Hit restores squad/bank. No account changes.

## Live intelligence (v0.8)

- `get_manager_live_status`: live gross/net points, reported vs conditional autosubs, captain fallback and chip multipliers. Bonus is already included by FPL. No partial sums for unknown scoring players.
- `get_live_rank`: FPL's reported current rank and previous gameweek change; no independently calculated global post-autosub rank.
- `get_effective_ownership`: exact EO of 1–4 explicitly selected public entries, or a fresh operator-provisioned aggregate cohort. Never extrapolates sample EO.
- `analyze_manager_rank_risk`: relative points exposure against 1–3 selected rivals or a configured aggregate cohort, not estimated rank movement.
- `get_safety_score`: conditional target-rank points threshold from a supplied or configured same-gameweek population histogram (15-minute freshness bound); absent histogram returns unavailable, with previous rank context.

Optional operator-provisioned aggregate cohort and rank files are supported through a bounded read-only adapter; see [aggregate contract](docs/live-aggregate.md). No source is configured automatically, and no direct third-party access or bot database access is added. See [FPL FAQ](https://fantasy.premierleague.com/help/faqs) and [2026/27 updates](https://fantasy.premierleague.com/help/new).

## Advanced analytics (v0.9)

- `get_manager_leagues`: public Classic and H2H memberships.
- `get_league_standings`: one upstream standings request, full page of up to **50 rows** by default, page/phase and `has_next`; not limited by the separate manager comparison cap.
- `compare_managers`: 2–20 arbitrary entry IDs, current public profiles, optional locked squads and sample template/EO; explicit partial coverage.
- `analyze_transfer_performance`: immediate raw player-point gain minus reported hits in 1–6 checked gameweeks, excluding transfer chips/chains and incomplete data. Not a counterfactual team score.
- `get_player_career`: FPL published seasonal summaries and current partial season.
- `get_player_opponent_history`: current-season checked opponent fixture records only.

## Optional private HexFPL predictions

When `HEXFPL_PRIVATE_API_URL` and `HEXFPL_PRIVATE_API_TOKEN` are configured, one additional data-only tool, `get_hexfpl_predictions`, is registered. It returns paginated forecast rows, not recommendations. The projection provider and its methodology are private; see the [versioned data contract](docs/private-predictions.md). No private address, secret, upstream implementation or model weights are included.

Two new standard tools are independent of any prediction provider: `optimize_multiweek_lineup` and `optimize_multiweek_transfers`. Supply weekly scores from any source, optional captain locks, and configurable utility weights; unknown scores remain unknown. Transfer rankings are bounded, conditional on caller finances and FT, and report search coverage. AI reasoning can combine forecast data with public stats and strategy instead of accepting a black-box recommendation.

## Cup and H2H matches (v0.9.2)

- `get_manager_cup_matches(entry_id, gameweek=None)`: public entry cup match records, qualification state and opponent IDs; missing fixtures do not establish elimination. The upcoming gameweek is identified separately.
- `get_h2h_matches(league_id, entry_id=None, gameweek=None, page=1, limit=50)`: one public H2H fixtures/results page, checked filters, reported scores, opponent IDs, and pagination.

Uses `entry/{id}/` cup fields and `leagues-h2h-matches/league/{id}/` (unofficial public endpoints; H2H may be unavailable or restricted). No personal account-holder fields or authentication. Scheduled zero scores are not final draws; no inferred cup winner from equal points. Tests are synthetic, not a guarantee of upstream availability. See [FPL API reference](https://github.com/jakesmith1997-sfc/fpl-api).

## Advanced season statistics (v0.10)

- `get_club_stats` and `compare_clubs`: checked fixture totals with optional advanced club metrics; home/away filters are fixture-only.
- `get_advanced_player_stats`: public season values plus optional advanced metrics for explicit player IDs.
- `rank_players_by_metric`: season ranking with club/position/minutes filters, per-90 and pagination.

See [the normalized advanced statistics snapshot contract](docs/advanced-statistics.md). Missing advanced data is not zero. No third-party data or producer credentials are bundled.

## Tools

- `estimate_points(snapshot, window=5, min_history=3)` (offline, experimental)

- `optimize_squad(players, budget_m=100.0, must_include=None, exclude=None)` (optional solver extra)

- `optimize_starting_xi(players, must_start=None, must_bench=None)`

- `evaluate_transfer_scenarios(squad, scenarios, bank_m=None, free_transfers=None, transfers_already_made=None)`

- `analyze_captains(player_ids, n=5, min_minutes=270, rank_by="points_per_fixture")`

- `search_players(query='', limit=10, ...filters, sort_by, order)`
- `get_gameweek()`
- `get_player_stats(player_id, window, n, venue)`
- `compare_players(player_ids, window, n, venue)`
- `get_fixtures(gameweek, n=1, clubs=None)`
- `get_fixture_outlook(start_gameweek=None, n=5, clubs=None, sort_by='average_fdr')`
- `get_live_points(gameweek, player_ids)`
- `find_differentials(max_ownership, max_price, min_minutes, limit)` — shared discovery filters; defaults to FPL form, not a forecast.

- `get_manager_profile(entry_id)`
- `get_manager_team(entry_id, gameweek)`
- `get_manager_history(entry_id, include_transfers=False, transfer_limit=50)`

- `preview_lineup(squad, starting_ids, captain_id, vice_captain_id, bench_order, gameweek=None, new_squad_budget_m=None)`

- `get_account_status()`
- `get_my_profile()`
- `get_my_team()`

## Local account context (no live login)

The account provider is disabled by default and available only in stdio mode. For a local, single-user MCP process, set the environment variable `HEXFPL_ACCOUNT_SNAPSHOT` to the absolute path of a JSON file you manually create with your own fantasy information. See [synthetic example](examples/account-snapshot.example.json). Keep the real file outside the repository, restrict OS file permissions, and configure this environment variable only for trusted local clients. Do not put passwords, cookies, access tokens or refresh tokens in the file. The tools expose this fantasy information to the MCP client/model when called; do not use it in a shared server or with an untrusted client.

Money inputs are integer tenths of GBP millions (65 means £6.5m); unknown optional values may be omitted or null. Set the correct season, actual capture time in UTC, and gameweek. IDs in the example are fictional placeholders. Supply all 15 picks in position order with captain/vice flags; chip status is manually reported, not inferred. The local file is re-read on each call. The response explicitly marks data as user-supplied, unauthenticated and not live. No arbitrary file path is accepted by a tool. No account updates are made. A provider interface permits later integration if the provider authorizes third-party access.

Official [FPL terms](https://fantasy.premierleague.com/help/terms) restrict automated access. The live authentication adapter and write tools remain unimplemented pending provider permission and an approved authorization mechanism. Never extract browser tokens or submit login credentials to the MCP. See [account design](docs/account-integration.md).

## Lineup preview

Validate a caller-supplied 15-player squad, starting XI, captain/vice and bench. Bench order must be the reserve goalkeeper followed by the three outfield substitutes in priority order. Checks squad quotas (2 GKP, 5 DEF, 5 MID, 3 FWD), all eight legal formations, uniqueness, membership and captaincy. Optional gameweek reports deadline status separately from structural validity. Player availability warnings do not automatically invalidate a lineup.

For an existing squad, club-limit excess is a warning because real-life transfers can temporarily cause four or more players from a club. For a new squad only, supply `new_squad_budget_m` to enforce the three-per-club rule and budget at current list prices, in GBP millions. This is not a transfer budget or a calculation of sale prices. No changes are submitted. The tool does not verify account ownership, transfer legality, chip status, or optimize points.

References: [FPL rules](https://fantasy.premierleague.com/help/rules), [FPL FAQs](https://fantasy.premierleague.com/help/faqs).

## Manager intelligence

Use a numeric FPL entry ID, not account credentials. Public profile includes reported rank, points and last-deadline finances; personal account identifiers are omitted. Public picks expose reported starting order, captain/vice flags, scoring multipliers, chip, auto substitutions and current player catalog enrichment. Current catalog prices and clubs must not be interpreted as historical purchase/sale prices or clubs. Historical financial values are converted from tenths of GBP millions; nulls remain unknown.

History includes current gameweek reports, past-season summaries, chips played and reported transfer counts/costs. Request the optional transfer log for the latest 1–200 published transactions and historical transaction prices. Empty logs and unavailable data are distinct. Public picks may be unavailable until the deadline and can change as scores are processed. None of these tools access the editable squad, current bank, free transfers, or remaining chips.

Endpoints follow the unofficial [FPL API reference](https://github.com/jakesmith1997-sfc/fpl-api); tested with synthetic responses, not live accounts. Check provider terms and permissions before automated use. No access-control bypass or authenticated mutation is implemented.

## Player discovery (v0.2 development)

Search by accent-insensitive name or leave the query empty to discover players. Combine position (GKP/DEF/MID/FWD), clubs (exact short/full names or ID strings), price and ownership ranges, minimum minutes and available-only status. All bounds are inclusive.

Example: `search_players(position="MID", max_price=7, max_ownership=10, min_minutes=450, available_only=true, sort_by="xgi_per_90", limit=10)` (MCP JSON argument semantics; use lowercase true in JSON).

Supported rankings: name, points, form, price_m, ownership_pct, minutes, starts, goals, assists, xg, xa, xgi, xgc, clean_sheets, defensive_contributions, bonus, bps, ict, points_per_90, xg_per_90, xa_per_90, xgi_per_90, points_per_million, transfers_in_event, transfers_out_event, net_transfers_event. Ascending/descending order; ties use player ID. Unknown sort values are excluded. Rate rankings require positive minutes; choose a sensible minimum sample, e.g. 450 minutes. Points per million uses current list price, not purchase/sale price.

Discovery uses one cached bootstrap snapshot (season totals, published FPL form and event transfer counts), not a last-N history scan. Use compare_players for detailed recent-window analysis of shortlisted players. No league-wide recent-window ranking is claimed. No predictions or arbitrary composite scores.

## Recent player analysis (v0.2 development)

Both player tools support three window types:
- `gameweeks` (default): last N finished gameweeks, including blanks and doubles.
- `team_matches`: last N documented finished fixture rows, including zero-minute rows. Missing historical team membership is not inferred.
- `appearances`: last N finished fixtures with positive recorded minutes.

`n` is 1–38 (default 5); `venue` is all, home or away and filters AFTER the window is selected. Compare 2–5 distinct players. Results include totals, per-90 and per-appearance metrics, home/away splits, included fixture IDs, coverage counts and warnings. Missing values are null, not zero. A total is null if any contributing row lacks the metric. Unmatched current-club fixtures are flagged, not counted as appearances or absences.

Examples: compare two transfer targets over five completed gameweeks, or compare their last five appearances to assess on-pitch production. These are descriptive statistics, not forecasts. Compare minutes and coverage before interpreting rates.

## Fixture intelligence

Compare any clubs or the entire league across 1–10 published gameweeks. By default, the outlook begins at the next gameweek as reported by FPL; the default horizon is shortened at season end. Explicit ranges must remain within GW1–38. Match list output remains compatible with the original one-gameweek call.

Each club includes opponent, home/away, own published FDR, kickoff/status, blank/double/multiple gameweeks, total fixture count, rating coverage and unassigned fixtures. Unassigned matches are shown separately rather than guessed into a future week; blank/double status is provisional. Sort by average FDR (ascending), fixture count or easy fixtures (descending), or club name. Mean FDR weights each scheduled match equally; it is a descriptive ordinal heuristic, not a probability or points forecast. Unknown or invalid ratings make the mean and easy/hard counts null; blanks are not assigned a difficulty.

Example MCP arguments for `get_fixture_outlook`: `{"n": 4, "clubs": ["ARS", "LIV"], "sort_by": "average_fdr"}`. Combine this with player discovery and compare_players for transfer research without inventing expected points.

## Development

Run `python -m pytest -q`. Core tests use mocked responses. Public remote deployment, authenticated account integration, optimization and predictive modeling are planned, not implemented. Verify provider permission before any automated live access or public deployment.

## License

MIT.

See [reliable workflows](docs/reliable-workflows.md) for multilingual entity lookup, named-fixture and transfer evidence workflows, opt-in diagnostics and offline evaluation.
