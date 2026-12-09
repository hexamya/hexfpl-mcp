# Experimental xP baseline (offline)

Model version: linear_recency_v1. Baseline: unweighted_mean_v1.

This is the first forecasting experiment, not a calibrated or historically
validated model. No live FPL requests or third-party datasets are needed.
The caller supplies one pre-deadline snapshot from an authorized source.
See the entirely synthetic example in examples/forecast-snapshot.example.json;
the season/date/fixture IDs are illustrative, not actual match records.

For each player, provide the target's complete assigned fixture IDs (empty
list for a known blank; null if unknown), documented final fixture points
and minutes, kickoff and the time those final values were available. Set
history_complete=true only if the relevant recent fixture rows are complete,
including documented nonappearances. Do not manufacture historical timestamps
or missing zero-minute rows. A season-specific player ID is not portable
across seasons.

The snapshot timestamp must be strictly before its deadline and not in the
future; every history row must precede the target gameweek and have a kickoff
strictly earlier than its declared availability, which must be no later than
the snapshot timestamp. Duplicates and target/history overlap are errors.
These structural checks cannot verify the truth of supplied timestamps, actual
data availability or prevent retrospective revision leakage from dishonest or
incorrect input.

Sort recent documented rows chronologically. For k rows in the last window:

- baseline per fixture = sum(points)/k
- recency estimate per fixture = sum(i * points_i)/sum(i), i=1..k
- multiply by the declared number of target fixtures to get a gameweek score.

The default window is five fixture rows and minimum sample size three. Both
parameters are fixed for an evaluation run. Every target fixture has the same
expected contribution. No opponent adjustment, xG/clean-sheet/bonus model,
injury model, projected minutes, covariance or prediction intervals.
Known blank yields zero conditional on the supplied schedule. Unknown
schedule, incomplete history, missing points or insufficient sample yield null
for nonblank targets; no silent imputation. Negative points are allowed.
The output score_candidates matches the optimizer input shape, but omits
unavailable estimates. Do not fill missing scores with zero or treat a
partial pool as all players. Confirm same season, target and candidate coverage.

## Historical evaluation

The offline CLI is implemented; see [backtesting guide](backtesting.md).
Use frozen, authorized snapshots captured before each deadline and a separate
final outcome dataset. Evaluate both methods on the same player/gameweek pairs,
chronologically, with coverage and MAE/RMSE/bias. Compare against simple mean
and additional fixed baselines. Choose hyperparameters only on earlier periods,
not the held-out test periods. Report limitations and sample counts; do not
claim improvement until real results exist. Synthetic tests only establish
software behavior, not predictive accuracy.
