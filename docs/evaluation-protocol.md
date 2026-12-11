# v0.5 empirical evaluation protocol

Do not add predictive features or tune weights before the first honest baseline
comparison. The fixed models are unweighted_mean_v1 and linear_recency_v1.
This is a preregistered implementation plan, not a completed real-data study.

## Data acceptance

Use one season per run, genuine pre-deadline captures and separate final
outcomes. Preserve season-specific IDs. Validate fixture IDs, completeness,
nonappearance records, cutoff timestamps, schedule changes and outcome
finalization. See [source assessment](data-sources.md). Document permissions,
immutable source revisions, acquisition and normalization procedures. Reject
ambiguous or unverifiable timestamps instead of inventing them.

## Study design

- Pilot: fixed window=5, min_history=3; use predetermined rounds, report
  coverage and missingness. Include all predetermined eligible players,
  not just retrospectively successful players.
- Development: use earlier chronological periods only. Freeze features,
  parameters and candidate selection before held-out testing.
- Holdout: use later rounds or a later season, evaluated separately. Keep
  the two methods paired. Report MAE, RMSE, signed bias, relative MAE skill
  and coverage, overall and by scheduled fixture count/gameweek.
- Examine performance among starters and nonappearances if independently
  documented; inspect schedule changes and missing-data bias. Do not infer
  statistical significance from individual player observations correlated
  within rounds.
- Decision quality (later): compare captain and lineup outcomes under
  identical squads and rules. Prediction MAE does not establish better
  manager decisions.

## Reproduce

Use the installed CLI with separately supplied, authorized snapshots and
outcomes. The JSON report contains input SHA-256 hashes, package version,
model IDs, parameters and per-pair data. Record the source commit and
execution environment alongside the report. Hashes verify identity, not
source authenticity.

CI generates a report from the synthetic examples, only to exercise the
reproducible pipeline. No real-world accuracy or improvement is claimed.

## Acceptance gates

- Software regression tests: passed for v0.4 before this revision.
- Data provenance and appropriate use permission: open.
- Real baseline comparison: not executed.
- Held-out evaluation: not executed.
- Third-party client evaluation: not executed.
- Public release of research results: not yet ready.

A local archive adapter is implemented; see [dataset preparation](dataset-preparation.md). Real dataset acquisition and normalization remain unverified.

## Independent reliability gate

The 252-case alias suite measures curated registry coverage, not end-to-end model accuracy. The separate examples/identity-holdout.json is hand-authored with changed IDs, clubs, chronology, negative/ambiguous names, and a transfer with missing evidence. It is a public regression set, not a blind holdout. Freeze a separate unseen set for actual release evaluation. CI runs the deterministic tests without paid API usage.

The opt-in model runner advertises the 50 real public HTTP tool schemas and production instructions, but synthetic dispatch only implements seven named tools. Other calls return fixture_not_supported; this is a routing experiment, not complete tool behavior coverage or ChatGPT certification. The dry run makes no network request. Run with --bundle examples/identity-holdout.json --limit 11; --run and --model plus an API key are needed for actual model calls. Score faithful arguments and correct status/identity on the same invocation; explicitly listed alternatives are allowed. A final answer is not credited without independent human review. Review JSON is a list of {id, answer_sha256, reviewer, entity_claims, evidence_claims, uncertainty}; each label must be boolean and the digest must match the saved answer. Use --report report.json --review review.json --output reviewed.json without --run. No review means no end-to-end pass. Report selected denominator, attempted and reviewed counts separately. Test actual hosted ChatGPT with consented synthetic data and separate human evaluation before release.
