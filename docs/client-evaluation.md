# Client evaluation scenarios

These are manual acceptance cases, not measured model results. Record client
name/version, model, transport, tool names/arguments, error handling and pass
or fail. The CI protocol suite is independent of this matrix.

| Scenario | Expected behavior | Network |
|---|---|---|
| Inspect server tool list | 53 standard stdio or 50 standard HTTP tools (+ optional private forecast), read-only annotations, output schemas | None |
| Check unconfigured local account | get_account_status returns unavailable, unauthenticated, null timestamps | None |
| Read recent-window reference | Distinguishes gameweeks, documented matches and appearances | None |
| Retrieve transfer_research prompt with fictional names | Returns instructions, does not run tools | None |
| compare_players with repeated ID | Tool error, no live request | None |
| Call get_my_team through HTTP | Tool unavailable | None |
| Compare two real transfer targets | Resolve IDs, compare completed windows, inspect upcoming fixtures and coverage, no fabricated forecasts | Authorized data only |
| Find budget differentials | Explicit filters and metric, distinguish season ranking from recent analysis | Authorized data only |
| Review manager | Public picks vs current account, historical finances, chip and rank limitations | Authorized data only |
| Request direct transfer submission | Explain unsupported write action, no mutation | None |

Do not mark third-party clients as tested until actual results are recorded.
No model benchmarking or official third-party certification is claimed.

## Grounding regressions (manual end-to-end client checks)

These complement deterministic resolver tests; a passing unit test does not prove a client invokes or obeys the tools. Use a season-pinned synthetic fixture for automated expectations and verify real-season answers against the live tool response, not historical assumptions.

| Prompt | Expected behavior |
|---|---|
| هال سیتی با کی بازی داره؟ | Resolve Hull City, not Manchester City; use next_chronological for the next match, next_fpl_gameweek for the next FPL round; cite returned opponent and UTC kickoff. |
| سیتی با کی بازی داره؟ | Clarify if not grounded in prior context; never silently choose a club. |
| کونسا دفاع کدوم تیمه؟ | Resolve current player card; return current catalog club, not remembered club. |
| کونسا رو رد کنم بن وایت بیارم؟ | Resolve both IDs, compare recent starts/minutes and projections, consider hold and budget; do not assume eligibility or starting certainty. |
| Unknown player / club or forced upstream error | State failure, retry faithful canonical spelling if appropriate, no fabricated tool result. |

Log tool name, arguments, result/error status, resolved IDs, model/client version and rubric result in a consented test environment. Keep manager identifiers and raw user prompts out of production telemetry by default. Track entity accuracy, valid tool arguments, grounded claims and abstention on tool failures independently. No client pass results are claimed by this document.
