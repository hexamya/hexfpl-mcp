"""Bounded read-only workflows: resolve first, then retrieve evidence."""
from datetime import datetime, timezone
from .analytics import cards, _club_ids, validate_filters
from .entities import club_candidates, normalized, player_alias_match
from .fixtures import fixture_list, analyze_fixtures, chronological_fixture_list, validate_range
from .performance import analyze, timestamp, number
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


def validate_replacement_inputs(outgoing, candidates, clubs, max_price, n, horizon, limit,
                                bank_m=None, selling_price_m=None, hit_points=None):
    validate_entity_query(outgoing)
    for value, maximum in ((limit, 5), (n, 10), (horizon, 5)):
        if type(value) is not int or not 1 <= value <= maximum:
            raise ValueError("limit 1–5, recent gameweeks 1–10, horizon 1–5")
    for names, maximum in ((candidates, 5), (clubs, 20)):
        if names is not None:
            if not isinstance(names, list) or not 1 <= len(names) <= maximum:
                raise ValueError("Supply a bounded list of entity names")
            for name in names:
                validate_entity_query(name)
    validate_filters(1, None, None, max_price, None, None, None, None, "desc")
    for value in (bank_m, selling_price_m):
        if value is not None and (number(value) is None or value < 0 or value > 1000):
            raise ValueError("Invalid budget or selling price")
    if hit_points is not None and (type(hit_points) is not int or not 0 <= hit_points <= 100 or hit_points % 4):
        raise ValueError("hit_points must be an explicit nonnegative multiple of four")


def _shortlist(pool, schedules, totals, limit):
    """Diversify discovery signals without claiming a transfer ranking."""
    def ranked(metric, reverse=True):
        known = [(metric(p), p["id"]) for p in pool]
        return [i for v, i in sorted(
            ((v, i) for v, i in known if v is not None),
            key=lambda row: ((-row[0] if reverse else row[0]), row[1]))]

    lanes = {
        "private_xp": ranked(lambda p: totals.get(p["id"])),
        "published_form": ranked(lambda p: number(p["form"])),
        "fixture_count": ranked(lambda p: schedules[p["team_id"]]["fixture_count"]),
        "fixture_fdr": ranked(lambda p: schedules[p["team_id"]]["average_fdr"], False),
        "season_minutes": ranked(lambda p: number(p["minutes"])),
        "season_points": ranked(lambda p: number(p["points"])),
    }
    # For default limit=4: forecast, form, fixture opportunity, minutes.
    # Fixture count only leads if clubs actually differ in number of matches.
    counts = {schedules[p["team_id"]]["fixture_count"] for p in pool}
    fixture_lane = "fixture_count" if len(counts) > 1 else "fixture_fdr"
    order = ["private_xp", "published_form", fixture_lane, "season_minutes",
             "fixture_fdr" if fixture_lane == "fixture_count" else "fixture_count", "season_points"]
    selected, reasons = [], {}
    for depth in range(limit):
        for lane in order:
            for i in lanes[lane]:
                if i not in selected:
                    selected.append(i)
                    reasons[i] = lane
                    break
            if len(selected) >= limit:
                return selected, reasons
        if len(selected) == len(pool):
            break
    for p in sorted(pool, key=lambda p: p["id"]):
        if p["id"] not in selected and len(selected) < limit:
            selected.append(p["id"])
            reasons[p["id"]] = "catalog_fallback"
    return selected, reasons


def _recent_log(history, recent, fixtures):
    included = set(recent["included_fixture_ids"])
    by_fixture = {f["id"]: f for f in fixtures}
    rows = []
    for row in history:
        fid = row.get("fixture")
        if fid not in included:
            continue
        fixture = by_fixture[fid]
        rows.append({"fixture_id": fid, "gameweek": fixture.get("event"),
                     "kickoff_utc": fixture.get("kickoff_time") or row.get("kickoff_time"),
                     "minutes": number(row.get("minutes")), "starts": number(row.get("starts")),
                     "points": number(row.get("total_points"))})
    return sorted(rows, key=lambda row: (timestamp(row["kickoff_utc"]), row["fixture_id"]))


def _fixture_inventory_complete(data, fixtures):
    """Prove full published league inventory before calling blanks complete.

    Premier League is a double round robin: exactly one home match against
    each other catalog club. Identical duplicate records do not add coverage.
    This checks inventory, not the accuracy of upstream dates or assignments.
    """
    clubs = {t["id"] for t in data["teams"]}
    if len(clubs) < 2 or len(clubs) != len(data["teams"]):
        return False
    expected = {(home, away) for home in clubs for away in clubs if home != away}
    by_id = {}
    for fixture in fixtures:
        fid = fixture.get("id")
        if type(fid) is not int:
            return False
        if fid in by_id and by_id[fid] != fixture:
            return False
        by_id[fid] = fixture
    pairs = [(f.get("team_h"), f.get("team_a")) for f in by_id.values()]
    return len(pairs) == len(expected) and set(pairs) == expected


def replacement(client, data, outgoing, candidates=None, clubs=None, max_price=None, n=5,
                horizon=5, limit=4, *, forecast_provider=None, bank_m=None,
                selling_price_m=None, hit_points=None):
    validate_replacement_inputs(outgoing, candidates, clubs, max_price, n, horizon, limit,
                                bank_m, selling_price_m, hit_points)
    identity = resolve(data, outgoing, "player")
    result = {"identity": identity, "candidate_resolutions": [], "outgoing": None,
              "candidates": [], "gameweeks": [], "status": identity["status"],
              "evidence_status": "insufficient", "forecast_status": "not_requested",
              "forecast_metadata": None, "eligible_count": None,
              "shortlist_truncated": None, "warnings": [
              "Observed recent performance is not a prediction. Medical availability is not starting certainty.",
              "Price cap is list price. Budget requires explicit bank and selling price; club quota and free transfers are not validated.",
              "Forecast gains are player-level differences, not optimized squad gains. Hit points must be supplied explicitly; consider holding."]}
    if identity["status"] != "resolved":
        return result
    pid = identity["players"][0]["id"]
    catalog = {p["id"]: p for p in cards(data)}
    current = catalog[pid]
    permitted_clubs = _club_ids(data, clubs)
    def matches(p):
        return (p["id"] != pid and p["position"] == current["position"]
                and (max_price is None or p["price_m"] <= max_price)
                and (permitted_clubs is None or p["team_id"] in permitted_clubs))

    # Explicit targets are never silently removed; list-price filters remain strict.
    if candidates is not None:
        identities = [resolve(data, name, "player") for name in candidates]
        result["candidate_resolutions"] = identities
        if any(x["status"] != "resolved" for x in identities):
            result["status"] = "candidate_unresolved"
            return result
        ids = [x["players"][0]["id"] for x in identities]
        if len(set(ids)) != len(ids) or pid in ids:
            raise ValueError("Candidates must be distinct and different from outgoing player")
        if any(not matches(catalog[i]) for i in ids):
            result["status"] = "candidate_filter_mismatch"
            return result
        pool = [catalog[i] for i in ids]
    else:
        pool = [p for p in catalog.values() if matches(p)]
        unavailable = [p for p in pool if p["status"] in ("i", "s", "u", "n")]
        pool = [p for p in pool if p not in unavailable]
        if unavailable:
            result["warnings"].append("Automatic discovery excludes players marked injured, suspended, unavailable or not in squad; explicitly name a player to inspect them.")
        if bank_m is not None and selling_price_m is not None:
            pool = [p for p in pool if p["price_m"] <= round(bank_m + selling_price_m, 6)]
        ids = []
    result["eligible_count"] = len(pool)
    try:
        gw = next_event(data)["id"]
    except ValueError:
        result["status"] = "no_unique_upcoming_gameweek"
        return result
    horizon = min(horizon, 39-gw)
    fixtures = client.fixtures()
    club_ids = {current["team_id"], *(p["team_id"] for p in pool)}
    schedule = analyze_fixtures(data, fixtures, gw, horizon, [str(i) for i in sorted(club_ids)])
    by_club = {r["club_id"]: r for r in schedule["clubs"]}
    names = {t["id"]: t["name"] for t in data["teams"]}
    weeks = schedule["gameweeks"]
    result["gameweeks"] = weeks
    result["warnings"].extend(schedule["warnings"])
    inventory_complete = _fixture_inventory_complete(data, fixtures)
    if not inventory_complete:
        result["warnings"].append("Published fixture inventory is incomplete or inconsistent; blank weeks and schedule coverage cannot be confirmed.")
    scores, totals = {}, {}
    if forecast_provider is None:
        result["forecast_status"] = "not_configured"
    else:
        try:
            snapshot = forecast_provider.fetch(data, horizon)
            # Never combine predictions and fixtures across different horizons.
            if snapshot["gameweeks"] != weeks:
                raise ValueError("Forecast horizon mismatch")
            scores = snapshot["scores"]
            totals = {i: round(sum(v), 4) for i, v in scores.items()
                      if len(v) == len(weeks) and all(x is not None for x in v)}
            result["forecast_metadata"] = {
                "source": "HexFPL private projections", "season": identity["metadata"]["season"],
                **{k: snapshot.get(k) for k in ("generated_at_utc", "fetched_at_utc", "recorded_at_utc")},
                "gameweeks": weeks}
            result["forecast_status"] = "available"
        except (ValueError, RuntimeError, KeyError, TypeError):
            result["forecast_status"] = "unavailable"
            result["warnings"].append("Private forecast unavailable or inconsistent; no public fallback applied.")
    if candidates is None:
        ids, reasons = _shortlist(pool, by_club, totals, limit)
        result["shortlist_truncated"] = len(ids) < len(pool)
        result["warnings"].append("Automatic shortlist samples multiple signals; it is bounded, not an optimal transfer ranking.")
    else:
        reasons = {i: "explicit" for i in ids}
        result["shortlist_truncated"] = False
    hold_total = totals.get(pid)
    def evidence(i):
        p = catalog[i]
        match_log = []
        try:
            history = client.player(i).get("history")
            if not isinstance(history, list):
                raise ValueError("Missing history")
            recent = analyze(history, fixtures, data["events"], p["team_id"], "gameweeks", n)
            status = "available" if recent["summary"]["fixture_rows"] else "no_usable_history"
            if status == "available":
                match_log = _recent_log(history, recent, fixtures)
                if (recent["available_units"] < n or recent["unmatched_current_club_fixture_ids"]
                    or any(row["minutes"] is None or row["starts"] is None for row in match_log)
                    or recent["warnings"]):
                    status = "partial"
        except (ValueError, RuntimeError, KeyError, TypeError, AttributeError):
            recent = None
            status = "unavailable"
        total = totals.get(i)
        values = scores.get(i, [None] * len(weeks))
        gross = round(total-hold_total, 4) if total is not None and hold_total is not None else None
        affordable = (p["price_m"] <= round(bank_m+selling_price_m, 6)
                      if bank_m is not None and selling_price_m is not None and i != pid else None)
        return {"player": p, "club_name": names.get(p["team_id"]),
                "recent": recent, "recent_status": status, "recent_match_log": match_log,
                "schedule": by_club[p["team_id"]], "shortlist_reason": reasons.get(i, "hold"),
                "forecast": {"expected_points": values, "total_expected_points": total,
                             "gross_gain_vs_hold": gross if i != pid else None,
                             "net_gain_after_hit": round(gross-hit_points, 4)
                             if i != pid and gross is not None and hit_points is not None else None},
                "affordable_with_supplied_bank": affordable}
    result["outgoing"] = evidence(pid)
    result["candidates"] = [evidence(i) for i in ids]
    selected = [result["outgoing"], *result["candidates"]]
    result["status"] = "available" if ids else "no_candidates"
    if result["forecast_status"] == "available" and any(x["forecast"]["total_expected_points"] is None for x in selected):
        result["forecast_status"] = "partial"
    if ids:
        result["evidence_status"] = ("complete" if result["forecast_status"] == "available"
                                     and inventory_complete
                                     and all(x["recent_status"] == "available" for x in selected)
                                     and all(not x["schedule"]["unassigned_fixtures"] and
                                             x["schedule"]["rated_fixture_count"] == x["schedule"]["fixture_count"]
                                             for x in selected)
                                     else "partial" if any(x["recent_status"] in ("available", "partial")
                                                           or x["forecast"]["total_expected_points"] is not None
                                                           for x in selected)
                                     else "insufficient")
    return result
