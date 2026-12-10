"""Public leagues, bounded manager comparison, and historical analytics."""
from collections import Counter, defaultdict
from datetime import datetime, timezone
from time import monotonic
from typing import Literal

from .manager import validate_entry, validate_gameweek, normalize_profile, money_m
from .performance import number, timestamp
from .live_intelligence import resolve_event, _picks, _catalog, _int, _live_rows

LeagueKind = Literal["classic", "h2h"]


def _now():
    return datetime.now(timezone.utc).isoformat()


def _text(x):
    return x if isinstance(x, str) else None


def _fields(row, keys):
    return {k: row[k] for k in keys if k in row}


def sanitize_memberships(raw):
    if not isinstance(raw, dict):
        return None
    result = {}
    for kind in ("classic", "h2h"):
        rows = raw.get(kind)
        result[kind] = [_fields(r, ("id", "name", "league_type", "entry_rank",
                                    "entry_last_rank", "rank_count", "start_event"))
                        for r in rows if isinstance(r, dict)] if isinstance(rows, list) else None
    return result


def sanitize_standings(raw):
    league, table = raw.get("league"), raw.get("standings")
    return {"league": _fields(league, ("id", "name", "league_type", "scoring", "start_event"))
            if isinstance(league, dict) else None,
            "standings": {"page": table.get("page"), "has_next": table.get("has_next"),
                          "results": [_fields(r, ("entry", "entry_name", "rank", "last_rank",
                                                "total", "event_total", "matches_played",
                                                "matches_won", "matches_drawn", "matches_lost",
                                                "points_for", "total_points"))
                                      for r in table["results"] if isinstance(r, dict)]
                          if isinstance(table.get("results"), list) else None}
            if isinstance(table, dict) else None}


def manager_leagues(entry_id, profile):
    validate_entry(entry_id)
    if profile.get("id") not in (None, entry_id):
        raise ValueError("Entry response mismatch")
    raw = profile.get("leagues")
    result = {"entry_id": entry_id, "classic": None, "h2h": None, "analyzed_at_utc": _now(),
              "warnings": ["Only publicly reported memberships; private or unpublished data may be unavailable.",
                           "Rank and size may be provisional; no join codes or account-holder identity."]}
    for kind in ("classic", "h2h"):
        rows = raw.get(kind) if isinstance(raw, dict) else None
        if not isinstance(rows, list):
            continue
        result[kind] = []
        seen = set()
        for r in rows:
            i = _int(r.get("id"), 1)
            if i is None or i in seen:
                continue
            seen.add(i)
            result[kind].append({"league_id": i, "name": _text(r.get("name")), "kind": kind,
                                 "league_type": _text(r.get("league_type")),
                                 "rank": _int(r.get("entry_rank"), 1),
                                 "previous_rank": _int(r.get("entry_last_rank"), 1),
                                 "reported_size": _int(r.get("rank_count"), 0),
                                 "start_gameweek": _int(r.get("start_event"), 1, 38)})
    return result


def validate_league(league_id, kind, page, phase, limit=50):
    validate_entry(league_id)
    if kind not in ("classic", "h2h") or type(page) is not int or not 1 <= page <= 1000:
        raise ValueError("Invalid league kind or page")
    if type(phase) is not int or not 1 <= phase <= 20 or (kind == "h2h" and phase != 1):
        raise ValueError("Invalid phase; H2H supports phase 1 only")
    if type(limit) is not int or not 1 <= limit <= 50:
        raise ValueError("limit must be 1–50")


def league_standings(league_id, kind, page, phase, raw, limit=50):
    validate_league(league_id, kind, page, phase, limit)
    league, table = raw.get("league"), raw.get("standings")
    if not isinstance(league, dict) or league.get("id") != league_id or not isinstance(table, dict):
        raise ValueError("League standings unavailable or mismatched")
    if table.get("page") != page or not isinstance(table.get("results"), list):
        raise ValueError("Standings page unavailable or mismatched")
    rows, seen = [], set()
    for r in table["results"]:
        i = _int(r.get("entry"), 1)
        if i is None or i in seen:
            raise ValueError("Duplicate or invalid league entry")
        seen.add(i)
        rows.append({"entry_id": i, "team_name": _text(r.get("entry_name")),
                     "rank": _int(r.get("rank"), 1), "previous_rank": _int(r.get("last_rank"), 1),
                     "reported_total": _int(r.get("total")), "event_total": _int(r.get("event_total")),
                     "matches_played": _int(r.get("matches_played"), 0),
                     "matches_won": _int(r.get("matches_won"), 0),
                     "matches_drawn": _int(r.get("matches_drawn"), 0),
                     "matches_lost": _int(r.get("matches_lost"), 0),
                     "points_for": _int(r.get("points_for")),
                     "reported_h2h_points": _int(r.get("total_points"))})
    return {"league_id": league_id, "name": _text(league.get("name")), "kind": kind,
            "page": page, "phase": phase if kind == "classic" else None,
            "has_next": table.get("has_next") if type(table.get("has_next")) is bool else None,
            "page_row_count": len(rows), "rows": rows[:limit], "truncated": len(rows) > limit,
            "analyzed_at_utc": _now(),
            "warnings": ["One public standings page, up to 50 records. Use has_next to request another page.",
                         "Preserves provider ranks and ties; H2H league points are not season fantasy points.",
                         "No account-holder names, join codes or private data."]}


def compare_managers(client, entry_ids, gameweek=None):
    if not 2 <= len(entry_ids) <= 20 or any(type(i) is not int or i < 1 for i in entry_ids) or len(set(entry_ids)) != len(entry_ids):
        raise ValueError("Supply 2–20 distinct positive entry IDs")
    if gameweek is not None:
        validate_gameweek(gameweek)
    start = monotonic()
    catalog = {}
    if gameweek is not None:
        data = client.bootstrap()
        resolve_event(data, gameweek)
        catalog = _catalog(data)
    managers, failures, pick_failures = [], [], []
    owned, starters, caps, mult = Counter(), Counter(), Counter(), Counter()
    complete = 0
    for i in entry_ids:
        if monotonic()-start >= 45:
            failures.append({"entry_id": i, "reason": "request_budget"})
            continue
        try:
            profile = normalize_profile(i, client.entry(i))
        except (ValueError, RuntimeError):
            failures.append({"entry_id": i, "reason": "public_profile_unavailable"})
            continue
        row = {"profile": profile, "squad_ids": None, "starting_ids": None,
               "captain_id": None, "vice_captain_id": None, "active_chip": None}
        if gameweek is not None:
            if monotonic()-start >= 45:
                pick_failures.append({"entry_id": i, "reason": "request_budget"})
            else:
                try:
                    picks, chip, captain, vice = _picks(client.entry_picks(i, gameweek), gameweek, catalog)
                    row.update(squad_ids=[p["element"] for p in picks],
                               starting_ids=[p["element"] for p in picks[:11]],
                               captain_id=captain, vice_captain_id=vice, active_chip=chip)
                    complete += 1
                    for p in picks:
                        pid = p["element"]
                        owned[pid] += 1
                        starters[pid] += p["position"] <= 11
                        caps[pid] += p["is_captain"]
                        mult[pid] += p["multiplier"]
                except (ValueError, RuntimeError):
                    pick_failures.append({"entry_id": i, "reason": "public_picks_unavailable"})
        managers.append(row)
    managers.sort(key=lambda r: (r["profile"]["overall_rank"] is None,
                                r["profile"]["overall_rank"] or 0, r["profile"]["entry_id"]))
    template = [{"player_id": i, "name": _text(catalog[i].get("web_name")),
                 "owned_count": owned[i], "starting_count": starters[i], "captain_flag_count": caps[i],
                 "ownership_pct": round(100*owned[i]/complete, 4),
                 "effective_ownership_pct": round(100*mult[i]/complete, 4)}
                for i in sorted(owned, key=lambda i: (-owned[i], -mult[i], i))]
    return {"requested_entry_ids": entry_ids, "gameweek": gameweek, "profile_count": len(managers),
            "complete_picks_count": complete, "profiles": managers, "template": template,
            "profile_failures": failures, "pick_failures": pick_failures, "analyzed_at_utc": _now(),
            "warnings": ["Profiles are current public reports, not historical standings for the picks week.",
                         "Template denominator is complete returned squads only; sample EO is not global EO.",
                         "Starting order and captain flags are reported; EO uses scoring multipliers.",
                         "20 entries and 45-second admission budget; no retry or credential access."]}


def transfer_performance(client, entry_id, n=5):
    validate_entry(entry_id)
    if type(n) is not int or not 1 <= n <= 6:
        raise ValueError("n must be 1–6 completed gameweeks")
    start = monotonic()
    data, history, transfers = client.bootstrap(), client.entry_history(entry_id), client.entry_transfers(entry_id)
    catalog = _catalog(data)
    finished = sorted({e["id"] for e in data.get("events", []) if type(e.get("id")) is int
                       and e.get("finished") is True and e.get("data_checked") is True})[-n:]
    raw_weeks, raw_chips = history.get("current"), history.get("chips")
    by_week, by_chip, by_move = defaultdict(list), defaultdict(list), defaultdict(list)
    if not isinstance(raw_weeks, list) or not isinstance(raw_chips, list) or not isinstance(transfers, list):
        raise ValueError("Incomplete public history or transfer log")
    for collection, index in ((raw_weeks, by_week), (raw_chips, by_chip), (transfers, by_move)):
        for r in collection:
            if not isinstance(r, dict) or _int(r.get("event"), 1, 38) is None:
                raise ValueError("Malformed public history")
            index[r["event"]].append(r)
    rows = []
    for gw in finished:
        moves = by_move[gw]
        base = {"gameweek": gw, "status": "unavailable", "reported_hit_points": None,
                "transfer_count": len(moves), "moves": [], "raw_points_gain": None, "net_points_gain": None}
        rows.append(base)
        if len(by_week[gw]) != 1 or len(by_chip[gw]) > 1:
            continue
        week = by_week[gw][0]
        hits = _int(week.get("event_transfers_cost"), 0)
        base["reported_hit_points"] = hits
        chip = by_chip[gw][0].get("name") if by_chip[gw] else None
        if chip in ("wildcard", "freehit"):
            base["status"] = "excluded_transfer_chip"
            continue
        if chip not in (None, "3xc", "bboost") or _int(week.get("event_transfers"), 0) != len(moves) or hits is None:
            continue
        if not moves:
            if hits == 0:
                base.update(status="complete", raw_points_gain=0, net_points_gain=0)
            continue
        if len(moves) > 20 or any(_int(t.get("element_in"), 1) is None or _int(t.get("element_out"), 1) is None for t in moves):
            continue
        ins, outs = [t["element_in"] for t in moves], [t["element_out"] for t in moves]
        if len(set(ins)) != len(ins) or len(set(outs)) != len(outs) or set(ins) & set(outs):
            base["status"] = "excluded_transfer_chain"
            continue
        if monotonic()-start >= 45:
            base["status"] = "request_budget"
            continue
        try:
            live = _live_rows(client.live(gw))
        except (ValueError, RuntimeError):
            continue
        pts = {i: _int(((live.get(i) or {}).get("stats") or {}).get("total_points")) for i in set(ins+outs)}
        for t in moves:
            i, o = t["element_in"], t["element_out"]
            base["moves"].append({"in_id": i, "in_name": _text(catalog.get(i, {}).get("web_name")),
                                  "out_id": o, "out_name": _text(catalog.get(o, {}).get("web_name")),
                                  "in_points": pts[i], "out_points": pts[o],
                                  "raw_gain": pts[i]-pts[o] if pts[i] is not None and pts[o] is not None else None})
        if all(r["raw_gain"] is not None for r in base["moves"]):
            gain = sum(r["raw_gain"] for r in base["moves"])
            base.update(status="complete", raw_points_gain=gain, net_points_gain=gain-hits)
    complete = [r for r in rows if r["status"] == "complete"]
    return {"entry_id": entry_id, "requested_finished_gameweeks": finished, "weeks": rows,
            "complete_week_count": len(complete),
            "raw_gain_covered_weeks": sum(r["raw_points_gain"] for r in complete) if complete else None,
            "net_gain_covered_weeks": sum(r["net_points_gain"] for r in complete) if complete else None,
            "analyzed_at_utc": _now(),
            "warnings": ["Immediate checked-gameweek raw player-point comparison only, not counterfactual team scoring.",
                         "Excludes Wildcard, Free Hit, chains and incomplete weeks; ignores captaincy, bench and later holdings.",
                         "Deduct reported hits once per covered gameweek; totals cover complete weeks only."]}


def _season(r, season, current=False):
    return {"season": season, "points": _int(r.get("total_points")), "minutes": _int(r.get("minutes"), 0),
            "goals": _int(r.get("goals_scored"), 0), "assists": _int(r.get("assists"), 0),
            "clean_sheets": _int(r.get("clean_sheets"), 0), "bonus": _int(r.get("bonus"), 0),
            "start_price_m": None if current else money_m(r.get("start_cost")),
            "end_price_m": None if current else money_m(r.get("end_cost")),
            "xg": number(r.get("expected_goals")), "xa": number(r.get("expected_assists"))}


def player_career(data, player_id, summary):
    validate_entry(player_id)
    catalog = _catalog(data)
    if player_id not in catalog:
        raise ValueError("Unknown current-season player")
    p, raw = catalog[player_id], summary.get("history_past")
    rows = [_season(r, r["season_name"]) for r in raw if isinstance(r, dict)
            and isinstance(r.get("season_name"), str)] if isinstance(raw, list) else None
    return {"player_id": player_id, "name": _text(p.get("web_name")), "past_seasons": rows,
            "current_season": _season(p, "current", True), "current_list_price_m": money_m(p.get("now_cost")),
            "analyzed_at_utc": _now(),
            "warnings": ["FPL season summaries for this current player ID, not full football career.",
                         "No historical fixture-level opponent records or cross-season ID joins; current season is partial."]}


def opponent_history(data, player_id, summary, opponent_id, venue="all"):
    validate_entry(player_id)
    validate_entry(opponent_id)
    if venue not in ("all", "home", "away"):
        raise ValueError("Unknown venue")
    catalog, teams = _catalog(data), {t["id"]: t for t in data["teams"]}
    if player_id not in catalog or opponent_id not in teams:
        raise ValueError("Unknown player or current-season club")
    raw, rows, seen = summary.get("history"), [], set()
    checked = {e["id"] for e in data.get("events", []) if e.get("finished") is True and e.get("data_checked") is True}
    if isinstance(raw, list):
        for r in raw:
            if not isinstance(r, dict) or r.get("opponent_team") != opponent_id or r.get("round") not in checked:
                continue
            home = r.get("was_home")
            if type(home) is not bool or (venue == "home" and not home) or (venue == "away" and home):
                continue
            fixture, kickoff = _int(r.get("fixture"), 1), timestamp(r.get("kickoff_time"))
            if fixture is None or fixture in seen or kickoff is None:
                raise ValueError("Invalid or duplicate historical fixture")
            seen.add(fixture)
            rows.append({"fixture_id": fixture, "gameweek": r["round"], "kickoff_utc": kickoff.isoformat(),
                         "venue": "home" if home else "away", "points": _int(r.get("total_points")),
                         "minutes": _int(r.get("minutes"), 0), "goals": _int(r.get("goals_scored"), 0),
                         "assists": _int(r.get("assists"), 0), "xg": number(r.get("expected_goals")),
                         "xa": number(r.get("expected_assists"))})
    rows.sort(key=lambda r: (r["kickoff_utc"], r["fixture_id"]))
    def total(k):
        return sum(r[k] for r in rows) if rows and all(r[k] is not None for r in rows) else None
    return {"player_id": player_id, "name": _text(catalog[player_id].get("web_name")),
            "opponent_id": opponent_id, "opponent_name": _text(teams[opponent_id].get("name")),
            "venue": venue, "history_available": isinstance(raw, list), "matches": rows,
            "match_count": len(rows),
            "appearance_count": sum(r["minutes"] > 0 for r in rows) if rows and all(r["minutes"] is not None for r in rows) else None,
            "total_points": total("points"), "total_minutes": total("minutes"), "goals": total("goals"),
            "assists": total("assists"), "analyzed_at_utc": _now(),
            "warnings": ["Current-season checked fixture history only, including recorded zero-minute rows.",
                         "No previous-season opponent data or inference of missing games; no predictive claim."]}
