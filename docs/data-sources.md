# Historical data source assessment — 2026-12-09

Status: candidate-source documentation reviewed; no real dataset imported,
licensed, normalized or empirically evaluated by HexFPL in this revision.
Do not confuse public access or a code license with upstream data rights.

| Candidate | Potential use | Evidence and open questions |
|---|---|---|
| [Vaastav](https://github.com/vaastav/Fantasy-Premier-League) | Fixture-level results, player season IDs | README describes match/gameweek data and ended weekly updates after 2024/25. [Data dictionary](https://github.com/vaastav/Fantasy-Premier-League/blob/master/DATA_DICTIONARY.md) warns about post-gameweek xP timing. [License](https://github.com/vaastav/Fantasy-Premier-League/blob/master/LICENSE) identifies FPL/Understat as data owners. Need actual capture times, complete zero-minute rows and usage rights. |
| [Randdalf/fplcache](https://github.com/Randdalf/fplcache) | Point-in-time bootstrap, availability and deadlines | Documents four daily snapshots. Bootstrap alone does not contain full fixture-level histories or a finalized outcome archive. Need compatible schedules/results from another authorized source and matching season IDs. |
| [FPL Core](https://github.com/lukegiuseppin/fpl) | Processed round outcomes, deadline features | README invites use and describes deadline snapshots and discrete round statistics. Derived cumulative differences are not automatically fixture-level observations; inspect original captures, finalization and upstream data rights. |
| [eicyer/fpl-snapshots](https://github.com/eicyer/fpl-snapshots) | Raw timestamped schedules, bootstrap, event status and live points from 2026/27 | README describes immutable daily captures and acknowledges Premier League data ownership. Check coverage at each deadline and finalization, exact fixture-level history fields and rights. |

Official [FPL terms](https://fantasy.premierleague.com/help/terms) describe
limits on automated access and game-data reuse. The full current terms page
was not text-readable during this review; indexed text indicates restrictions.
Obtain appropriate authorization before automated collection and verify
permission for research use and publication. Do not assume GitHub availability
grants permission to redistribute source data.

## Preferred pilot

One completed season, ideally 2024/25 for a stable outcome set, if archived
pre-deadline schedules and fixture histories can be verified. Start with
a small predetermined set of rounds and expand only after schema checks.
Alternatively use 2026/27 captures with completed rounds if rights and
coverage are confirmed. No source is approved automatically.

For each round record source URL, immutable revision/file identifier,
capture timestamp and time zone, deadline, outcome finalization evidence,
season, source license/permission reference and transformation version.
A timestamp from a file name or git commit alone is not proof that all
fields were available at that time. Never substitute a reconstructed
end-of-season schedule for a genuine historical schedule without labeling
the experiment retrospective and not point-in-time. Do not fabricate
available_at_utc. Do not use same-round xP, ownership or other post-deadline
features as predictors.

Keep authorized raw inputs outside the repository. Only publish aggregate
results after checking rights. Run the existing forecast/backtest contract
with separately supplied outcomes; exact input-byte hashes identify the
evaluated dataset without publishing it.

## Additional format candidate

[TopMarx/fpl](https://github.com/TopMarx/fpl) documents raw per-player element-summary, bootstrap, fixtures and live gameweek JSON plus capture metadata. This is a closer structural fit for the local adapter than a bootstrap-only archive. Inspect pinned revisions and finalization evidence, not latest files; rights and genuine capture provenance remain open. The adapter accepts these raw API shapes but has not been tested against that archive's actual files.
