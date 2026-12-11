"""Wire contracts for the MCP SDK's Pydantic-backed structured outputs.

Domain functions continue returning ordinary dicts. Nullable keys remain present;
legacy upstream numeric strings are preserved where the v0.2 contract used them.
"""
from typing import Literal
from typing_extensions import TypedDict, NotRequired

Numeric = int | float | str
NullableNumeric = Numeric | None


class Provenance(TypedDict):
    source: str
    analyzed_at_utc: str
    cache_max_age_seconds: int
    scope: NotRequired[str]
    note: NotRequired[str]
    endpoints: NotRequired[list[str]]
    rules: NotRequired[str]


class PlayerCard(TypedDict):
    id: int
    name: str
    full_name: str
    team: str | int
    team_id: int
    position: str | int
    price_m: float
    points: int | None
    form: NullableNumeric
    ownership_pct: NullableNumeric
    minutes: int | None
    status: str | None
    news: str | None
    chance_of_playing_next_round: int | None
    xg: NullableNumeric
    xa: NullableNumeric
    xgi: float | None
    xgc: NullableNumeric
    starts: int | None
    goals: int | None
    assists: int | None
    clean_sheets: int | None
    defensive_contributions: int | None
    bonus: int | None
    bps: int | None
    ict: NullableNumeric
    transfers_in_event: int | None
    transfers_out_event: int | None
    net_transfers_event: float | None
    points_per_90: float | None
    xg_per_90: float | None
    xa_per_90: float | None
    xgi_per_90: float | None
    points_per_million: float | None


class Gameweek(TypedDict):
    id: int | None
    name: str | None
    deadline_time: str | None
    finished: bool | None
    average_entry_score: int | None


class GameweekResult(TypedDict):
    current: Gameweek | None
    next: Gameweek | None


class Coverage(TypedDict):
    known: int
    rows: int


class MetricTotals(TypedDict):
    minutes: float | None
    points: float | None
    starts: float | None
    goals: float | None
    assists: float | None
    xg: float | None
    xa: float | None
    xgi: float | None
    clean_sheets: float | None
    xgc: float | None
    defensive_contributions: float | None
    bonus: float | None
    bps: float | None
    ict: float | None


class MetricRates(TypedDict):
    points: float | None
    goals: float | None
    assists: float | None
    xg: float | None
    xa: float | None
    xgi: float | None
    xgc: float | None
    defensive_contributions: float | None


class PerformanceSummary(TypedDict):
    fixture_rows: int
    appearances: int | None
    zero_minute_rows: int
    unknown_minute_rows: int
    totals: MetricTotals
    per_90: MetricRates
    per_appearance: MetricRates
    coverage: dict[str, Coverage]


class VenueSplits(TypedDict):
    home: PerformanceSummary
    away: PerformanceSummary


class PerformanceAnalysis(TypedDict):
    window: Literal["gameweeks", "team_matches", "appearances"]
    requested_n: int
    available_units: int
    venue: Literal["all", "home", "away"]
    completed_gameweeks: list[int]
    window_fixture_ids: list[int]
    included_fixture_ids: list[int]
    unmatched_current_club_fixture_ids: list[int]
    summary: PerformanceSummary
    splits: VenueSplits
    warnings: list[str]


class PlayerAnalysis(TypedDict):
    player: PlayerCard
    analysis: PerformanceAnalysis


class PlayerHistoryRow(TypedDict):
    round: int | None
    opponent_team: int | None
    was_home: bool | None
    minutes: int | None
    total_points: int | None
    goals_scored: int | None
    assists: int | None
    expected_goals: NullableNumeric
    expected_assists: NullableNumeric


class PlayerStatsResult(PlayerAnalysis):
    history: list[PlayerHistoryRow]
    provenance: Provenance


class ComparisonResult(TypedDict):
    players: list[PlayerAnalysis]
    provenance: Provenance
    comparison_note: str


FixtureStatus = Literal["finished", "started_or_provisional", "unassigned_gameweek",
                        "kickoff_tbc", "scheduled", "unknown"]


class FixtureCard(TypedDict):
    id: int
    gameweek: int | None
    home: str | None
    away: str | None
    home_id: int
    away_id: int
    kickoff_utc: str | None
    home_fdr: int | None
    away_fdr: int | None
    finished: bool | None
    status: FixtureStatus


class TeamFixture(TypedDict):
    fixture_id: int
    opponent_id: int
    opponent: str | None
    venue: Literal["H", "A"]
    fdr: int | None
    kickoff_utc: str | None
    status: FixtureStatus


class ScheduleWeek(TypedDict):
    gameweek: int
    fixture_count: int
    type: Literal["blank", "single", "double", "multiple"]
    fixtures: list[TeamFixture]


class ClubOutlook(TypedDict):
    club_id: int
    club: str
    schedule: list[ScheduleWeek]
    fixture_count: int
    home_count: int
    away_count: int
    blank_gameweeks: list[int]
    double_gameweeks: list[int]
    multiple_fixture_gameweeks: list[int]
    rated_fixture_count: int
    average_fdr: float | None
    easy_fixtures: int | None
    hard_fixtures: int | None
    unassigned_fixtures: list[TeamFixture]


class FixtureOutlookResult(TypedDict):
    start_gameweek: int
    requested_n: int
    gameweeks: list[int]
    sort_by: Literal["average_fdr", "fixture_count", "easy_fixtures", "club"]
    clubs: list[ClubOutlook]
    warnings: list[str]
    provenance: Provenance


class LivePoint(TypedDict):
    id: int
    points: int | None
    minutes: int | None
    bonus: int | None


class DeadlineFinances(TypedDict):
    bank_m: float | None
    team_value_m: float | None
    total_transfers: int | None


class ManagerProfile(TypedDict):
    entry_id: int
    team_name: str | None
    overall_points: int | None
    overall_rank: int | None
    gameweek_points: int | None
    gameweek_rank: int | None
    current_event: int | None
    started_event: int | None
    last_deadline: DeadlineFinances
    provenance: Provenance
    warnings: list[str]


class ManagerWeek(TypedDict):
    event: int | None
    points: int | None
    total_points: int | None
    rank: int | None
    overall_rank: int | None
    percentile_rank: float | None
    event_transfers: int | None
    event_transfers_cost: int | None
    points_on_bench: int | None
    bank_m: float | None
    team_value_m: float | None


class CatalogPick(TypedDict):
    name: str
    team: str | int
    team_id: int
    position: str | int
    price_m: float
    status: str | None
    ownership_pct: NullableNumeric


class PublicPick(TypedDict):
    player_id: int | None
    position: int | None
    reported_starting_xi: bool | None
    multiplier: int | None
    is_captain: bool | None
    is_vice_captain: bool | None
    current_catalog: CatalogPick | None


class AutoSubstitution(TypedDict):
    element_in: int | None
    element_out: int | None
    event: int | None


class ManagerTeam(TypedDict):
    entry_id: int
    gameweek: int
    snapshot_type: Literal["public_locked_gameweek"]
    score_status: Literal["finished_and_checked", "provisional", "unknown"]
    active_chip: str | None
    picks: list[PublicPick]
    captain_ids: list[int | None]
    vice_captain_ids: list[int | None]
    automatic_substitutions: list[AutoSubstitution] | None
    reported_gameweek: ManagerWeek
    unknown_player_ids: list[int | None]
    provenance: Provenance
    warnings: list[str]


class PastSeason(TypedDict):
    season_name: str | None
    total_points: int | None
    rank: int | None


class PlayedChip(TypedDict):
    name: str | None
    event: int | None


class TransferRecord(TypedDict):
    event: int | None
    element_in: int | None
    element_out: int | None
    time: str | None
    buy_price_m: float | None
    sell_price_m: float | None


class TransferLog(TypedDict):
    reported_count: int
    returned_count: int
    truncated: bool
    records: list[TransferRecord]


class ManagerHistory(TypedDict):
    entry_id: int
    gameweeks: list[ManagerWeek] | None
    reported_gameweek_count: int | None
    reported_transfer_cost: float | None
    reported_transfer_count: float | None
    past_seasons: list[PastSeason] | None
    chips_played: list[PlayedChip] | None
    transfer_log: TransferLog | None
    provenance: Provenance
    warnings: list[str]


class LineupPick(TypedDict):
    player_id: int
    name: str | None
    position: str | None
    club: str | None
    status: str | None
    captain: bool
    vice_captain: bool


class BenchPick(LineupPick):
    role: str


class LineupDeadline(TypedDict):
    gameweek: int | None
    deadline_utc: str | None
    status: Literal["not_requested", "unknown", "passed", "upcoming"]


# Diagnostics intentionally have different fields for each code.
# Keep additional details intact rather than dropping variable keys.
class LineupResult(TypedDict):
    mode: Literal["new_squad_at_list_prices", "existing_squad"]
    valid: bool
    formation: str | None
    starting_xi: list[LineupPick]
    bench: list[BenchPick]
    captain_id: int
    vice_captain_id: int
    current_list_cost_m: float | None
    budget_m: float | None
    budget_remaining_m: float | None
    deadline: LineupDeadline
    errors: list[dict]
    warnings: list[dict]
    submitted: Literal[False]
    note: str
    provenance: Provenance


class AccountStatus(TypedDict):
    mode: Literal["disabled", "local_snapshot"]
    available: bool
    authenticated: Literal[False]
    live: Literal[False]
    as_of_utc: str | None
    age_seconds: int | None


class LocalProfile(TypedDict):
    entry_id: int
    season: str
    gameweek: int
    as_of_utc: str
    age_seconds: int
    source: Literal["user_supplied_local_snapshot"]
    authenticated: Literal[False]
    live: Literal[False]
    warnings: list[str]


class LocalPick(TypedDict):
    player_id: int
    position: int
    is_captain: bool
    is_vice_captain: bool
    selling_price_m: float | None
    purchase_price_m: float | None


class LocalChip(TypedDict):
    name: str
    status: Literal["available", "played", "unavailable", "unknown"]


class LocalTeam(LocalProfile):
    bank_m: float | None
    free_transfers: int | None
    picks: list[LocalPick]
    chips: list[LocalChip] | None
    submitted: Literal[False]


class CaptainObserved(TypedDict):
    points_per_fixture: float | None
    median_points: float | None
    points_stddev: float | None
    haul_rate_pct: float | None
    low_return_rate_pct: float | None
    points_per_90: float | None
    xgi_per_90: float | None


class CaptainCandidate(TypedDict):
    player: PlayerCard
    recent: PerformanceAnalysis
    observed: CaptainObserved
    next_fixtures: list[TeamFixture]
    fixture_count: int
    average_fdr: float | None
    unassigned_fixture_count: int
    rank_eligible: bool
    exclusions: list[str]
    rank: int | None


class CaptainResult(TypedDict):
    gameweek: int
    deadline_utc: str | None
    requested_n: int
    min_minutes: int
    rank_by: Literal["points_per_fixture", "points_per_90", "xgi_per_90", "haul_rate_pct"]
    candidates: list[CaptainCandidate]
    method: Literal["descriptive_historical_ranking"]
    warnings: list[str]
    provenance: Provenance


class TransferMoveInput(TypedDict):
    out_id: int
    in_id: int
    selling_price_m: float | None


class TransferScenarioInput(TypedDict):
    moves: list[TransferMoveInput]


class TransferPlayer(TypedDict):
    player_id: int
    name: str | None
    position: str | None
    club: str | None
    status: str | None


# Use functional syntax to preserve the JSON key "in".
TransferMoveResult = TypedDict("TransferMoveResult", {
    "out": TransferPlayer, "in": TransferPlayer,
    "selling_price_m": float | None, "buy_price_m": float | None,
})


class TransferScenarioResult(TypedDict):
    scenario: int
    transfer_count: int
    moves: list[TransferMoveResult]
    resulting_squad: list[int]
    sale_proceeds_m: float | None
    buy_cost_m: float | None
    bank_after_m: float | None
    additional_hit_points: int | None
    free_transfers_remaining: int | None
    break_even_points_gain: int | None
    status: Literal["invalid", "undetermined", "feasible_under_assumptions"]
    unknown_inputs: list[str]
    errors: list[dict]
    warnings: list[dict]


class TransferScenariosResult(TypedDict):
    mode: Literal["normal_transfers"]
    input_source: Literal["caller_supplied_unverified"]
    bank_before_m: float | None
    free_transfers_before: int | None
    transfers_already_made: int | None
    scenarios: list[TransferScenarioResult]
    submitted: Literal[False]
    warnings: list[str]
    provenance: Provenance


class ScoredPlayerInput(TypedDict):
    player_id: int
    score: float


class OptimizedPlayer(TypedDict):
    player_id: int
    name: str | None
    position: Literal["GKP", "DEF", "MID", "FWD"]
    club: str | None
    status: str | None
    score: float


class OptimalLineup(TypedDict):
    formation: str
    starting_xi: list[OptimizedPlayer]
    bench: list[OptimizedPlayer]
    captain_id: int
    vice_captain_id: int
    base_score: float
    captain_bonus: float
    objective_value: float


class FormationAlternative(TypedDict):
    formation: str
    starting_ids: list[int]
    captain_id: int
    objective_value: float


class LineupOptimizationResult(TypedDict):
    status: Literal["optimal", "infeasible"]
    objective: Literal["sum_starting_scores_plus_captain_score"]
    score_source: Literal["caller_supplied_unverified"]
    combinations_checked: int
    feasible_lineups: int
    best: OptimalLineup | None
    formation_alternatives: list[FormationAlternative]
    must_start: list[int]
    must_bench: list[int]
    submitted: Literal[False]
    warnings: list[str]
    provenance: Provenance


class OptimalSquad(OptimalLineup):
    squad_ids: list[int]
    cost_m: float
    budget_remaining_m: float


class SquadOptimizationResult(TypedDict):
    status: Literal["optimal", "feasible_time_limit", "time_limit_no_solution", "infeasible", "solver_error"]
    solver: Literal["scipy_highs_milp"]
    solver_status_code: int
    candidate_count: int
    budget_m: float
    time_limit_seconds: int
    objective: Literal["sum_starting_scores_plus_captain_score"]
    score_source: Literal["caller_supplied_unverified"]
    best: OptimalSquad | None
    objective_upper_bound: float | None
    relative_gap: float | None
    must_include: list[int]
    exclude: list[int]
    submitted: Literal[False]
    warnings: list[str]
    provenance: Provenance


class ForecastHistoryRow(TypedDict):
    fixture_id: int
    gameweek: int
    kickoff_utc: str
    available_at_utc: str
    points: int | None
    minutes: int | None


class ForecastPlayerInput(TypedDict):
    player_id: int
    history_complete: bool
    target_fixture_ids: list[int] | None
    history: list[ForecastHistoryRow]


class ForecastSnapshot(TypedDict):
    season: str
    target_gameweek: int
    as_of_utc: str
    deadline_utc: str
    players: list[ForecastPlayerInput]


class ForecastPlayer(TypedDict):
    player_id: int
    status: Literal["estimated", "scheduled_blank", "unavailable"]
    reasons: list[str]
    target_fixture_count: int | None
    history_complete: bool
    sample_size: int
    training_fixture_ids: list[int]
    known_minutes: int | None
    mean_points_per_fixture: float | None
    weighted_points_per_fixture: float | None
    estimated_points: float | None
    baseline_points: float | None


class ForecastResult(TypedDict):
    model: Literal["linear_recency_v1"]
    baseline: Literal["unweighted_mean_v1"]
    season: str
    target_gameweek: int
    as_of_utc: str
    deadline_utc: str
    window: int
    min_history: int
    data_source: Literal["caller_supplied_unverified_snapshot"]
    historically_validated: Literal[False]
    predictions: list[ForecastPlayer]
    score_candidates: list[ScoredPlayerInput]
    warnings: list[str]


# Market intelligence (v0.6)
class MarketPlayer(TypedDict):
    player_id: int
    name: str | None
    team: str | None
    position: str | None
    price_m: float | None
    ownership_pct: float | None


class PricePrediction(MarketPlayer):
    current_progress_pct: float | None
    projected_progress_pct: float | None
    net_transfers_per_hour: float | None
    locked_until_utc: str | None
    calibrating: bool | None
    state: Literal["locked", "unknown", "calibrating", "threshold_reached", "near_threshold", "below_threshold"]
    direction: Literal["rise", "fall", "flat"] | None


class PricePredictionsResult(TypedDict):
    deadline_utc: str | None
    projection_offset: int | None
    horizon: int
    threshold_pct: float
    data_status: Literal["available", "unavailable"]
    players_considered: int
    rise_count: int
    fall_count: int
    locked_count: int
    unknown_or_calibrating_count: int
    rises: list[PricePrediction]
    falls: list[PricePrediction]
    requested_players: list[PricePrediction]
    provenance: Provenance
    warnings: list[str]


class PriceObservation(TypedDict):
    fixture_id: int
    gameweek: int
    kickoff_utc: str
    reported_price_m: float | None


class PlayerPriceHistoryResult(TypedDict):
    player: MarketPlayer
    season_price_change_m: float | None
    event_price_change_m: float | None
    history_status: Literal["available", "empty", "unavailable"]
    observations: list[PriceObservation]
    observation_count: int
    missing_price_count: int
    excluded_row_count: int
    truncated: bool
    provenance: Provenance
    warnings: list[str]


class TransferMarketPlayer(MarketPlayer):
    transfers_in_event: int | None
    transfers_out_event: int | None
    net_transfers_event: int | None
    transfers_in_season: int | None
    transfers_out_season: int | None


class TransferMarketResult(TypedDict):
    players_considered: int
    known_in_count: int
    known_out_count: int
    known_net_count: int
    most_bought: list[TransferMarketPlayer]
    most_sold: list[TransferMarketPlayer]
    net_in: list[TransferMarketPlayer]
    net_out: list[TransferMarketPlayer]
    requested_players: list[TransferMarketPlayer]
    provenance: Provenance
    warnings: list[str]


class PlayerRisk(MarketPlayer):
    status: str | None
    risk_categories: list[str]
    matched_categories: list[str]
    scout_risk_properties: list[str] | None
    risk_data_complete: bool
    news: str | None
    chance_of_playing_next_round_pct: int | None
    locked_until_utc: str | None


class PlayerRisksResult(TypedDict):
    players_considered: int
    players_with_complete_risk_data: int
    matched_count: int
    players: list[PlayerRisk]
    truncated: bool
    provenance: Provenance
    warnings: list[str]


class TransferAllowanceWeek(TypedDict):
    gameweek: int
    chip: str | None
    free_transfers_before: int | None
    reported_transfers: int
    reported_hit_points: int
    free_transfers_next: int


class ManagerTransferStatus(TypedDict):
    entry_id: int
    open_gameweek: int | None
    last_locked_gameweek: int | None
    started_gameweek: int | None
    status: Literal["unknown", "unlimited_first_deadline", "season_closed", "reconstructed_standard_rules"]
    free_transfers_at_start: int | None
    caller_reported_transfers_already_made: int | None
    remaining_free_transfers_if_normal: int | None
    hit_points_so_far_if_normal: int | None
    bank_at_last_deadline_m: float | None
    team_value_at_last_deadline_m: float | None
    history_weeks: list[TransferAllowanceWeek]
    chips_played: list[PlayedChip] | None
    provenance: Provenance
    warnings: list[str]


# Manager intelligence (v0.7)
class ChipAvailability(TypedDict):
    chip: str
    played_gameweeks: list[int]
    open_gameweek_status: str


class ChipInventoryResult(TypedDict):
    entry_id: int
    open_gameweek: int | None
    history_complete: bool
    chips: list[ChipAvailability]
    warnings: list[str]


class ManagerContextResult(TypedDict):
    profile: ManagerProfile
    transfer_status: ManagerTransferStatus
    chip_inventory: ChipInventoryResult
    last_locked_team: ManagerTeam | None
    last_permanent_team: ManagerTeam | None
    warnings: list[str]


class PublishedPointsPlayer(TypedDict):
    player_id: int
    name: str | None
    expected_points: float | None
    scheduled_fixture_count: int | None
    status: str | None


class PublishedPointsResult(TypedDict):
    gameweek: int | None
    provider_week_aligned: bool
    players_considered: int
    known_count: int
    players: list[PublishedPointsPlayer]
    analyzed_at_utc: str
    warnings: list[str]


class SalePriceInput(TypedDict):
    player_id: int
    selling_price_m: float | None


class PlannedLineup(TypedDict):
    starting_ids: list[int]
    bench_order: list[int]
    captain_id: int
    vice_captain_id: int
    objective_points: float


class RecommendedMove(TypedDict):
    out_ids: list[int]
    in_ids: list[int]
    buy_cost_m: float
    bank_after_m: float | None
    additional_hit: int | None
    gross_gain: float
    net_gain: float | None
    feasibility: Literal["feasible_under_assumptions", "conditional_unknown"]
    lineup: PlannedLineup


class TransferRecommendationsResult(TypedDict):
    entry_id: int | None
    squad_source: str
    score_source: str
    reconstructed_starting_ft: int | None
    baseline: PlannedLineup | None
    candidates_evaluated: int
    plans: list[RecommendedMove]
    warnings: list[str]


class PlannedMoveInput(TypedDict):
    out_id: int
    in_id: int
    selling_price_m: float
    buy_price_m: float


class PlannedWeekInput(TypedDict):
    gameweek: int
    chip: Literal["wildcard", "freehit", "bboost", "3xc"] | None
    moves: list[PlannedMoveInput]
    scores: list[ScoredPlayerInput]


class PlannedWeekResult(TypedDict):
    gameweek: int
    chip: str | None
    squad_ids: list[int]
    bank_m: float
    free_transfers_before: int
    free_transfers_next: int
    hit: int
    net_points: float
    lineup: PlannedLineup


class SquadPlanResult(TypedDict):
    weeks: list[PlannedWeekResult]
    total_net_points: float
    final_squad_ids: list[int]
    final_bank_m: float
    final_free_transfers: int
    warnings: list[str]


# Live intelligence (v0.8)
class LiveManagerPlayer(TypedDict):
    player_id: int
    name: str | None
    position: int
    appearance_status: Literal["appeared", "missed", "pending", "unknown"]
    points: int | None
    minutes: int | None
    bonus: int | None
    reported_multiplier: int
    projected_multiplier: int | None


class ProjectedSubstitution(TypedDict):
    element_out: int
    element_in: int


class ManagerLiveResult(TypedDict):
    entry_id: int
    gameweek: int
    active_chip: str | None
    players: list[LiveManagerPlayer]
    reported_gameweek_points: int | None
    reported_overall_points: int | None
    reported_overall_rank: int | None
    reported_multipliers_gross: int | None
    reported_multipliers_net: int | None
    projected_gross: int | None
    projected_net: int | None
    hit_points: int | None
    projection_basis: Literal["provider_multipliers", "conditional_autosubs", "unavailable"]
    projected_autosubs: list[ProjectedSubstitution]
    projected_captain_id: int | None
    official_subs_reported: bool
    fixtures_finished: int
    fixtures_count: int
    final_checked: bool
    analyzed_at_utc: str
    warnings: list[str]


class SampleOwnershipPlayer(TypedDict):
    player_id: int
    name: str | None
    ownership_pct: float
    effective_ownership_pct: float
    captain_multiplier_pct: float
    zero_multiplier_pct: float


class EffectiveOwnershipResult(TypedDict):
    gameweek: int
    sample_entry_ids: list[int]
    sample_size: int
    cohort: Literal["overall", "top10k", "elite", "hex"] | None
    population_count: int | None
    data_status: Literal["available", "unavailable"]
    source: Literal["public_selected_entries", "operator_supplied_aggregate"]
    snapshot_generated_at_utc: str | None
    basis: Literal["reported_scoring_multipliers"]
    players: list[SampleOwnershipPlayer]
    truncated: bool
    analyzed_at_utc: str
    warnings: list[str]


class RankRiskPlayer(TypedDict):
    player_id: int
    name: str | None
    manager_multiplier: int
    sample_eo_pct: float
    relative_points_per_player_point: float
    observed_player_points: int | None
    relative_observed_points: float | None


class RankRiskResult(TypedDict):
    entry_id: int
    gameweek: int
    sample_entry_ids: list[int]
    sample_size: int
    cohort: Literal["overall", "top10k", "elite", "hex"] | None
    population_count: int | None
    data_status: Literal["available", "unavailable"]
    source: Literal["public_selected_entries", "operator_supplied_aggregate"]
    snapshot_generated_at_utc: str | None
    players: list[RankRiskPlayer]
    truncated: bool
    analyzed_at_utc: str
    warnings: list[str]


class LiveRankResult(TypedDict):
    entry_id: int
    gameweek: int
    profile_gameweek: int | None
    provider_week_aligned: bool
    reported_overall_rank: int | None
    reported_overall_points: int | None
    reported_gameweek_rank: int | None
    reported_gameweek_points: int | None
    previous_gameweek_rank: int | None
    previous_gameweek_total: int | None
    reported_rank_improvement: int | None
    analyzed_at_utc: str
    warnings: list[str]


class RankBucket(TypedDict):
    total_points: int
    managers: int


class RankHistogram(TypedDict):
    gameweek: int
    generated_at_utc: str
    basis: Literal["reported_overall", "projected_post_autosub_overall"]
    counts: list[RankBucket]


class SafetyScoreResult(TypedDict):
    entry_id: int
    gameweek: int
    target_rank: int | None
    previous_overall_rank: int | None
    previous_total_points: int | None
    status: Literal["histogram_required", "stale_histogram", "target_outside_population_or_unknown", "conditional_snapshot"]
    population_count: int | None
    snapshot_generated_at_utc: str | None
    snapshot_basis: str | None
    snapshot_source: Literal["caller_supplied", "operator_supplied_aggregate"] | None
    threshold_total_points: int | None
    threshold_net_gameweek_points: int | None
    strictly_above_threshold_net_points: int | None
    caller_current_net_points: int | None
    additional_points_to_threshold: int | None
    additional_points_to_strictly_above: int | None
    rank_interval_at_threshold: list[int] | None
    warnings: list[str]


# Advanced analytics (v0.9)
class LeagueMembership(TypedDict):
    league_id: int
    name: str | None
    kind: Literal["classic", "h2h"]
    league_type: str | None
    rank: int | None
    previous_rank: int | None
    reported_size: int | None
    start_gameweek: int | None


class ManagerLeaguesResult(TypedDict):
    entry_id: int
    classic: list[LeagueMembership] | None
    h2h: list[LeagueMembership] | None
    analyzed_at_utc: str
    warnings: list[str]


class LeagueStanding(TypedDict):
    entry_id: int
    team_name: str | None
    rank: int | None
    previous_rank: int | None
    reported_total: int | None
    event_total: int | None
    matches_played: int | None
    matches_won: int | None
    matches_drawn: int | None
    matches_lost: int | None
    points_for: int | None
    reported_h2h_points: int | None


class LeagueStandingsResult(TypedDict):
    league_id: int
    name: str | None
    kind: Literal["classic", "h2h"]
    page: int
    phase: int | None
    has_next: bool | None
    page_row_count: int
    rows: list[LeagueStanding]
    truncated: bool
    analyzed_at_utc: str
    warnings: list[str]


class ComparedManager(TypedDict):
    profile: ManagerProfile
    squad_ids: list[int] | None
    starting_ids: list[int] | None
    captain_id: int | None
    vice_captain_id: int | None
    active_chip: str | None


class TemplatePlayer(TypedDict):
    player_id: int
    name: str | None
    owned_count: int
    starting_count: int
    captain_flag_count: int
    ownership_pct: float
    effective_ownership_pct: float


class EntryFailure(TypedDict):
    entry_id: int
    reason: str


class ManagerComparisonResult(TypedDict):
    requested_entry_ids: list[int]
    gameweek: int | None
    profile_count: int
    complete_picks_count: int
    profiles: list[ComparedManager]
    template: list[TemplatePlayer]
    profile_failures: list[EntryFailure]
    pick_failures: list[EntryFailure]
    analyzed_at_utc: str
    warnings: list[str]


class TransferPerformanceMove(TypedDict):
    in_id: int
    in_name: str | None
    out_id: int
    out_name: str | None
    in_points: int | None
    out_points: int | None
    raw_gain: int | None


class TransferPerformanceWeek(TypedDict):
    gameweek: int
    status: str
    reported_hit_points: int | None
    transfer_count: int
    moves: list[TransferPerformanceMove]
    raw_points_gain: int | None
    net_points_gain: int | None


class TransferPerformanceResult(TypedDict):
    entry_id: int
    requested_finished_gameweeks: list[int]
    weeks: list[TransferPerformanceWeek]
    complete_week_count: int
    raw_gain_covered_weeks: int | None
    net_gain_covered_weeks: int | None
    analyzed_at_utc: str
    warnings: list[str]


class PlayerSeasonSummary(TypedDict):
    season: str
    points: int | None
    minutes: int | None
    goals: int | None
    assists: int | None
    clean_sheets: int | None
    bonus: int | None
    start_price_m: float | None
    end_price_m: float | None
    xg: float | None
    xa: float | None


class PlayerCareerResult(TypedDict):
    player_id: int
    name: str | None
    past_seasons: list[PlayerSeasonSummary] | None
    current_season: PlayerSeasonSummary
    current_list_price_m: float | None
    analyzed_at_utc: str
    warnings: list[str]


class OpponentMatch(TypedDict):
    fixture_id: int
    gameweek: int
    kickoff_utc: str
    venue: Literal["home", "away"]
    points: int | None
    minutes: int | None
    goals: int | None
    assists: int | None
    xg: float | None
    xa: float | None


class OpponentHistoryResult(TypedDict):
    player_id: int
    name: str | None
    opponent_id: int
    opponent_name: str | None
    venue: Literal["all", "home", "away"]
    history_available: bool
    matches: list[OpponentMatch]
    match_count: int
    appearance_count: int | None
    total_points: int | None
    total_minutes: int | None
    goals: int | None
    assists: int | None
    analyzed_at_utc: str
    warnings: list[str]


# Data-first projections and independent multiweek utilities (v0.9.1)
class HexProjectionPlayer(TypedDict):
    player_id: int
    name: str | None
    status: str | None
    position: str | None
    price_m: float | None
    club_id: int | None
    expected_points: list[float | None]
    total_expected_points: float | None


class HexProjectionResult(TypedDict):
    source: str
    season: str
    generated_at_utc: str | None
    fetched_at_utc: str | None
    recorded_at_utc: str | None
    gameweeks: list[int]
    warnings: list[str]
    players: list[HexProjectionPlayer]
    players_considered: int
    complete_player_count: int
    offset: int
    next_offset: int | None
    truncated: bool
    sort_by: Literal["player_id","total_expected_points"]


class MultiweekScoreInput(TypedDict):
    player_id: int
    scores: list[float | None]


class DecisionPolicyInput(TypedDict, total=False):
    decay: float
    bench_weights: list[float]
    bench_gk_weight: float
    vice_weight: float
    free_transfer_value: float
    min_gain: float
    available_incoming_only: bool


class DecisionPolicy(TypedDict):
    decay: float
    bench_weights: list[float]
    bench_gk_weight: float
    vice_weight: float
    free_transfer_value: float
    min_gain: float
    available_incoming_only: bool


class MultiweekUtilityMetadata(TypedDict):
    score_source: Literal["caller_supplied_unverified"]
    gameweeks: list[int]
    policy: DecisionPolicy
    captain_ids: list[int | None]
    warnings: list[str]


class MultiweekUtilityWeek(TypedDict):
    gameweek: int
    lineup: PlannedLineup
    weighted_utility: float


class MultiweekLineupResult(MultiweekUtilityMetadata):
    weeks: list[MultiweekUtilityWeek | None]
    missing_gameweeks: list[int]
    discounted_utility: float | None


class MultiweekTransferPlan(TypedDict):
    out_ids: list[int]
    in_ids: list[int]
    buy_cost_m: float
    bank_after_m: float | None
    hit_points: int | None
    free_transfer_opportunity_cost: float | None
    gross_utility_gain: float
    net_utility_gain: float | None
    feasibility: Literal["conditional_known_inputs", "conditional_unknown"]
    weeks: list[MultiweekUtilityWeek]


class MultiweekTransferResult(MultiweekUtilityMetadata):
    baseline_utility: float | None
    plans: list[MultiweekTransferPlan]
    candidates_evaluated: int
    missing_squad_player_ids: list[int]
    decision_note: str
    search_complete: bool
    shortlisted_player_ids: list[int]


class PublicMatchup(TypedDict):
    match_id: int
    gameweek: int
    league_id: int | None
    round_name: str | None
    is_knockout: bool | None
    is_bye: bool | None
    entry_1_id: int | None
    entry_1_name: str | None
    entry_1_points: int | None
    entry_2_id: int | None
    entry_2_name: str | None
    entry_2_points: int | None
    reported_winner_id: int | None
    opponent_entry_id: int | None
    opponent_team_name: str | None
    entry_points: int | None
    opponent_points: int | None
    result: Literal["unknown", "scheduled", "won", "lost", "draw", "finished", "in_progress"]


class ManagerCupResult(TypedDict):
    entry_id: int
    gameweek: int | None
    next_gameweek: int | None
    data_status: Literal["available", "unavailable"]
    qualification_state: str | None
    qualification_gameweek: int | None
    qualification_rank: int | None
    qualification_numbers: int | None
    matches: list[PublicMatchup]
    analyzed_at_utc: str
    warnings: list[str]


class H2HMatchesResult(TypedDict):
    league_id: int
    entry_id: int | None
    gameweek: int | None
    next_gameweek: int | None
    page: int
    has_next: bool | None
    data_status: Literal["available"]
    page_row_count: int
    matched_row_count: int
    truncated: bool
    matches: list[PublicMatchup]
    analyzed_at_utc: str
    warnings: list[str]


class ClubStatisticsRow(TypedDict):
    club_id: int
    name: str | None
    short_name: str | None
    metrics: dict[str, float | int | None]
    advanced_fetched_at_utc: str | None


class ClubStatisticsResult(TypedDict):
    season: str
    venue: Literal["all", "home", "away"]
    sort_by: str
    order: Literal["asc", "desc"]
    clubs: list[ClubStatisticsRow]
    advanced_club_count: int
    analyzed_at_utc: str
    warnings: list[str]


class AdvancedPlayerStatisticsRow(TypedDict):
    player_id: int
    name: str | None
    club_id: int | None
    position: str | None
    minutes: float | None
    metrics: dict[str, float | None]
    advanced_fetched_at_utc: str | None


class AdvancedPlayerStatisticsResult(TypedDict):
    season: str
    players: list[AdvancedPlayerStatisticsRow]
    advanced_player_count: int
    analyzed_at_utc: str
    warnings: list[str]


class PlayerMetricRankRow(TypedDict):
    player_id: int
    name: str | None
    club_id: int | None
    position: str | None
    minutes: float | None
    advanced_fetched_at_utc: str | None
    value: float
    rank: int


class PlayerMetricRanking(TypedDict):
    season: str
    metric: str
    per_90: bool
    order: Literal["asc", "desc"]
    players_considered: int
    players_with_metric: int
    missing_metric_count: int
    offset: int
    next_offset: int | None
    players: list[PlayerMetricRankRow]
    analyzed_at_utc: str
    warnings: list[str]

# Additive workflow contracts; legacy tool shapes are unchanged.
class WorkflowMetadata(TypedDict):
    season: str | None
    source: str
    retrieved_at_utc: str
    time_note: str


class ClubIdentity(TypedDict):
    id: int
    name: str
    short_name: str


class PlayerIdentity(TypedDict):
    id: int
    name: str
    short_name: str
    club_id: int
    club_name: str | None
    club_short_name: str
    position: str
    price_m: float


class ClubCatalogResult(TypedDict):
    clubs: list[ClubIdentity]
    metadata: WorkflowMetadata


class EntityResolutionResult(TypedDict):
    query: str
    kind: Literal["club", "player"]
    status: Literal["resolved", "ambiguous", "not_found", "confirmation_required"]
    match_count: int
    match_type: NotRequired[str]
    truncated: NotRequired[bool]
    clubs: list[ClubIdentity]
    players: list[PlayerIdentity]
    metadata: WorkflowMetadata
    message: str


class NamedFixture(FixtureCard):
    home_name: str | None
    away_name: str | None
    opponent_id: int
    opponent_name: str | None
    venue: Literal["H", "A"]
    club_fdr: int | None


class NextFixtureResult(TypedDict):
    identity: EntityResolutionResult
    gameweek: int | None
    fixtures: list[NamedFixture]
    status: str
    mode: NotRequired[Literal["next_fpl_gameweek", "next_chronological", "specific_gameweek"]]
    warnings: NotRequired[list[str]]


class ReplacementMatch(TypedDict):
    fixture_id: int
    gameweek: int | None
    kickoff_utc: str
    minutes: float | None
    starts: float | None
    points: float | None


class ReplacementForecast(TypedDict):
    expected_points: list[float | None]
    total_expected_points: float | None
    gross_gain_vs_hold: float | None
    net_gain_after_hit: float | None


class ReplacementForecastMetadata(TypedDict):
    source: str
    season: str | None
    generated_at_utc: str | None
    fetched_at_utc: str | None
    recorded_at_utc: str | None
    gameweeks: list[int]


class ReplacementEvidence(TypedDict):
    player: PlayerCard
    club_name: str | None
    recent: PerformanceAnalysis | None
    recent_status: Literal["available", "partial", "no_usable_history", "unavailable"]
    schedule: ClubOutlook
    recent_match_log: NotRequired[list[ReplacementMatch]]
    shortlist_reason: NotRequired[str]
    forecast: NotRequired[ReplacementForecast]
    affordable_with_supplied_bank: NotRequired[bool | None]


class ReplacementResult(TypedDict):
    identity: EntityResolutionResult
    candidate_resolutions: list[EntityResolutionResult]
    outgoing: ReplacementEvidence | None
    candidates: list[ReplacementEvidence]
    gameweeks: list[int]
    status: str
    warnings: list[str]
    evidence_status: NotRequired[Literal["complete", "partial", "insufficient"]]
    forecast_status: NotRequired[Literal["not_requested", "not_configured", "available", "partial", "unavailable"]]
    forecast_metadata: NotRequired[ReplacementForecastMetadata | None]
    eligible_count: NotRequired[int | None]
    shortlist_truncated: NotRequired[bool | None]
