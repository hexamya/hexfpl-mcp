from mcp.server.fastmcp import FastMCP
from .client import FPLClient
from .analytics import cards, search, differentials

mcp = FastMCP("HexFPL")
client = FPLClient()


@mcp.tool()
def search_players(query: str, limit: int = 10) -> list[dict]:
    """Search current-season players by first, last or display name."""
    return search(client.bootstrap(), query, limit)


@mcp.tool()
def get_gameweek() -> dict:
    """Return current and next gameweek with UTC deadlines as reported by FPL."""
    events = client.bootstrap()["events"]
    fields = ("id", "name", "deadline_time", "finished", "average_entry_score")
    def select(flag):
        event = next((e for e in events if e.get(flag)), None)
        return {k: event.get(k) for k in fields} if event else None
    return {"current": select("is_current"), "next": select("is_next")}


@mcp.tool()
def get_player_stats(player_id: int) -> dict:
    """Return player summary and current-season gameweek history."""
    player = next((p for p in cards(client.bootstrap()) if p["id"] == player_id), None)
    if player is None:
        raise ValueError("Unknown current-season player ID")
    history = client.player(player_id).get("history", [])
    fields = ("round", "opponent_team", "was_home", "minutes", "total_points", "goals_scored", "assists", "expected_goals", "expected_assists")
    return {"player": player, "history": [{k: h.get(k) for k in fields} for h in history]}


@mcp.tool()
def get_fixtures(gameweek: int) -> list[dict]:
    """Return fixtures and FPL difficulty ratings for a gameweek."""
    if not 1 <= gameweek <= 38:
        raise ValueError("gameweek must be between 1 and 38")
    teams = {t["id"]: t["short_name"] for t in client.bootstrap()["teams"]}
    return [{"id": f["id"], "home": teams.get(f["team_h"]), "away": teams.get(f["team_a"]),
             "kickoff_utc": f.get("kickoff_time"), "home_fdr": f.get("team_h_difficulty"),
             "away_fdr": f.get("team_a_difficulty"), "finished": f.get("finished")}
            for f in client.fixtures() if f.get("event") == gameweek]


@mcp.tool()
def get_live_points(gameweek: int, player_ids: list[int]) -> list[dict]:
    """Return provisional FPL gameweek points for up to 50 player IDs."""
    if not 1 <= len(player_ids) <= 50 or any(i < 1 for i in player_ids):
        raise ValueError("Supply 1–50 positive player IDs")
    wanted = set(player_ids)
    return [{"id": p["id"], "points": p["stats"].get("total_points"),
             "minutes": p["stats"].get("minutes"), "bonus": p["stats"].get("bonus")}
            for p in client.live(gameweek)["elements"] if p["id"] in wanted]


@mcp.tool()
def find_differentials(max_ownership: float = 10.0, max_price: float = 15.0, min_minutes: int = 270, limit: int = 10) -> list[dict]:
    """Filter available low-ownership players and sort by FPL form, not predicted points."""
    return differentials(client.bootstrap(), max_ownership, max_price, min_minutes, limit)


def main():
    try:
        mcp.run(transport="stdio")
    finally:
        client.close()


if __name__ == "__main__":
    main()
