# Optional aggregate live-data integration (v0.8)

The public MCP does not access the bot database or an external population service.
The operator can provide authorized, anonymous aggregate files in a dedicated absolute
directory configured with **HEXFPL_LIVE_SNAPSHOT_DIR**. With no directory or with
missing, invalid or stale files, the relevant tools explicitly report unavailable.
The live manager and official reported rank tools do not require these files.

## File contract

Only fixed names are accepted: gw-15-overall.json, gw-15-top10k.json,
gw-15-elite.json, gw-15-hex.json and gw-15-ranks.json (replace 15 with a two-digit
gameweek). No user-controlled path or URL, no personal identifiers, no credentials,
no data collection or automatic provider setup. Each file must be a regular JSON
file, at most 2 MiB. Publish atomically (write a temporary file then rename).
Use directory permissions that give the public runtime read-only access. Keep the
producer separate from the public runtime. The data generator is not included.
Only enable a cohort for which data use and redistribution are authorized.

For a cohort file:

    {
      "season": "2026/27",
      "gameweek": 15,
      "cohort": "top10k",
      "generated_at_utc": "2026-12-11T00:00:00Z",
      "basis": "reported_scoring_multipliers",
      "population_count": 10000,
      "players": [
        {
          "player_id": 123,
          "owned": 8000,
          "zero_multiplier": 100,
          "multiplier_sum": 14900,
          "captain_multiplier": 7000
        }
      ]
    }

This is an illustrative fragment, not a valid complete file. Include every owned
player: sum of owned counts must equal 15 × population_count. A missing player
then has zero ownership in that cohort. "captain_multiplier" is the number of
picks with multiplier 2 or 3 (not nominal captain flags). Values represent one
consistent gameweek and scoring-multiplier generation. Do not mix nominal,
reported, or projected autosub bases. Source, cohort label and coverage are
operator attestations, not independently verified by MCP.

For a rank file:

    {
      "season": "2026/27",
      "gameweek": 15,
      "generated_at_utc": "2026-12-11T00:00:00Z",
      "basis": "projected_post_autosub_overall",
      "counts": [
        {"total_points": 900, "managers": 200},
        {"total_points": 899, "managers": 100}
      ]
    }

The distribution must cover the population to which the requested rank refers.
Safety thresholds from partial distributions are not global safety scores.
Snapshot timestamp must be timezone aware, not in the future, and at most
15 minutes old. The reader reports ties as intervals, not a guaranteed rank.
When passing current_net_points, use the exact scoring basis and generation
of the distribution. No exact post-autosub live rank is inferred from mismatched
live player endpoints.

## Bot integration boundary

The existing HexFPL bot already has CalcElement and GameweekStats models,
including cohort ownership and pre/post-autosub rank distributions. An
operator-controlled producer can translate authorized data to the aggregate
contract without exposing MongoDB credentials, private entry lists, user IDs,
or arbitrary database queries. Validate source coverage, generation time,
multiplier semantics and rights before enabling it. Percentages rounded in
existing bot data are not sufficient to recover exact aggregate counts; do
not reverse-engineer counts from rounded percentages. No bot or host changes
are made by this release.
