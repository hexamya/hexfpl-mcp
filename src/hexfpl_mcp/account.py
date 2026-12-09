"""Opt-in, single-user account context from manually supplied local data.

No FPL login, tokens, remote requests, writes, or implicit account ownership.
A future authorized account provider can implement the same snapshot interface.
"""
import json
import os
from pathlib import Path
from typing import Protocol
from datetime import datetime, timezone

from .performance import timestamp

MAX_BYTES = 64 * 1024
CONFIG = "HEXFPL_ACCOUNT_SNAPSHOT"


class AccountUnavailable(ValueError):
    pass


class AccountProvider(Protocol):
    def snapshot(self) -> dict: ...


def _object(value, allowed, required=()):
    if not isinstance(value, dict) or set(value) - set(allowed) or not set(required) <= set(value):
        raise ValueError("Unexpected or missing snapshot fields")
    return value


def _int(value, minimum=0, maximum=None, optional=False):
    if optional and value is None:
        return None
    if type(value) is not int or value < minimum or (maximum is not None and value > maximum):
        raise ValueError("Invalid integer snapshot field")
    return value


def _flag(value):
    if type(value) is not bool:
        raise ValueError("Expected boolean snapshot field")
    return value


def _text(value, length=80):
    if not isinstance(value, str) or not value.strip() or len(value) > length:
        raise ValueError("Invalid snapshot text field")
    return value


def _money(value):
    return None if value is None else value / 10


def normalize_snapshot(raw, *, now=None):
    """Validate an explicit, credential-free schema. Money input is integer tenths of GBP millions."""
    now = now or datetime.now(timezone.utc)
    raw = _object(raw, ("schema_version", "entry_id", "season", "as_of_utc", "gameweek",
                        "bank_tenths", "free_transfers", "picks", "chips"),
                  ("schema_version", "entry_id", "season", "as_of_utc", "gameweek", "picks"))
    if type(raw["schema_version"]) is not int or raw["schema_version"] != 1:
        raise ValueError("Unsupported snapshot schema")
    entry = _int(raw["entry_id"], 1)
    season = _text(raw["season"], 7)
    if len(season) != 7 or season[4] != "/" or not season[:4].isascii() or not season[:4].isdigit() or not season[5:].isascii() or not season[5:].isdigit() or int(season[5:]) != (int(season[:4]) + 1) % 100:
        raise ValueError("Season must use YYYY/YY")
    dt = timestamp(_text(raw["as_of_utc"], 40))
    if dt is None or dt > now:
        raise ValueError("Snapshot must have a valid non-future timestamp")
    dt = dt.astimezone(timezone.utc)
    gw = _int(raw["gameweek"], 1, 38)
    bank = _int(raw.get("bank_tenths"), optional=True)
    free = _int(raw.get("free_transfers"), optional=True)
    if not isinstance(raw["picks"], list) or len(raw["picks"]) != 15:
        raise ValueError("Snapshot must contain 15 picks")
    picks = []
    for p in raw["picks"]:
        p = _object(p, ("player_id", "position", "is_captain", "is_vice_captain",
                        "selling_price_tenths", "purchase_price_tenths"),
                    ("player_id", "position", "is_captain", "is_vice_captain"))
        picks.append({"player_id": _int(p["player_id"], 1),
                      "position": _int(p["position"], 1, 15),
                      "is_captain": _flag(p["is_captain"]),
                      "is_vice_captain": _flag(p["is_vice_captain"]),
                      "selling_price_m": _money(_int(p.get("selling_price_tenths"), optional=True)),
                      "purchase_price_m": _money(_int(p.get("purchase_price_tenths"), optional=True))})
    if len({p["player_id"] for p in picks}) != 15 or {p["position"] for p in picks} != set(range(1, 16)):
        raise ValueError("Duplicate player or pick position")
    captains = [p for p in picks if p["is_captain"]]
    vice = [p for p in picks if p["is_vice_captain"]]
    if len(captains) != 1 or len(vice) != 1 or captains[0] == vice[0] or any(p["position"] > 11 for p in captains + vice):
        raise ValueError("Invalid captain or vice-captain")
    chips = raw.get("chips")
    if chips is not None:
        if not isinstance(chips, list) or len(chips) > 20:
            raise ValueError("Invalid chip inventory")
        chips = [{"name": _text(c["name"], 32), "status": _text(c["status"], 32)}
                 for c in (_object(c, ("name", "status"), ("name", "status")) for c in chips)]
        if any(c["status"] not in ("available", "played", "unavailable", "unknown") for c in chips):
            raise ValueError("Unknown chip status")
    age = int((now - dt).total_seconds())
    return {"entry_id": entry, "season": season, "gameweek": gw,
            "as_of_utc": dt.isoformat(), "age_seconds": age, "bank_m": _money(bank),
            "free_transfers": free, "picks": sorted(picks, key=lambda p: p["position"]),
            "chips": chips,
            "source": "user_supplied_local_snapshot", "authenticated": False,
            "live": False, "submitted": False,
            "warnings": ["Manually supplied data; account ownership, prices, chip state and freshness are not verified.",
                         "Player IDs are season-specific. Refresh manually after changes. No account mutations."]}


class LocalSnapshotProvider:
    def __init__(self, path):
        self._path = Path(path)

    def snapshot(self):
        try:
            if not self._path.is_file():
                raise ValueError("Not a regular file")
            with self._path.open("rb") as file:
                blob = file.read(MAX_BYTES + 1)
            if len(blob) > MAX_BYTES:
                raise ValueError("Snapshot too large")
            return normalize_snapshot(json.loads(blob))
        except (OSError, ValueError, TypeError, KeyError, OverflowError, RecursionError):
            # Do not surface filenames, raw contents or validation exceptions to MCP clients.
            raise AccountUnavailable("Local account snapshot unavailable or invalid. Check the schema and local file configuration.") from None


def configured_provider():
    path = os.environ.get(CONFIG)
    return LocalSnapshotProvider(path) if path else None


def load_account(provider):
    if provider is None:
        raise AccountUnavailable("No local account context configured. Live FPL authentication is not implemented.")
    return provider.snapshot()


def account_status(provider):
    if provider is None:
        return {"mode": "disabled", "available": False, "authenticated": False, "live": False,
                "as_of_utc": None, "age_seconds": None}
    try:
        data = load_account(provider)
    except AccountUnavailable:
        return {"mode": "local_snapshot", "available": False, "authenticated": False, "live": False,
                "as_of_utc": None, "age_seconds": None}
    return {"mode": "local_snapshot", "available": True, "authenticated": False, "live": False,
            "as_of_utc": data["as_of_utc"], "age_seconds": data["age_seconds"]}


def account_profile(provider):
    data = load_account(provider)
    keys = ("entry_id", "season", "gameweek", "as_of_utc", "age_seconds", "source",
            "authenticated", "live", "warnings")
    return {key: data[key] for key in keys}
