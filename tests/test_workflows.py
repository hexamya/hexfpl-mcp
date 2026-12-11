"""Offline regression tests for grounded workflow responses."""
from hexfpl_mcp.workflows import resolve, next_fixture, replacement
from hexfpl_mcp.workflow_audit import audit
from test_entities import DATA as BASE, FIXTURES


DATA = {**BASE, "events": [
    {"id": 1, "deadline_time": "2026-08-15T12:00:00Z"},
    {"id": 15, "is_next": True},
]}


def test_resolution_and_fixture():
    r = next_fixture(DATA, FIXTURES, "هال سیتی")
    assert r["identity"]["clubs"][0]["id"] == 303
    assert r["fixtures"][0]["opponent_name"] == "Spurs"
    assert r["fixtures"][0]["id"] == 146
    assert r["identity"]["metadata"]["season"] == "2026/27"
    assert next_fixture(DATA, FIXTURES, "سیتی")["status"] == "ambiguous"
    assert next_fixture(DATA, FIXTURES, "unknown")["fixtures"] == []
    assert next_fixture(DATA, FIXTURES, "Hull City", 16)["status"] == "no_assigned_fixture"


def test_player_full_club_and_current_id():
    r = resolve(DATA, "کونسا", "player")
    assert r["status"] == "resolved"
    assert r["players"][0]["club_name"] == "Arsenal"
    assert r["players"][0]["id"] == 31


class Fake:
    def fixtures(self):
        return FIXTURES
    def player(self, pid):
        if pid == 10:
            raise RuntimeError("unavailable")
        return {"history": []}


def test_replacement_retains_failed_history_and_explicit_targets():
    r = replacement(Fake(), DATA, "کونسا", ["بن وایت"], clubs=["آرسنال"])
    assert r["status"] == "available"
    assert r["outgoing"]["player"]["id"] == 31
    assert r["candidates"][0]["player"]["id"] == 10
    assert r["candidates"][0]["recent_status"] == "unavailable"
    assert r["candidates"][0]["recent"] is None
    assert replacement(Fake(), DATA, "کونسا", ["unknown"])["status"] == "candidate_unresolved"
    assert replacement(Fake(), DATA, "کونسا", ["بن وایت"], max_price=5)["status"] == "candidate_filter_mismatch"


def test_metadata_only_logging(monkeypatch, caplog):
    monkeypatch.setenv("HEXFPL_WORKFLOW_LOGGING", "1")
    with audit("get_next_fixture") as state:
        state["status"] = "not_found"
    assert "tool=get_next_fixture status=not_found" in caplog.text
    assert "duration_ms=" in caplog.text
