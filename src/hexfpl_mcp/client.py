"""Read-only public FPL transport with a bounded process-local cache."""
import time
import json
from collections import OrderedDict
from threading import Condition, RLock, BoundedSemaphore
from http.cookiejar import CookieJar, DefaultCookiePolicy

from .request_budget import remaining, count

import httpx

from .manager import validate_entry, validate_gameweek
from .advanced import sanitize_memberships, sanitize_standings, validate_league
from .matchups import sanitize_cup, sanitize_match_rows, sanitize_h2h, validate_h2h


MAX_RESPONSE_BYTES = 8 * 1024 * 1024
MAX_CACHE_BYTES = 32 * 1024 * 1024
MAX_CACHE_ENTRIES = 256


class RejectCookies(DefaultCookiePolicy):
    def set_ok(self, cookie, request):
        return False

    def return_ok(self, cookie, request):
        return False


class FPLClient:
    """Unofficial public endpoints; never authenticate or follow redirects."""

    def __init__(self, transport=None):
        self._http = httpx.Client(
            base_url="https://fantasy.premierleague.com/api/",
            timeout=15.0, follow_redirects=False,
            cookies=CookieJar(policy=RejectCookies()),
            limits=httpx.Limits(max_connections=4, max_keepalive_connections=4),
            headers={"Accept": "application/json", "User-Agent": "HexFPL-MCP/0.2"},
            transport=transport,
        )
        # Store sanitized serialized JSON, not expanded Python object graphs.
        self._cache = OrderedDict()
        self._cache_bytes = 0
        self._lock = RLock()
        self._condition = Condition(self._lock)
        self._inflight = set()
        self._slots = BoundedSemaphore(4)

    def _get(self, path: str, ttl: int, expected=dict, profile=False, league=False, h2h=False):
        # Coalesce concurrent misses for the same key; unrelated keys do not
        # wait on network I/O under the cache lock.
        wait_deadline = time.monotonic() + remaining(15)
        with self._condition:
            while True:
                cached = self._cache.get(path)
                if cached and cached[0] > time.monotonic():
                    self._cache.move_to_end(path)
                    count("cache_hits")
                    payload = cached[1]
                    break
                if cached:
                    self._evict(path)
                if path not in self._inflight:
                    self._inflight.add(path)
                    payload = None
                    break
                delay = min(remaining(15), wait_deadline-time.monotonic())
                if delay <= 0:
                    raise RuntimeError("FPL request already in progress; wait budget exhausted.")
                self._condition.wait(timeout=delay)
        if payload is not None:
            # Decoding outside the lock yields independent caller-owned objects.
            return json.loads(payload)
        try:
            if not self._slots.acquire(timeout=remaining(10)):
                raise RuntimeError("FPL upstream concurrency limit reached.")
            try:
                count("upstream")
                data = self._fetch(path, expected)
            finally:
                self._slots.release()
            data = self._sanitize(data, profile, league, h2h)
            payload = json.dumps(data, ensure_ascii=True, separators=(",", ":")).encode("ascii")
            with self._condition:
                self._store(path, ttl, payload)
            return data
        except Exception:
            count("upstream_errors")
            raise
        finally:
            with self._condition:
                self._inflight.discard(path)
                self._condition.notify_all()

    def _evict(self, path):
        _, payload = self._cache.pop(path)
        self._cache_bytes -= len(payload)

    def _store(self, path, ttl, payload):
        """Called under the cache lock; evict expired entries and then LRU."""
        now = time.monotonic()
        for key in list(self._cache):
            if self._cache[key][0] <= now:
                self._evict(key)
        if path in self._cache:
            self._evict(path)
        if len(payload) > MAX_CACHE_BYTES:
            return
        while self._cache and (self._cache_bytes + len(payload) > MAX_CACHE_BYTES
                               or len(self._cache) >= MAX_CACHE_ENTRIES):
            self._evict(next(iter(self._cache)))
        self._cache[path] = (now + ttl, payload)
        self._cache_bytes += len(payload)

    def _fetch(self, path, expected):
        # Bound decoded bytes and check elapsed budget between chunks.
        # Socket timeouts are per I/O phase, not a hard wall-clock guarantee.
        deadline = time.monotonic()+remaining(15)
        try:
            with self._http.stream("GET", path, timeout=httpx.Timeout(remaining(8))) as response:
                response.raise_for_status()
                body = bytearray()
                for chunk in response.iter_bytes():
                    remaining(15)
                    if time.monotonic() >= deadline:
                        raise RuntimeError("FPL response exceeded request budget.")
                    body.extend(chunk)
                    if len(body) > MAX_RESPONSE_BYTES:
                        raise ValueError("Response too large")
                data = json.loads(body)
                if not isinstance(data, expected):
                    raise ValueError("Unexpected response type")
                return data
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
        except (ValueError, UnicodeError, RecursionError):
            raise RuntimeError("FPL returned an invalid, oversized or unexpected JSON response.") from None

    @staticmethod
    def _sanitize(data, profile, league, h2h):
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
        return data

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
            self._cache_bytes = 0
            self._http.close()
