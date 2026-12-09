"""Season snapshot discovery and transparent, deterministic ranking."""
from typing import Literal
import unicodedata

from .performance import number

Position = Literal["GKP", "DEF", "MID", "FWD"]
SortMetric = Literal[
    "name", "points", "form", "price_m", "ownership_pct", "minutes",
    "starts", "goals", "assists", "xg", "xa", "xgi", "xgc",
    "clean_sheets", "defensive_contributions", "bonus", "bps", "ict",
    "points_per_90", "xg_per_90", "xa_per_90", "xgi_per_90",
    "points_per_million", "transfers_in_event", "transfers_out_event",
    "net_transfers_event",
]
SortOrder = Literal["asc", "desc"]

SORT_METRICS = set(SortMetric.__args__)


def normalized(value):
    decomposed = unicodedata.normalize("NFKD", str(value or "").casefold())
    return " ".join("".join(c if c.isalnum() else " " for c in decomposed
                            if not unicodedata.combining(c)).split())


def ratio(value, denominator, multiplier=1):
    value, denominator = number(value), number(denominator)
    if value is None or denominator is None or denominator <= 0:
        return None
    return round(value / denominator * multiplier, 6)


def player_card(p, teams, positions):
    xg, xa = number(p.get("expected_goals")), number(p.get("expected_assists"))
    xgi = round(xg + xa, 6) if xg is not None and xa is not None else None
    incoming = number(p.get("transfers_in_event"))
    outgoing = number(p.get("transfers_out_event"))
    minutes = p.get("minutes")
    price = p["now_cost"] / 10
    return {
        "id": p["id"], "name": p["web_name"],
        "full_name": " ".join(filter(None, (p.get("first_name"), p.get("second_name")))),
        "team": teams.get(p["team"], p["team"]), "team_id": p["team"],
        "position": positions.get(p["element_type"], p["element_type"]),
        "price_m": price, "points": p.get("total_points"), "form": p.get("form"),
        "ownership_pct": p.get("selected_by_percent"), "minutes": minutes,
        "status": p.get("status"), "news": p.get("news"),
        "chance_of_playing_next_round": p.get("chance_of_playing_next_round"),
        "xg": p.get("expected_goals"), "xa": p.get("expected_assists"), "xgi": xgi,
        "xgc": p.get("expected_goals_conceded"),
        "starts": p.get("starts"), "goals": p.get("goals_scored"),
        "assists": p.get("assists"), "clean_sheets": p.get("clean_sheets"),
        "defensive_contributions": p.get("defensive_contribution"),
        "bonus": p.get("bonus"), "bps": p.get("bps"), "ict": p.get("ict_index"),
        "transfers_in_event": p.get("transfers_in_event"),
        "transfers_out_event": p.get("transfers_out_event"),
        "net_transfers_event": incoming - outgoing if incoming is not None and outgoing is not None else None,
        "points_per_90": ratio(p.get("total_points"), minutes, 90),
        "xg_per_90": ratio(xg, minutes, 90), "xa_per_90": ratio(xa, minutes, 90),
        "xgi_per_90": ratio(xgi, minutes, 90),
        "points_per_million": ratio(p.get("total_points"), price),
    }


def cards(data):
    teams = {t["id"]: t["short_name"] for t in data["teams"]}
    positions = {p["id"]: p["singular_name_short"] for p in data["element_types"]}
    return [player_card(p, teams, positions) for p in data["elements"]]


def validate_filters(limit, position, min_price, max_price, min_ownership,
                     max_ownership, min_minutes, sort_by, order):
    if not 1 <= limit <= 50:
        raise ValueError("limit must be between 1 and 50")
    if position is not None and position not in ("GKP", "DEF", "MID", "FWD"):
        raise ValueError("Unknown position")
    for label, value, low, high in (
        ("min_price", min_price, 0, None), ("max_price", max_price, 0, None),
        ("min_ownership", min_ownership, 0, 100), ("max_ownership", max_ownership, 0, 100),
        ("min_minutes", min_minutes, 0, None),
    ):
        if value is not None and (number(value) is None or value < low or (high is not None and value > high)):
            raise ValueError(f"Invalid {label}")
    if min_price is not None and max_price is not None and min_price > max_price:
        raise ValueError("min_price exceeds max_price")
    if min_ownership is not None and max_ownership is not None and min_ownership > max_ownership:
        raise ValueError("min_ownership exceeds max_ownership")
    if sort_by is not None and sort_by not in SORT_METRICS:
        raise ValueError("Unknown sort metric")
    if order not in ("asc", "desc"):
        raise ValueError("Unknown sort order")


def _in_range(value, minimum, maximum):
    if minimum is None and maximum is None:
        return True
    parsed = number(value)
    return parsed is not None and (minimum is None or parsed >= minimum) and (maximum is None or parsed <= maximum)


def _club_ids(data, clubs):
    if clubs is None:
        return None
    if not clubs or len(clubs) > 20:
        raise ValueError("clubs must contain 1–20 club IDs or names")
    result = set()
    for club in clubs:
        q = normalized(club)
        matches = {t["id"] for t in data["teams"]
                   if q and q in {normalized(t["id"]), normalized(t.get("short_name")), normalized(t.get("name"))}}
        if len(matches) != 1:
            raise ValueError(f"Unknown or ambiguous club: {club}")
        result.update(matches)
    return result


def search(data, query="", limit=10, *, position=None, clubs=None,
           min_price=None, max_price=None, min_ownership=None, max_ownership=None,
           min_minutes=None, available_only=False, sort_by=None, order="desc"):
    """One bootstrap snapshot; no player-history requests."""
    validate_filters(limit, position, min_price, max_price, min_ownership,
                     max_ownership, min_minutes, sort_by, order)
    club_ids = _club_ids(data, clubs)
    q = normalized(query)
    if query.strip() and not q:
        raise ValueError("Query contains no searchable characters")
    results = []
    for p in cards(data):
        names = normalized(p["name"] + " " + p["full_name"])
        if q and not all(token in names for token in q.split()):
            continue
        if position is not None and p["position"] != position:
            continue
        if club_ids is not None and p["team_id"] not in club_ids:
            continue
        if available_only and p["status"] != "a":
            continue
        if not _in_range(p["price_m"], min_price, max_price):
            continue
        if not _in_range(p["ownership_pct"], min_ownership, max_ownership):
            continue
        if not _in_range(p["minutes"], min_minutes, None):
            continue
        results.append(p)
    if sort_by is None:
        if q:
            # Preserve name-search behavior; exact names before partial matches.
            results.sort(key=lambda p: (
                q not in (normalized(p["name"]), normalized(p["full_name"])), p["id"]))
        else:
            sort_by = "points"
    if sort_by == "name":
        results.sort(key=lambda p: p["id"])
        results.sort(key=lambda p: normalized(p["name"]), reverse=order == "desc")
    elif sort_by is not None:
        results = [p for p in results if number(p.get(sort_by)) is not None]
        # Stable ties by player ID; nulls never become zero or a ranking.
        results.sort(key=lambda p: p["id"])
        results.sort(key=lambda p: number(p[sort_by]), reverse=order == "desc")
    return results[:limit]


def differentials(data, max_ownership=10.0, max_price=15.0, min_minutes=270,
                  limit=10, *, position=None, clubs=None, sort_by="form", order="desc"):
    """Available low-owned players, ranked by a declared season/snapshot metric."""
    return search(data, limit=limit, position=position, clubs=clubs,
                  max_price=max_price, max_ownership=max_ownership,
                  min_minutes=min_minutes, available_only=True, sort_by=sort_by, order=order)
