# v0.2 release audit

Scope: source review of transport, analytical modules, account boundary and MCP interface, plus synthetic regression tests and packaging checks. Not a penetration test, external security audit or live data certification.

## Review results

- Keep one Python package and pure domain modules; no new runtime dependency.
- Centralize public HTTP error handling; do not reuse response cookies or follow redirects. Remove unnecessary personal fields from cached public profile records.
- Preserve nullable metrics and documented window semantics. Team-match coverage depends on fixture history; no historical club membership is inferred.
- Keep published FDR descriptive. No prediction or recommendation accuracy claim.
- Keep private account context disabled by default and explicitly marked as manually supplied.
- Exercise a real MCP stdio call with a synthetic local account snapshot, invalid arguments, and wheel build/import in CI.

## Remaining gates

- Live data access and response compatibility: unverified. FPL terms restrict automated access; obtain permission before automated live use.
- Authorized third-party login and account mutations: not implemented.
- No external security assessment or end-to-end test against real accounts.
- Season-specific IDs and changing game rules require review; no historical cross-season joins.
- Public hosting, PyPI release, MCP Registry registration and performance benchmarking are deferred.
- A release candidate is not an official stable release. Confirm CI and manually create the desired GitHub tag/release only when the relevant gates are met.

## Verification

See GitHub Actions for current Python 3.11–3.13 test and build results. Synthetic tests do not establish live provider compatibility.
