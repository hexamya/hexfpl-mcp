"""Bounded read-only workflows: resolve first, then retrieve evidence."""
from datetime import datetime, timezone
from .analytics import cards, search
from .entities import club_candidates, normalized, player_alias_match
from .fixtures import fixture_list, analyze_fixtures, chronological_fixture_list, validate_range
from .performance import analyze, timestamp
from .captain import next_event


def metadata(data):
    first = next((e for e in data.get("events", []) if e.get("id") == 1), {})
    dt = timestamp(first.get("deadline_time"))
    year = (dt.year if dt.month >= 7 else dt.year - 1) if dt else None
    return {"season": f"{year}/{(year+1)%100:02d}" if year is not None else None,
            "source": "FPL public bootstrap-static and fixtures",
            "retrieved_at_utc": datetime.now(timezone.utc).isoformat(),
            "time_note": "Workflow assembly time, not upstream publication time; public cache TTL 120 seconds."}


def club_card(t):
    return {"id": t["id"], "name": t["name"], "short_name": t["short_name"]}


def club_catalog(data):
    return [club_card(t) for t in sorted(data["teams"], key=lambda t: t["name"])]


def validate_entity_query(query):
    if not isinstance(query, str) or not normalized(query) or len(query) > 160:
        raise ValueError("Supply a searchable entity name of at most 160 characters")


def resolve(data, query, kind):
    validate_entity_query(query)
    if kind not in ("club", "player"):
        raise ValueError("Unknown entity kind")
    match_type = "none"
    if kind == "club":
        ids = club_candidates(data["teams"], query)
        matches = [t for t in club_catalog(data) if t["id"] in ids]
        players = []
        match_type = "catalog_or_alias" if matches else "none"
    else:
        matches = []
        catalog = cards(data)
        q = normalized(query)
        raw = query.strip()
        if q.isdecimal():
            players = [p for p in catalog if raw.isascii() and raw.isdecimal()
                       and raw == str(p["id"])]
            match_type = "id" if players else "none"
        else:
            exact = [p for p in catalog if q in {normalized(p["name"]), normalized(p["full_name"])}]
            aliases = [p for p in catalog if player_alias_match(q, p)]
            exact_ids, alias_ids = {p["id"] for p in exact}, {p["id"] for p in aliases}
            ids = exact_ids | alias_ids
            if ids:
                players = [p for p in catalog if p["id"] in ids]
                match_type = ("conflict" if exact_ids and alias_ids - exact_ids
                              else "exact" if exact else "alias")
            else:
                # Whole-token partial matches are suggestions only, never identity.
                tokens = q.split()
                players = [p for p in catalog if all(
                    token in normalized(p["name"] + " " + p["full_name"]).split()
                    for token in tokens)]
                match_type = "partial" if players else "none"
        by_club = {t["id"]: t["name"] for t in data["teams"]}
        players = [{"id": p["id"], "name": p["full_name"], "short_name": p["name"],
                    "club_id": p["team_id"], "club_name": by_club.get(p["team_id"]),
                    "club_short_name": str(p["team"]), "position": str(p["position"]),
                    "price_m": p["price_m"]} for p in sorted(players, key=lambda p:p["id"])]
    count = len(matches) + len(players)
    generic_club = kind == "club" and normalized(query) in {"city", "united", "سیتی", "یونایتد", "منچستر", "manchester"}
    if generic_club or count > 1:
        status = "ambiguous"
    elif count == 1:
        status = "confirmation_required" if match_type == "partial" else "resolved"
    else:
        status = "not_found"
    return {"query": query, "kind": kind, "status": status, "match_count": count,
            "match_type": match_type, "truncated": count > 20,
            "clubs": matches[:20], "players": players[:20],
            "metadata": metadata(data),
            "message": "Use the resolved ID." if status == "resolved" else "Do not substitute another entity. Ask for clarification or use a faithful canonical name."}


def validate_fixture_query(club, gameweek, mode):
    validate_entity_query(club)
    if mode not in ("next_fpl_gameweek", "next_chronological"):
        raise ValueError("Unknown fixture mode")
    if gameweek is not None:
        if mode == "next_chronological" or type(gameweek) is not int:
            raise ValueError("An explicit integer gameweek requires next_fpl_gameweek mode")
        validate_range(gameweek, 1)


def fixture_for_identity(data, fixtures, identity, gameweek=None, mode="next_fpl_gameweek", *, now=None):
    effective_mode = "specific_gameweek" if gameweek is not None else mode
    result = {"identity": identity, "gameweek": None, "fixtures": [],
              "status": identity["status"], "mode": effective_mode, "warnings": []}
    if identity["status"] != "resolved":
        return result
    club_id = identity["clubs"][0]["id"]
    names = {t["id"]: t["name"] for t in data["teams"]}
    if mode == "next_chronological":
        rows, status, warnings = chronological_fixture_list(data, fixtures, club_id, now=now)
        result["status"] = status
        result["warnings"] = warnings
        if rows and len({f["gameweek"] for f in rows}) == 1:
            result["gameweek"] = rows[0]["gameweek"]
    else:
        if gameweek is None:
            upcoming = [e for e in data.get("events", []) if e.get("is_next") is True]
            if not upcoming:
                result["status"] = "no_upcoming_gameweek"
                result["warnings"].append("Catalog has no published next FPL gameweek; season end or missing data is possible.")
                return result
            try:
                gameweek = next_event(data)["id"]
            except ValueError:
                result["status"] = "invalid_gameweek_state"
                return result
        result["gameweek"] = gameweek
        rows = fixture_list(data, fixtures, gameweek, clubs=[str(club_id)])
        result["status"] = "available" if rows else "no_assigned_fixture"
        if any(f.get("event") is None and f.get("finished") is not True
               and club_id in (f.get("team_h"), f.get("team_a")) for f in fixtures):
            result["warnings"].append("Club has unassigned fixtures; published gameweek schedule may change.")
        if not rows:
            result["warnings"].append("No published fixture assigned to this gameweek; data may be incomplete.")
    for f in rows:
        home = f["home_id"] == club_id
        opponent_id = f["away_id"] if home else f["home_id"]
        result["fixtures"].append({**f, "home_name": names.get(f["home_id"]),
            "away_name": names.get(f["away_id"]), "opponent_id": opponent_id,
            "opponent_name": names.get(opponent_id), "venue": "H" if home else "A",
            "club_fdr": f["home_fdr"] if home else f["away_fdr"]})
    return result


def next_fixture(data, fixtures, club, gameweek=None, mode="next_fpl_gameweek", *, now=None):
    validate_fixture_query(club, gameweek, mode)
    return fixture_for_identity(data, fixtures, resolve(data, club, "club"),
                                gameweek, mode, now=now)


def replacement(client, data, outgoing, candidates=None, clubs=None, max_price=None, n=5, horizon=5, limit=4):
    if not 1 <= limit <= 5 or not 1 <= n <= 10 or not 1 <= horizon <= 5:
        raise ValueError("limit 1–5, recent gameweeks 1–10, horizon 1–5")
    if candidates is not None and not 1 <= len(candidates) <= 5:
        raise ValueError("Supply 1–5 explicit candidate names")
    identity = resolve(data, outgoing, "player")
    result = {"identity": identity, "candidate_resolutions": [], "outgoing": None,
              "candidates": [], "gameweeks": [], "status": identity["status"], "warnings": [
              "Observed recent performance is not a prediction. Medical availability is not starting certainty.",
              "Price cap is list price, not squad affordability. Bank, sale price, club quota, free transfers and hits are not validated.",
              "No private forecast embedded; retrieve get_hexfpl_predictions for these IDs when available. Consider holding."]}
    if identity["status"] != "resolved":
        return result
    pid = identity["players"][0]["id"]
    catalog = {p["id"]: p for p in cards(data)}
    current = catalog[pid]
    # Explicit targets are never silently replaced or dropped.
    allowed = search(data, position=current["position"], clubs=clubs, max_price=max_price,
                     limit=50, sort_by="points")
    # Use exact filters for explicit targets instead of truncating by season points.
    if candidates is not None:
        identities = [resolve(data, name, "player") for name in candidates]
        result["candidate_resolutions"] = identities
        if any(x["status"] != "resolved" for x in identities):
            result["status"] = "candidate_unresolved"
            return result
        ids = [x["players"][0]["id"] for x in identities]
        if len(set(ids)) != len(ids) or pid in ids:
            raise ValueError("Candidates must be distinct and different from outgoing player")
        permitted_clubs = None if clubs is None else set().union(*(club_candidates(data["teams"], c) for c in clubs))
        if any(catalog[i]["position"] != current["position"] or
               (max_price is not None and catalog[i]["price_m"] > max_price) or
               (permitted_clubs is not None and catalog[i]["team_id"] not in permitted_clubs) for i in ids):
            result["status"] = "candidate_filter_mismatch"
            return result
    else:
        ids = [p["id"] for p in allowed if p["id"] != pid][:limit]
        result["warnings"].append("Automatic shortlist is bounded and ranked by season points, not an optimal transfer ranking.")
    fixtures = client.fixtures()
    gw = next_event(data)["id"]
    horizon = min(horizon, 39-gw)
    selected = [pid, *ids]
    schedule = analyze_fixtures(data, fixtures, gw, horizon,
                                [str(i) for i in sorted({catalog[i]["team_id"] for i in selected})])
    by_club = {r["club_id"]: r for r in schedule["clubs"]}
    names = {t["id"]: t["name"] for t in data["teams"]}
    result["gameweeks"] = schedule["gameweeks"]
    result["warnings"].extend(schedule["warnings"])
    def evidence(i):
        p = catalog[i]
        try:
            history = client.player(i).get("history")
            if not isinstance(history, list):
                raise ValueError("Missing history")
            recent = analyze(history, fixtures, data["events"], p["team_id"], "gameweeks", n)
            status = "available" if recent["summary"]["fixture_rows"] else "no_usable_history"
        except (ValueError, RuntimeError):
            recent = None
            status = "unavailable"
        return {"player": p, "club_name": names.get(p["team_id"]),
                "recent": recent, "recent_status": status, "schedule": by_club[p["team_id"]]}
    result["outgoing"] = evidence(pid)
    result["candidates"] = [evidence(i) for i in ids]
    result["status"] = "available" if ids else "no_candidates"
    return result
