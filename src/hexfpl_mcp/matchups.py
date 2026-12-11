"""Public cup and H2H matches; no authentication or private membership access."""
from datetime import datetime, timezone

from .manager import validate_entry, validate_gameweek
from .live_intelligence import _int

MATCH_FIELDS = (
    "id", "event", "league", "cup_league", "knockout_name", "is_knockout",
    "is_bye", "finished", "started", "winner", "entry_1_entry", "entry_2_entry",
    "entry_1_name", "entry_2_name", "entry_1_points", "entry_2_points",
)


def _text(x):
    return x if isinstance(x, str) else None


def _bool(x):
    return x if type(x) is bool else None


def _fields(row, keys):
    return {k: row[k] for k in keys if k in row}


def sanitize_cup(raw):
    """Retain only public match fields before caching the entry response."""
    if not isinstance(raw, dict):
        return None
    status = raw.get("status")
    return {
        "cup_league": _int(raw.get("cup_league"), 1),
        "status": _fields(status, ("qualification_event", "qualification_numbers",
                                   "qualification_rank", "qualification_state"))
                  if isinstance(status, dict) else None,
        "matches": sanitize_match_rows(raw.get("matches")),
    }


def sanitize_match_rows(raw):
    if not isinstance(raw, list):
        return None
    if len(raw) > 2000 or any(not isinstance(r, dict) for r in raw):
        raise ValueError("Invalid public match list")
    return [_fields(r, MATCH_FIELDS) for r in raw]


def sanitize_h2h(raw):
    return {"results": sanitize_match_rows(raw.get("results")),
            "has_next": _bool(raw.get("has_next")),
            "page": _int(raw.get("page"), 1)}


def validate_h2h(league_id, entry_id=None, gameweek=None, page=1, limit=50):
    validate_entry(league_id)
    if entry_id is not None:
        validate_entry(entry_id)
    if gameweek is not None:
        validate_gameweek(gameweek)
    if type(page) is not int or not 1 <= page <= 1000:
        raise ValueError("page must be 1–1000")
    if type(limit) is not int or not 1 <= limit <= 50:
        raise ValueError("limit must be 1–50")


def schedule(data):
    rows = data.get("events", [])
    if not isinstance(rows, list):
        return {}, None
    events = {r["id"]: r for r in rows if isinstance(r, dict)
              and _int(r.get("id"), 1, 38) is not None}
    nxt = [gw for gw, r in events.items() if r.get("is_next") is True]
    return events, nxt[0] if len(nxt) == 1 else None


def _match(raw, events, entry_id=None, league_id=None):
    mid, gw = _int(raw.get("id"), 1), _int(raw.get("event"), 1, 38)
    if mid is None or gw is None:
        raise ValueError("Invalid match ID or gameweek")
    a, b = (_int(raw.get("entry_1_entry"), 1), _int(raw.get("entry_2_entry"), 1))
    if a is not None and a == b:
        raise ValueError("Invalid match participants")
    lid = _int(raw.get("league"), 1) or _int(raw.get("cup_league"), 1)
    if league_id is not None and lid is not None and lid != league_id:
        raise ValueError("Match league mismatch")
    lid = lid or league_id
    winner = _int(raw.get("winner"), 1)
    if winner is not None and winner not in (a, b):
        raise ValueError("Match winner does not participate")
    event = events.get(gw, {})
    # Do not interpret scheduled 0–0 placeholders as final scores or draws.
    checked = event.get("finished") is True and event.get("data_checked") is True
    explicit_finished = _bool(raw.get("finished"))
    finished = explicit_finished is True or (explicit_finished is None and checked)
    upcoming = event.get("is_next") is True or (event and event.get("finished") is False
                  and event.get("is_current") is False and explicit_finished is not True)
    p1 = _int(raw.get("entry_1_points"))
    p2 = _int(raw.get("entry_2_points"))
    if upcoming:
        p1 = p2 = None
    own, opponent, opponent_name, own_pts, opp_pts = None, None, None, None, None
    if entry_id is not None:
        if entry_id == a:
            own, opponent, opponent_name, own_pts, opp_pts = a, b, _text(raw.get("entry_2_name")), p1, p2
        elif entry_id == b:
            own, opponent, opponent_name, own_pts, opp_pts = b, a, _text(raw.get("entry_1_name")), p2, p1
        else:
            raise ValueError("Requested entry does not participate")
    result = "unknown"
    if upcoming:
        result = "scheduled"
    elif finished and winner is not None and own is not None:
        result = "won" if winner == own else "lost"
    elif finished and own is not None and raw.get("is_knockout") is False and (
            own_pts is not None and own_pts == opp_pts and winner is None):
        result = "draw"
    elif finished:
        result = "finished"
    elif event.get("is_current") is True or raw.get("started") is True:
        result = "in_progress"
    return {"match_id": mid, "gameweek": gw, "league_id": lid,
            "round_name": _text(raw.get("knockout_name")),
            "is_knockout": _bool(raw.get("is_knockout")), "is_bye": _bool(raw.get("is_bye")),
            "entry_1_id": a, "entry_1_name": _text(raw.get("entry_1_name")), "entry_1_points": p1,
            "entry_2_id": b, "entry_2_name": _text(raw.get("entry_2_name")), "entry_2_points": p2,
            "reported_winner_id": winner, "opponent_entry_id": opponent,
            "opponent_team_name": opponent_name, "entry_points": own_pts,
            "opponent_points": opp_pts, "result": result}


def cup_matches(entry_id, profile, data, gameweek=None):
    validate_entry(entry_id)
    if gameweek is not None:
        validate_gameweek(gameweek)
    if profile.get("id") != entry_id:
        raise ValueError("Entry response mismatch")
    events, nxt = schedule(data)
    leagues = profile.get("leagues")
    leagues = leagues if isinstance(leagues, dict) else {}
    cup = leagues.get("cup")
    cup = cup if isinstance(cup, dict) else {}
    status = cup.get("status")
    status = status if isinstance(status, dict) else {}
    lists = [rows for rows in (cup.get("matches"), leagues.get("cup_matches")) if isinstance(rows, list)]
    rows = {}
    for raw_list in lists:
        for raw in raw_list:
            m = _match(raw, events, entry_id)
            # Duplicate publication of the same match is possible.
            key = m["match_id"]
            if key in rows and rows[key] != m:
                raise ValueError("Conflicting public cup match records")
            rows[key] = m
    all_matches = sorted(rows.values(), key=lambda r: (r["gameweek"], r["match_id"]))
    matches = [r for r in all_matches if gameweek is None or r["gameweek"] == gameweek]
    return {"entry_id": entry_id, "gameweek": gameweek, "next_gameweek": nxt,
            "data_status": "available" if lists else "unavailable",
            "qualification_state": _text(status.get("qualification_state")),
            "qualification_gameweek": _int(status.get("qualification_event"), 1, 38),
            "qualification_rank": _int(status.get("qualification_rank"), 1),
            "qualification_numbers": _int(status.get("qualification_numbers"), 0),
            "matches": matches, "analyzed_at_utc": datetime.now(timezone.utc).isoformat(),
            "warnings": ["Only cup matches published on the public entry; league cups may be absent.",
                         "An absent fixture does not establish elimination or qualification.",
                         "A result of won/lost requires a reported winner and final match or checked gameweek.",
                         "Team names and entry IDs only; no account-holder names."]}


def h2h_matches(league_id, raw, data, entry_id=None, gameweek=None, page=1, limit=50):
    validate_h2h(league_id, entry_id, gameweek, page, limit)
    events, nxt = schedule(data)
    source = raw.get("results")
    reported_page = raw.get("page")
    if not isinstance(source, list) or (reported_page is not None and reported_page != page):
        raise ValueError("H2H match page unavailable or mismatched")
    rows, seen = [], set()
    for r in source:
        # Some upstream implementations ignore query filters. Verify locally.
        if gameweek is not None and r.get("event") != gameweek:
            continue
        if entry_id is not None and entry_id not in (r.get("entry_1_entry"), r.get("entry_2_entry")):
            continue
        m = _match(r, events, entry_id, league_id)
        if m["match_id"] in seen:
            raise ValueError("Duplicate H2H match")
        seen.add(m["match_id"])
        rows.append(m)
    rows.sort(key=lambda r: (r["gameweek"], r["match_id"]))
    return {"league_id": league_id, "entry_id": entry_id, "gameweek": gameweek,
            "next_gameweek": nxt, "page": page, "has_next": _bool(raw.get("has_next")),
            "data_status": "available", "page_row_count": len(source),
            "matched_row_count": len(rows), "truncated": len(rows) > limit,
            "matches": rows[:limit], "analyzed_at_utc": datetime.now(timezone.utc).isoformat(),
            "warnings": ["One public H2H page; filters are checked locally. Use has_next to continue.",
                         "An empty page does not prove there are no matches on other pages.",
                         "The provider may restrict H2H endpoints; no authentication or bypass attempted.",
                         "Missing opponent IDs may represent placeholders; no opponent is invented."]}
