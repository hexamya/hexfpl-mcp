def player_card(p, teams, positions):
    return {
        "id": p["id"], "name": p["web_name"],
        "team": teams.get(p["team"], p["team"]),
        "position": positions.get(p["element_type"], p["element_type"]),
        "price_m": p["now_cost"] / 10,
        "points": p.get("total_points"), "form": p.get("form"),
        "ownership_pct": p.get("selected_by_percent"),
        "minutes": p.get("minutes"), "status": p.get("status"),
        "news": p.get("news"), "xg": p.get("expected_goals"),
        "xa": p.get("expected_assists"),
    }


def cards(data):
    teams = {t["id"]: t["short_name"] for t in data["teams"]}
    positions = {p["id"]: p["singular_name_short"] for p in data["element_types"]}
    return [player_card(p, teams, positions) for p in data["elements"]]


def search(data, query, limit=10):
    q = query.strip().casefold()
    if not q or not 1 <= limit <= 50:
        raise ValueError("Supply a query and limit between 1 and 50")
    matching = {p["id"] for p in data["elements"] if q in " ".join(
        str(p.get(k, "")) for k in ("first_name", "second_name", "web_name")
    ).casefold()}
    return [p for p in cards(data) if p["id"] in matching][:limit]


def differentials(data, max_ownership=10.0, max_price=15.0, min_minutes=270, limit=10):
    if not 0 <= max_ownership <= 100 or max_price <= 0 or min_minutes < 0 or not 1 <= limit <= 50:
        raise ValueError("Invalid filter or limit")
    results = [p for p in cards(data) if p["status"] == "a" and
               p["ownership_pct"] is not None and float(p["ownership_pct"]) <= max_ownership and
               p["price_m"] <= max_price and (p["minutes"] or 0) >= min_minutes]
    return sorted(results, key=lambda p: (float(p["form"] or 0), p["points"] or 0), reverse=True)[:limit]
