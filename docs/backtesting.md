# Historical evaluation: fixed-parameter walk-forward replay

The evaluator consumes authorized point-in-time snapshots and a separate
dataset of finalized, unmultiplied gameweek player points. It makes no
network requests and uses the same forecast implementation as estimate_points.
It is a CLI rather than an MCP tool: bulk historical inputs should stay
outside the LLM context. No extra dependency is required.

## Run

```sh
hexfpl-backtest --snapshots examples/backtest-snapshots.example.json \
  --outcomes examples/backtest-outcomes.example.json > report.json
```

The example is entirely synthetic, including fixture dates and IDs.
It demonstrates mechanics, not predictive performance.

## Contracts

Snapshots: JSON array of 1–38 ForecastSnapshot objects as specified in
[forecast.md](forecast.md). One season and one snapshot per target gameweek.
Capture timestamps and deadlines must increase in gameweek order. Each
snapshot must precede its deadline; historical observations must have been
available at capture. Each contains up to 200 candidates and 60 historical
rows per player. Forecasts are computed before outcome matching.

Outcomes: object with season and outcomes array. Each outcome contains
gameweek, player_id, integer points, and timezone-aware finalized_at_utc.
Require one record per player/gameweek, finalization after target deadline
and no later than the current time. Omit unknown outcomes; never assume zero.
Use official final gameweek points without captain multipliers or manager
transfer hits. Outcomes must refer to evaluated rounds. Extra player outcomes
in those rounds are counted as ignored. Each input file is limited to 64 MiB.

## Metrics and evaluation protocol

Both methods use the exact same paired rows. Report requested/predicted/
observed/paired counts and missing counts, prediction coverage, paired
coverage, MAE, RMSE, bias (prediction minus actual), and relative MAE skill
100 * (1 - model MAE / baseline MAE). Skill is null if baseline error is zero
or no pairs exist. Overall metrics pool player/gameweek pairs (micro-average);
also report per-round and pre-deadline scheduled fixture-count strata.
Unscorable predictions remain visible. Negative actual points are supported.

Fix window and min_history before testing. Use earlier data for model
development and reserve later rounds or seasons for held-out evaluation.
This command does not tune parameters or train a learned model.
The evaluator validates declared timestamps, not source authenticity.
It cannot prove absence of retrospective revision leakage, coverage bias,
or correctness of historical fixtures and IDs. A real dataset and a
documented acquisition process are required before making accuracy claims.

The CLI report includes SHA-256 of the exact input files and the installed package version. Record source revisions and authorization separately; hashes are not proof of provenance.
