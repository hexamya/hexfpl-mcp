"""Season club and player statistics with optional normalized, read-only snapshots.

Core club results are computed from finished, checked FPL fixtures. Optional
provider statistics are never inferred from FPL player sums. A missing metric
is unknown, not zero. No caller-supplied paths or external scraping.
"""
from datetime import datetime, timezone, timedelta
import json
import math
import os
from pathlib import Path
import stat

from .performance import number, timestamp

SEASON = "2026/27"
MAX_BYTES = 2 * 1024 * 1024
MAX_AGE = timedelta(hours=72)
CLUB_EXTRA = ("xg", "xga", "xa", "xgot", "shots", "shots_on_target",
              "box_touches", "key_passes", "corners", "penalties_won",
              "possession_pct", "pass_accuracy_pct", "tackles_won",
              "interceptions", "clearances", "blocks", "duels_won",
              "dribbles", "passes", "yellow_cards", "red_cards")
PLAYER_EXTRA = ("shots", "shots_on_target", "xgot", "box_touches",
                "key_passes", "through_balls", "dribbles", "passes",
                "tackles_won", "interceptions", "clearances", "blocks",
                "duels_won", "aerial_duels_won", "ground_duels_won",
                "fouls_won", "fouls_committed", "offsides", "xgot_conceded",
                "headed_goals")
PLAYER_CORE = {
    "minutes": "minutes", "starts": "starts", "points": "total_points",
    "goals": "goals_scored", "assists": "assists", "xg": "expected_goals",
    "xa": "expected_assists", "xgc": "expected_goals_conceded",
    "clean_sheets": "clean_sheets", "defensive_contributions": "defensive_contribution",
    "tackles": "tackles", "recoveries": "recoveries", "saves": "saves",
    "bonus": "bonus", "bps": "bps", "yellow_cards": "yellow_cards",
    "red_cards": "red_cards",
}
CLUB_CORE = ("played", "wins", "draws", "losses", "goals_for", "goals_against",
             "goal_difference", "match_points", "clean_sheets")
PLAYER_METRICS = tuple(PLAYER_CORE) + ("xgi",) + PLAYER_EXTRA
CLUB_METRICS = CLUB_CORE + CLUB_EXTRA
POSITIONS = ("GKP", "DEF", "MID", "FWD")


def _int(v, low=0):
    return v if type(v) is int and v >= low else None


def _numeric(v):
    if type(v) not in (int, float) or not math.isfinite(v) or not 0 <= v <= 1e9:
        return None
    return float(v)


def _catalog(data, key):
    rows = data.get(key)
    if not isinstance(rows, list) or not rows:
        raise ValueError("Current FPL catalog unavailable")
    result = {}
    for row in rows:
        if not isinstance(row, dict):
            raise ValueError("Malformed catalog")
        i = _int(row.get("id"), 1)
        if i is None or i in result:
            raise ValueError("Invalid catalog ID")
        result[i] = row
    return result


def _ids(ids, catalog, max_ids):
    if ids is None:
        return list(catalog)
    if not 1 <= len(ids) <= max_ids or any(type(i) is not int or i not in catalog for i in ids) or len(set(ids)) != len(ids):
        raise ValueError(f"Supply 1–{max_ids} distinct known IDs")
    return ids


def _validate_snapshot(payload, kind, now):
    if kind not in ("clubs", "players"):
        raise ValueError("Invalid snapshot kind")
    if (not isinstance(payload, dict) or type(payload.get("schema_version")) is not int
            or payload["schema_version"] != 1 or payload.get("season") != SEASON
            or payload.get("kind") != kind):
        raise ValueError("Invalid snapshot contract")
    rows = payload.get("rows")
    limit = 20 if kind == "clubs" else 3000
    allowed = CLUB_EXTRA if kind == "clubs" else PLAYER_EXTRA
    if not isinstance(rows, list) or not 1 <= len(rows) <= limit:
        raise ValueError("Invalid snapshot coverage")
    result = {}
    seen = set()
    for r in rows:
        if not isinstance(r, dict):
            raise ValueError("Invalid statistics row")
        i = _int(r.get("id"), 1)
        code = _int(r.get("code"), 1)
        fetched = timestamp(r.get("fetched_at_utc"))
        vals = r.get("metrics")
        if i is None or i in seen or code is None or fetched is None or fetched > now or not isinstance(vals, dict):
            raise ValueError("Invalid statistics row identity or timestamp")
        seen.add(i)
        if not set(vals).issubset(allowed):
            raise ValueError("Unknown metric in statistics snapshot")
        normalized = {}
        for k, v in vals.items():
            n = _numeric(v) if v is not None else None
            if (v is not None and n is None) or (k.endswith("_pct") and n is not None and n > 100):
                raise ValueError("Invalid statistics metric")
            normalized[k] = n
        games = _int(r.get("games_played")) if kind == "clubs" else None
        if kind == "clubs" and (games is None or games > 38):
            raise ValueError("Invalid club match count")
        # A stale row never makes a newer row look stale, or vice versa.
        if now - fetched <= MAX_AGE:
            result[i] = {"code": code, "fetched_at_utc": fetched.isoformat(),
                         "games_played": games, "metrics": normalized}
    return result


def read_snapshot(kind, now):
    if kind not in ("clubs", "players"):
        raise ValueError("Invalid snapshot kind")
    root = os.getenv("HEXFPL_STATS_SNAPSHOT_DIR")
    if not root or not Path(root).is_absolute():
        return {}
    path = Path(root) / f"{kind}.json"
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0) | getattr(os, "O_NONBLOCK", 0))
        with os.fdopen(fd, "rb") as f:
            info = os.fstat(f.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_size > MAX_BYTES:
                return {}
            raw = f.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            return {}
        return _validate_snapshot(json.loads(raw), kind, now)
    except (OSError, ValueError, RecursionError, OverflowError):
        return {}


def _extra(row, source, allowed, games=None):
    if (source is None or source["code"] != row.get("code")
            or (games is not None and source["games_played"] != games)):
        return {k: None for k in allowed}, None
    return {k: source["metrics"].get(k) for k in allowed}, source["fetched_at_utc"]


def _fixture_totals(data, fixtures, catalog, venue):
    events = {e["id"] for e in data.get("events", []) if isinstance(e, dict)
              and _int(e.get("id"), 1) is not None and e.get("finished") is True
              and e.get("data_checked") is True}
    if not isinstance(fixtures, list):
        raise ValueError("Fixtures unavailable")
    totals = {i: dict.fromkeys(CLUB_CORE, 0) for i in catalog}
    seen = set()
    for f in fixtures:
        if not isinstance(f, dict):
            raise ValueError("Malformed fixture")
        if f.get("event") not in events or f.get("finished") is not True:
            continue
        mid = _int(f.get("id"), 1)
        h, a = f.get("team_h"), f.get("team_a")
        hg, ag = _int(f.get("team_h_score")), _int(f.get("team_a_score"))
        if mid is None or mid in seen or h not in catalog or a not in catalog or h == a or hg is None or ag is None:
            raise ValueError("Invalid or duplicate checked fixture")
        seen.add(mid)
        for i, gf, ga, side in ((h, hg, ag, "home"), (a, ag, hg, "away")):
            if venue not in ("all", side):
                continue
            t = totals[i]
            t["played"] += 1
            t["wins"] += int(gf > ga)
            t["draws"] += int(gf == ga)
            t["losses"] += int(gf < ga)
            t["goals_for"] += gf
            t["goals_against"] += ga
            t["goal_difference"] += gf - ga
            t["match_points"] += 3 if gf > ga else int(gf == ga)
            t["clean_sheets"] += int(ga == 0)
    return totals


def club_stats(data, fixtures, club_ids=None, venue="all", sort_by="match_points", order="desc", now=None):
    if venue not in ("all", "home", "away") or sort_by not in CLUB_METRICS or order not in ("asc", "desc"):
        raise ValueError("Invalid club filter or sort metric")
    now = now or datetime.now(timezone.utc)
    catalog = _catalog(data, "teams")
    ids = _ids(club_ids, catalog, 20)
    totals = _fixture_totals(data, fixtures, catalog, venue)
    snapshot = read_snapshot("clubs", now) if venue == "all" else {}
    rows = []
    for i in ids:
        team = catalog[i]
        t = totals[i]
        extra, observed = _extra(team, snapshot.get(i), CLUB_EXTRA, t["played"])
        rows.append({"club_id": i, "name": team.get("name"), "short_name": team.get("short_name"),
                     "metrics": {**t, **extra}, "advanced_fetched_at_utc": observed})
    rows.sort(key=lambda r: (r["metrics"][sort_by] is None,
                             (r["metrics"][sort_by] or 0) * (-1 if order == "desc" else 1), r["club_id"]))
    return {"season": SEASON, "venue": venue, "sort_by": sort_by, "order": order,
            "clubs": rows, "advanced_club_count": sum(r["advanced_fetched_at_utc"] is not None for r in rows),
            "analyzed_at_utc": now.isoformat(),
            "warnings": ["Core club totals use finished, data-checked FPL fixtures only; match points exclude administrative deductions.",
                         "Advanced season metrics are optional operator-provisioned data, not player sums.",
                         "Advanced data is suppressed for home/away filters, stale rows, code or match-count mismatch; null means unavailable.",
                         "Source fetch time is not necessarily publication or generation time."]}


def _player_rows(data, player_ids, position, club_ids, min_minutes, now):
    catalog = _catalog(data, "elements")
    clubs = _catalog(data, "teams")
    ids = _ids(player_ids, catalog, 100)
    if position is not None and position not in POSITIONS:
        raise ValueError("Invalid position")
    if type(min_minutes) is not int or not 0 <= min_minutes <= 5000:
        raise ValueError("Invalid minimum minutes")
    selected = set(_ids(club_ids, clubs, 20)) if club_ids is not None else None
    snapshot = read_snapshot("players", now)
    rows = []
    for i in ids:
        p = catalog[i]
        pos = POSITIONS[p["element_type"]-1] if _int(p.get("element_type"), 1) in (1,2,3,4) else None
        if position is not None and pos != position:
            continue
        if selected is not None and p.get("team") not in selected:
            continue
        core = {k: number(p.get(v)) for k,v in PLAYER_CORE.items()}
        minutes = core["minutes"]
        if min_minutes and (minutes is None or minutes < min_minutes):
            continue
        core["xgi"] = round(core["xg"] + core["xa"], 6) if core["xg"] is not None and core["xa"] is not None else None
        extra, observed = _extra(p, snapshot.get(i), PLAYER_EXTRA)
        rows.append({"player_id": i, "name": p.get("web_name"), "club_id": p.get("team"),
                     "position": pos, "minutes": minutes, "metrics": {**core, **extra},
                     "advanced_fetched_at_utc": observed})
    return rows


def player_stats(data, player_ids, now=None):
    if player_ids is None:
        raise ValueError("Explicit player IDs are required")
    now = now or datetime.now(timezone.utc)
    rows = _player_rows(data, player_ids, None, None, 0, now)
    return {"season": SEASON, "players": rows,
            "advanced_player_count": sum(r["advanced_fetched_at_utc"] is not None for r in rows),
            "analyzed_at_utc": now.isoformat(), "warnings": _warnings()}


def _warnings():
    return ["Season totals, not recent-form windows. Current club is the FPL catalog club.",
            "Public FPL metrics and optional operator-provisioned advanced metrics may have different update times.",
            "Missing metrics are null, including absent provider fields; source fetch time is not source generation time.",
            "Per-90 uses current published FPL minutes; mixed-source normalization may be imperfect."]


def rank_players(data, metric, position=None, club_ids=None, min_minutes=0,
                 per_90=False, order="desc", limit=50, offset=0, now=None):
    if metric not in PLAYER_METRICS or order not in ("asc", "desc") or type(per_90) is not bool:
        raise ValueError("Invalid metric, sort order or rate")
    if per_90 and metric in ("minutes", "starts"):
        raise ValueError("Per-90 is not supported for minutes or starts")
    if type(limit) is not int or not 1 <= limit <= 100 or type(offset) is not int or not 0 <= offset <= 3000:
        raise ValueError("Invalid pagination")
    now = now or datetime.now(timezone.utc)
    rows = _player_rows(data, None, position, club_ids, min_minutes, now)
    ranked = []
    for r in rows:
        value = r["metrics"][metric]
        if per_90:
            minutes = r["minutes"]
            value = round(value * 90 / minutes, 6) if value is not None and minutes is not None and minutes > 0 else None
        if value is not None:
            ranked.append({k: r[k] for k in ("player_id", "name", "club_id", "position", "minutes", "advanced_fetched_at_utc")} | {"value": value})
    ranked.sort(key=lambda r: (r["value"] * (-1 if order == "desc" else 1), r["player_id"]))
    for i, r in enumerate(ranked, 1):
        r["rank"] = i
    return {"season": SEASON, "metric": metric, "per_90": per_90, "order": order,
            "players_considered": len(rows), "players_with_metric": len(ranked),
            "missing_metric_count": len(rows)-len(ranked), "offset": offset,
            "next_offset": offset+limit if offset+limit < len(ranked) else None,
            "players": ranked[offset:offset+limit], "analyzed_at_utc": now.isoformat(),
            "warnings": _warnings() + ["Ranking excludes unknown values; ties use player ID for deterministic ordering."]}
