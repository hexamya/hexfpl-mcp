# Prepare authorized local historical archives

The adapter accepts raw FPL bootstrap-static, fixtures, element-summary and
event-live JSON (or .json.gz) through a local manifest. It performs no
network requests. Source candidates include TopMarx/fpl (raw per-player
history, bootstrap and fixtures) and eicyer/fpl-snapshots (daily raw bootstrap,
fixtures and event-live; no element-summary archive documented).
Both sources require an independent rights/provenance review; do not treat
a public URL as permission. The adapter is format-oriented, not a tested
integration with these repositories. Choose immutable pre-deadline revisions,
not current/latest files.

## Manifest

All file paths must be relative to and inside the manifest directory.
Use one season, 1–38 target rounds and a predetermined cohort of 1–200
season-specific player IDs present in each pre-deadline catalog. No outcome
based selection. For an all-league study predefine disjoint cohorts; do not
average cohort MAEs without sample counts. The manifest format:

```json
{
  "schema_version": 1,
  "authorized_use_attested": true,
  "permission_reference": "REFERENCE TO ACTUAL AUTHORIZATION",
  "season": "2024/25",
  "player_ids": [1, 2],
  "rounds": [{
    "gameweek": 4,
    "pre": {
      "captured_at_utc": "2024-08-30T12:00:00Z",
      "source_ref": "IMMUTABLE PRE-DEADLINE ARCHIVE REFERENCE",
      "schedule_complete": true,
      "bootstrap": "pre-bootstrap.json",
      "fixtures": "pre-fixtures.json",
      "histories": {
        "1": {
          "captured_at_utc": "2024-08-29T12:00:00Z",
          "source_ref": "IMMUTABLE HISTORY ARCHIVE REFERENCE",
          "history_complete": true,
          "data": "player-1-history.json"
        }
      }
    },
    "post": {
      "captured_at_utc": "2024-09-01T12:00:00Z",
      "source_ref": "IMMUTABLE FINAL ARCHIVE REFERENCE",
      "bootstrap": "post-bootstrap.json",
      "live": "event-4-live.json"
    }
  }]
}
```

All dates/IDs above are placeholders, not historical observations. Set the
authorization flag only after obtaining appropriate permission. Pre and post
capture times must represent genuine archival captures of the associated raw
files, not current downloads or guessed commit dates. Pre bootstrap and fixtures
must represent a coherent archived state. Post bootstrap and live points must
represent the same finalized target. The target event must be finished AND
data_checked in the post capture. Individual historical summaries have their
own timestamp, no later than the pre cutoff. Only prior checked gameweeks and
finished fixtures contribute to history. A captured final observation is
considered available at its actual capture time, not kickoff time.

Coverage is intentionally conservative: checked current-club matches must
match the recorded histories, and the caller must attest completeness.
Transfers and midseason arrivals can cause abstention; do not hide this
selection bias. Missing player history and missing actual points remain
unknown. The target fixture list is based on the archived schedule, not the
final fixture list. Do not assert schedule completeness without evidence.
Target live stats use unmultiplied total_points, not manager totals.

## Run

```sh
hexfpl-prepare --manifest /path/to/authorized/manifest.json --output /path/to/new-output
hexfpl-backtest --snapshots /path/to/new-output/snapshots.json --outcomes /path/to/new-output/outcomes.json
```

The output directory must not exist. It contains normalized snapshots,
outcomes and a preparation report with exact raw input hashes and coverage.
The report does not verify authorization or capture authenticity. Keep
source data and outputs out of public repositories unless rights permit.
The adapter has synthetic tests only; real archive files have not been
imported or evaluated in this revision.
