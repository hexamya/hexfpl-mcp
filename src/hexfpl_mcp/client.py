"""Read-only public FPL transport with a bounded process-local cache."""
import time
from copy import deepcopy
from threading import RLock

import httpx

from .manager import validate_entry, validate_gameweek
from .advanced import sanitize_memberships, sanitize_standings, validate_league
from .matchups import sanitize_cup, sanitize_match_rows, sanitize_h2h, validate_h2h


class FPLClient:
    """Unofficial public endpoints; never authenticate or follow redirects."""

    def __init__(self, transport=None):
        self._http = httpx.Client(
            base_url="https://fantasy.premierleague.com/api/",
            timeout=15.0, follow_redirects=False,
            headers={"Accept": "application/json", "User-Agent": "HexFPL-MCP/0.2"},
            transport=transport,
        )
        self._cache = {}
        self._lock = RLock()

    def _get(self, path: str, ttl: int, expected=dict, profile=False, league=False, h2h=False):
        with self._lock:
            now = time.monotonic()
            cached = self._cache.get(path)
            if cached and cached[0] > now:
                return deepcopy(cached[1])
            try:
                self._http.cookies.clear()
                response = self._http.get(path)
                response.raise_for_status()
                data = response.json()
                if not isinstance(data, expected):
                    raise ValueError("Unexpected response type")
            except httpx.HTTPStatusError as exc:
                code = exc.response.status_code
                if code in (401, 403):
                    raise ValueError("FPL public data is not accessible; no authentication attempted.") from None
                if code == 404:
                    raise ValueError("FPL data not found or not yet public.") from None
                if code == 429:
                    raise RuntimeError("FPL rate limit reached; try again later.") from None
                raise RuntimeError(f"FPL request failed (HTTP {code}).") from None
            except httpx.RequestError:
                raise RuntimeError("FPL request failed due to a network error.") from None
            except (ValueError, UnicodeError):
                raise RuntimeError("FPL returned an invalid or unexpected JSON response.") from None
            finally:
                self._http.cookies.clear()
            if profile:
                # Drop account-holder identity fields before caching public profiles.
                fields = ("id", "name", "summary_overall_points", "summary_overall_rank",
                          "summary_event_points", "summary_event_rank", "current_event",
                          "started_event", "last_deadline_bank", "last_deadline_value",
                          "last_deadline_total_transfers")
                raw_leagues = data.get('leagues')
                memberships = sanitize_memberships(raw_leagues)
                if memberships is not None:
                    memberships['cup'] = sanitize_cup(raw_leagues.get('cup'))
                    memberships['cup_matches'] = sanitize_match_rows(raw_leagues.get('cup_matches'))
                data = {key: data[key] for key in fields if key in data}
                if memberships is not None:
                    data['leagues'] = memberships
            if league:
                data = sanitize_standings(data)
            if h2h:
                data = sanitize_h2h(data)
            if len(self._cache) >= 256:
                self._cache.pop(next(iter(self._cache)))
            self._cache[path] = (time.monotonic() + ttl, data)
            return deepcopy(data)

    def bootstrap(self):
        return self._get("bootstrap-static/", 120)

    def fixtures(self):
        return self._get("fixtures/", 120, expected=list)

    def player(self, player_id: int):
        validate_entry(player_id)
        return self._get(f"element-summary/{player_id}/", 120)

    def live(self, gameweek: int):
        validate_gameweek(gameweek)
        return self._get(f"event/{gameweek}/live/", 30)

    def entry(self, entry_id: int):
        validate_entry(entry_id)
        return self._get(f"entry/{entry_id}/", 120, profile=True)

    def entry_picks(self, entry_id: int, gameweek: int):
        validate_entry(entry_id)
        validate_gameweek(gameweek)
        return self._get(f"entry/{entry_id}/event/{gameweek}/picks/", 120)

    def entry_history(self, entry_id: int):
        validate_entry(entry_id)
        return self._get(f"entry/{entry_id}/history/", 120)

    def entry_transfers(self, entry_id: int):
        validate_entry(entry_id)
        return self._get(f"entry/{entry_id}/transfers/", 120, expected=list)

    def league(self, league_id, kind="classic", page=1, phase=1):
        validate_league(league_id, kind, page, phase)
        path = f"leagues-{kind}/{league_id}/standings/?page_new_entries={page}&page_standings={page}"
        if kind == "classic":
            path += f"&phase={phase}"
        return self._get(path, 120, league=True)

    def h2h_matches(self, league_id, entry_id=None, gameweek=None, page=1):
        validate_h2h(league_id, entry_id, gameweek, page)
        path = f"leagues-h2h-matches/league/{league_id}/?page={page}"
        if entry_id is not None:
            path += f"&entry={entry_id}"
        if gameweek is not None:
            path += f"&event={gameweek}"
        return self._get(path, 60, h2h=True)

    def close(self):
        with self._lock:
            self._cache.clear()
            self._http.close()
