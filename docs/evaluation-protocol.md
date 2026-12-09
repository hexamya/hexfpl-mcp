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
