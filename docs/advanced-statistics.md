# Advanced season statistics snapshot contract

Four public read-only tools provide fixture-derived club totals and FPL player season values even without an external snapshot. Optional advanced values are supplied by the operator only after verifying redistribution rights. The MCP never connects to the bot database or scrapes an external provider.

Set HEXFPL_STATS_SNAPSHOT_DIR to an absolute, operator-controlled read-only directory. The two fixed filenames are clubs.json and players.json. No tool parameter can select a file path. Each file is a regular non-symlink JSON file at most 2 MiB, written atomically by a separate publisher.

Example (illustrative data only):

    {"schema_version":1,"season":"2026/27","kind":"clubs","rows":[
      {"id":1,"code":10,"games_played":14,"fetched_at_utc":"2026-12-11T00:00:00Z",
       "metrics":{"xg":23.1,"xga":14.2,"shots":160,"shots_on_target":60}}
    ]}

For players use kind players and omit games_played; id is the current-season FPL element ID and code is its stable FPL code. For clubs use current FPL team ID and FPL team code. The source must have verified the ID mapping and season. Fetched time is the actual row observation time (not the publisher run time or a fabricated source generation time). A row older than 72 hours, a code mismatch, or a club match-count mismatch is unavailable. The club check uses finished, data-checked FPL fixtures; a feed ahead of official FPL checks is withheld until aligned. Missing fields are null. Do not synthesize xGA from player xGC or total club metrics from sums of players. A publisher may calculate xGA from complete, consistent match xG coverage, otherwise leave it absent.

See CLUB_EXTRA and PLAYER_EXTRA in season_statistics.py for the fixed metric allowlists. All metrics are finite nonnegative numbers or null, percentages 0–100. The advanced fields are season totals except explicitly labeled percentages. No raw provider payloads, credentials, personal manager data or arbitrary text fields. Invalid contracts are rejected; stale rows are omitted. No data source is automatically enabled.

Player per-90 uses FPL season minutes and is disclosed as mixed-source normalization for advanced values. Rankings exclude unknown values and disclose denominator and coverage. Club points are match points without administrative deductions, not an official league table. Fixture-derived home/away totals do not expose all-venue advanced metrics.

Use an atomic rename in the same directory to publish. Keep the writer distinct from the MCP runtime and do not give the MCP database access.
