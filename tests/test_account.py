import json
from copy import deepcopy
from datetime import datetime, timezone

import pytest

from hexfpl_mcp.account import (
    normalize_snapshot, LocalSnapshotProvider, AccountUnavailable, account_status,
    account_profile, load_account, configured_provider, CONFIG, MAX_BYTES,
)

NOW = datetime(2026, 12, 9, 15, tzinfo=timezone.utc)
DATA = {"schema_version": 1, "entry_id": 123, "season": "2026/27",
        "as_of_utc": "2026-12-09T14:00:00Z", "gameweek": 15, "bank_tenths": 0,
        "free_transfers": 2, "chips": [{"name": "wildcard", "status": "available"}],
        "picks": [{"player_id": i, "position": i, "is_captain": i == 1,
                   "is_vice_captain": i == 2, "selling_price_tenths": 65,
                   "purchase_price_tenths": 60} for i in range(1, 16)]}


def test_snapshot_units_order_and_provenance():
    raw = deepcopy(DATA)
    raw["picks"].reverse()
    r = normalize_snapshot(raw, now=NOW)
    assert r["picks"][0]["player_id"] == 1
    assert r["picks"][0]["selling_price_m"] == 6.5
    assert r["picks"][0]["purchase_price_m"] == 6
    assert r["bank_m"] == 0 and r["free_transfers"] == 2
    assert r["age_seconds"] == 3600
    assert not r["authenticated"] and not r["live"] and not r["submitted"]


def test_missing_values_are_unknown():
    raw = deepcopy(DATA)
    del raw["bank_tenths"], raw["free_transfers"], raw["chips"]
    del raw["picks"][0]["selling_price_tenths"]
    r = normalize_snapshot(raw, now=NOW)
    assert r["bank_m"] is None and r["free_transfers"] is None and r["chips"] is None
    assert r["picks"][0]["selling_price_m"] is None


@pytest.mark.parametrize("field,value", [
    ("schema_version", True), ("schema_version", 2), ("entry_id", 0), ("gameweek", 39),
    ("season", "2026/28"), ("bank_tenths", 1.1), ("free_transfers", -1),
    ("as_of_utc", "2026-12-10T00:00:00Z"), ("as_of_utc", "2026-12-09T14:00:00"),
    ("access_token", "never accepted"),
])
def test_invalid_snapshot(field, value):
    with pytest.raises(ValueError):
        normalize_snapshot({**DATA, field: value}, now=NOW)


def test_duplicate_and_invalid_captains():
    raw = deepcopy(DATA)
    raw["picks"][1]["player_id"] = 1
    with pytest.raises(ValueError):
        normalize_snapshot(raw, now=NOW)
    raw = deepcopy(DATA)
    raw["picks"][0]["is_vice_captain"] = True
    with pytest.raises(ValueError):
        normalize_snapshot(raw, now=NOW)


def test_default_disabled(monkeypatch):
    monkeypatch.delenv(CONFIG, raising=False)
    assert configured_provider() is None
    assert account_status(None)["available"] is False
    with pytest.raises(AccountUnavailable):
        load_account(None)


def test_local_file_is_opt_in_and_reloadable(tmp_path, monkeypatch):
    path = tmp_path / "local.json"
    raw = {**DATA, "as_of_utc": "2020-01-01T00:00:00Z"}
    path.write_text(json.dumps(raw))
    monkeypatch.setenv(CONFIG, str(path))
    p = configured_provider()
    assert account_status(p)["available"]
    assert account_profile(p)["entry_id"] == 123
    assert "picks" not in account_profile(p)
    path.write_text(json.dumps({**raw, "bank_tenths": 17}))
    assert load_account(p)["bank_m"] == 1.7
    assert load_account(p)["live"] is False


@pytest.mark.parametrize("blob", [b"not json secret", b"x" * (MAX_BYTES + 1), b'{"token":"secret"}'])
def test_invalid_file_does_not_leak(tmp_path, blob):
    path = tmp_path / "private-file-name.json"
    path.write_bytes(blob)
    provider = LocalSnapshotProvider(path)
    assert not account_status(provider)["available"]
    with pytest.raises(AccountUnavailable) as exc:
        load_account(provider)
    assert "secret" not in str(exc.value)
    assert path.name not in str(exc.value)
