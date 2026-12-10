# Changelog

## 0.9.1.dev0 — development

- Data-first: one optional private projection retrieval tool, explicit source/freshness, pagination and no silent ep_next fallback.
- Two standard provider-independent multiweek lineup and transfer utilities consuming caller scores and configurable strategy weights. Standard catalog: 40 public, 43 stdio; +1 only with private API configuration.

## 0.9.0.dev0 — development

- Six read-only advanced analytics tools: public memberships, full 50-row Classic/H2H standings pages, bounded manager comparisons/template, immediate transfer performance, player career and opponent history.
- Typed contracts, privacy allowlists and synthetic 50-row/one-request regression tests.

## 0.8.0.dev0 — development

- Live manager scores and conditional autosubs, reported rank change, selected-cohort EO and score exposure, caller-supplied rank histogram safety thresholds.
- Typed contracts, bounded sample requests and synthetic regressions; optional bounded read-only aggregate snapshot adapter (no provider configured).

## 0.7.0.dev0 — development

- Manager context, chip inventory, published next-week expected points, bounded transfer recommendations, explicit multiweek scenario planner.
- Typed contracts and synthetic tests; no new data provider or account access.

## 0.6.0.dev0 — development

- Five read-only market tools: published price projections, fixture price history, event transfer market, transfer allowance reconstruction and player risks.
- Structured nullable outputs, coverage and provenance, synthetic unit/contract tests and updated HTTP/stdio/mTLS/container discovery checks.
- No third-party forecast, private account access, or daily price archive.

## 0.5.0.dev1 — development

- Local raw archive preparation CLI with pre/post capture references, checked final outcomes, conservative history coverage, JSON/gzip input and SHA-256 input manifest.
- Synthetic adapter tests and preparation guide. No live downloads or real dataset imports; source rights and provenance remain open.

## 0.5.0.dev0 — development

- Historical source assessment and preregistered baseline evaluation protocol.
- Backtest reports record input SHA-256 hashes and package version; CI emits a synthetic report artifact.
- Real data authorization and point-in-time provenance remain unresolved. No empirical accuracy claim.

## 0.4.0.dev5 — development

- Offline fixed-parameter chronological backtesting CLI, separate outcome input, paired MAE/RMSE/bias/skill and coverage summaries by gameweek and fixture count.
- Synthetic two-round example, validation and regression tests. Real historical provenance and predictive accuracy remain unverified.

## 0.4.0.dev4 — development

- Experimental offline point estimators: linear recency weighted mean and simple mean baseline, explicit snapshot timestamps and schedule/coverage checks.
- Optimizer-compatible scores, typed contracts, synthetic example and protocol tests. No live forecast validation or historical accuracy claims.

## 0.4.0.dev3 — development

- Optional SciPy/HiGHS MILP new-squad optimizer with budget, quotas, club constraints, locks and captain objective.
- Bounded solve, status/bound/gap reporting, independently validated incumbents and exhaustive small-pool comparison tests.

## 0.4.0.dev2 — development

- Exact fixed-squad XI optimizer with normal captain multiplier, all legal formations, optional hard locks, exact score arithmetic, deterministic ties and formation alternatives.
- Typed tool contract, synthetic unit/protocol tests, no solver dependency or invented forecasts.

## 0.4.0.dev1 — development

- Independent transfer scenario evaluation: conditional affordability, final squad constraints, ordinary transfer cap and incremental points hits, using explicitly supplied account assumptions.
- Typed outputs, unknown-data states and regression tests. No account mutation or forecast.

## 0.4.0.dev0 — development

- Captain research tool: bounded candidate comparison, explicit historical ranking, fixture-level haul/low-return frequency and volatility, upcoming schedule and availability evidence.
- Typed MCP output, synthetic tests, updated container allowlist and tool counts. No forecast or account mutation.

## 0.3.0.dev4 — development

- Client setup guide and example configurations for Claude Desktop, Claude Code, Codex, Cursor and VS Code; ChatGPT connection requirements and manual evaluation cases.
- Account-status timestamps now explicitly nullable to avoid SDK v1 optional-key serialization mismatch; added disabled/missing snapshot protocol regression tests.
- Improved Docker smoke failure diagnostics. Third-party clients and live FPL access remain unverified.

## 0.3.0.dev3 — development

- Multi-stage Docker image with non-root runtime and allowlisted build context.
- Linux container smoke tests for stdio and trusted-local HTTP; no FPL calls or registry publishing.
- Deployment documentation and sample local MCP client configuration.

## 0.3.0.dev2 — development

- Opt-in loopback Streamable HTTP transport, stateless JSON response mode; stdio unchanged.
- Separate HTTP tool registry excludes all local account tools; explicit Host/Origin restrictions and updated SDK minimum.
- Real HTTP protocol and isolation tests; public hosting remains gated.

## 0.3.0.dev1 — development

- Explicit typed output contracts for all 15 tools, with nullable versus optional fields and nested analytical results.
- SDK-generated output schemas and structuredContent tests across public tools using a synthetic stdio server.
- Explicit typing-extensions dependency for Python 3.11 TypedDict compatibility; no change to analytics formulas or live access policy.

## 0.3.0.dev0 — development

- Three MCP reference resources and three parameterized workflow prompts.
- Read-only tool annotations and server-level instructions.
- Protocol tests for resource discovery/read and prompt discovery/retrieval.
- Existing tool signatures retained; live access and HTTP hosting remain unverified.

## 0.2.0rc1 — 2026-12-09

- Player discovery, 26 explicit ranking metrics, recent-window comparison and venue splits.
- Fixture outlook with blank/double/multiple gameweeks, coverage and published FDR.
- Public manager profile, locked squad, history and optional transfer log.
- Read-only lineup preview and optional local account context.
- Standardized public HTTP errors, no redirect or session-cookie reuse, minimized profile cache.
- Synthetic regression tests, stdio MCP tool invocation and wheel build/import checks.
- No live authentication, account writes, validated forecasts, hosted service or league-wide recent-window rankings.

## 0.1.0

Initial read-only FPL MCP foundation, six tools, cache and CI.
