import time
from copy import deepcopy
from threading import RLock

import httpx

from .manager import validate_entry, validate_gameweek


class FPLClient:
    """Bounded, read-only client for the undocumented public FPL API."""

    def __init__(self, transport=None):
        self._http = httpx.Client(
            base_url="https://fantasy.premierleague.com/api/",
            timeout=15.0,
            headers={"Accept": "application/json", "User-Agent": "HexFPL-MCP/0.1"},
            transport=transport,
        )
        self._cache = {}
        self._lock = RLock()

    def _get(self, path: str, ttl: int):
        with self._lock:
            now = time.monotonic()
            cached = self._cache.get(path)
            if cached and cached[0] > now:
                return deepcopy(cached[1])
            response = self._http.get(path)
            response.raise_for_status()
            data = response.json()
            if len(self._cache) >= 256:
                self._cache.pop(next(iter(self._cache)))
            self._cache[path] = (time.monotonic() + ttl, data)
            return deepcopy(data)

    def bootstrap(self):
        return self._get("bootstrap-static/", 120)

    def fixtures(self):
        return self._get("fixtures/", 120)

    def player(self, player_id: int):
        if player_id < 1:
            raise ValueError("player_id must be positive")
        return self._get(f"element-summary/{player_id}/", 120)

    def live(self, gameweek: int):
        if not 1 <= gameweek <= 38:
            raise ValueError("gameweek must be between 1 and 38")
        return self._get(f"event/{gameweek}/live/", 30)

    def _entry_get(self, path):
        try:
            return self._get(path, 120)
        except httpx.HTTPStatusError as exc:
            code = exc.response.status_code
            if code in (401, 403):
                raise ValueError("Public entry data is not accessible; no authentication attempted.") from None
            if code == 404:
                raise ValueError("Entry or gameweek snapshot not found or not yet public.") from None
            if code == 429:
                raise RuntimeError("FPL rate limit reached; try again later.") from None
            raise RuntimeError(f"FPL entry request failed (HTTP {code}).") from None
        except httpx.RequestError:
            raise RuntimeError("FPL entry request failed due to a network error.") from None

    def entry(self, entry_id: int):
        validate_entry(entry_id)
        return self._entry_get(f"entry/{entry_id}/")

    def entry_picks(self, entry_id: int, gameweek: int):
        validate_entry(entry_id)
        validate_gameweek(gameweek)
        return self._entry_get(f"entry/{entry_id}/event/{gameweek}/picks/")

    def entry_history(self, entry_id: int):
        validate_entry(entry_id)
        return self._entry_get(f"entry/{entry_id}/history/")

    def entry_transfers(self, entry_id: int):
        validate_entry(entry_id)
        return self._entry_get(f"entry/{entry_id}/transfers/")

    def close(self):
        self._http.close()
