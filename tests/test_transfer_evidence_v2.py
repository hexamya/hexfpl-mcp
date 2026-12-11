"""Synthetic independent transfer evidence regressions (no external API)."""
from copy import deepcopy
from pydantic import TypeAdapter
from hexfpl_mcp.schemas import ReplacementResult
from hexfpl_mcp.workflows import replacement
from test_identity_hardening import data, player, match


class Client:
    def __init__(self):
        self.calls = []

    def fixtures(self):
        return [match(1, 13, "2026-12-01T15:00:00Z", finished=True),
                match(2, 14, "2026-12-05T15:00:00Z", finished=True),
                match(3, 15, "2026-12-15T15:00:00Z")]

    def player(self, pid):
        self.calls.append(pid)
        return {"history": [{"fixture": 1, "minutes": 0, "starts": 0, "total_points": 0},
                            {"fixture": 2, "minutes": 90, "starts": 1, "total_points": 6}]}


class Forecast:
    def __init__(self, scores, weeks=None):
        self.scores = scores
        self.weeks = [15, 16] if weeks is None else weeks
        self.calls = 0

    def fetch(self, catalog, horizon):
        self.calls += 1
        return {"gameweeks": self.weeks, "scores": self.scores,
                "generated_at_utc": "2026-12-10T00:00:00Z"}


def catalog():
    players = [dict(player(1, "Hold", "Player", "Hold", team=2), total_points=80)]
    players.extend(dict(player(i, "Player", str(i), "P"+str(i), team=2),
                        total_points=100-i, form="2", minutes=900, status="a")
                   for i in range(2, 65))
    players[-1].update(total_points=1, form="0", minutes=90)
    d = data(*players)
    d["events"].extend([{"id": 13, "finished": True}])
    next(e for e in d["events"] if e["id"] == 14)["finished"] = True
    return d


def test_forecast_candidate_outside_top_50_and_hold_gain():
    client = Client()
    forecasts = Forecast({1: [3, 4], 64: [12, 10]})
    r = replacement(client, catalog(), "Hold", n=2, horizon=2, limit=4,
                    forecast_provider=forecasts, hit_points=4)
    TypeAdapter(ReplacementResult).validate_python(r)
    p = next(p for p in r["candidates"] if p["player"]["id"] == 64)
    assert p["shortlist_reason"] == "private_xp"
    assert p["forecast"]["gross_gain_vs_hold"] == 15
    assert p["forecast"]["net_gain_after_hit"] == 11
    assert r["eligible_count"] == 63 and r["shortlist_truncated"]
    assert forecasts.calls == 1 and len(client.calls) == 5
    assert [m["minutes"] for m in r["outgoing"]["recent_match_log"]] == [0, 90]
    assert r["forecast_status"] == "partial"


def test_no_forecast_no_imputation_and_unknown_finances():
    r = replacement(Client(), catalog(), "Hold", ["P64"], n=2, horizon=2)
    assert r["forecast_status"] == "not_configured"
    assert r["evidence_status"] == "partial"
    p = r["candidates"][0]
    assert p["forecast"]["expected_points"] == [None, None]
    assert p["forecast"]["gross_gain_vs_hold"] is None
    assert p["affordable_with_supplied_bank"] is None


def test_forecast_wrong_horizon_and_explicit_unaffordable():
    r = replacement(Client(), catalog(), "Hold", ["P64"], n=2, horizon=2,
                    forecast_provider=Forecast({1:[1, 2],64:[9,9]}, [16,17]),
                    bank_m=0, selling_price_m=4)
    assert r["forecast_status"] == "unavailable"
    assert r["candidates"][0]["affordable_with_supplied_bank"] is False
    assert r["candidates"][0]["forecast"]["total_expected_points"] is None


def test_failed_history_does_not_remove_explicit_candidate():
    class Broken(Client):
        def player(self, pid):
            raise RuntimeError("unavailable")
    r = replacement(Broken(), catalog(), "Hold", ["P64"], n=2, horizon=2)
    assert r["status"] == "available"
    assert r["evidence_status"] == "insufficient"
    assert r["candidates"][0]["recent_status"] == "unavailable"


def test_automatic_excludes_unavailable_and_respects_known_budget():
    d = catalog()
    d["elements"][1]["status"] = "i"
    d["elements"][2]["now_cost"] = 65
    r = replacement(Client(), d, "Hold", n=2, horizon=2, bank_m=0, selling_price_m=5)
    assert r["eligible_count"] == 61
    assert all(p["player"]["id"] not in (2,3) for p in r["candidates"])


def test_incomplete_fixture_inventory_cannot_be_complete():
    class MissingFuture(Client):
        def fixtures(self):
            return super().fixtures()[:2]
    r = replacement(MissingFuture(), catalog(), "Hold", ["P64"], n=2, horizon=2,
                    forecast_provider=Forecast({1:[3,4],64:[8,9]}))
    assert r["outgoing"]["recent_status"] == "available"
    assert r["forecast_status"] == "available"
    assert r["outgoing"]["schedule"]["fixture_count"] == 0
    assert r["evidence_status"] == "partial"
    assert any("inventory is incomplete" in w for w in r["warnings"])


def test_confirmed_blank_with_full_inventory_can_be_complete():
    class FullInventory(Client):
        def fixtures(self):
            base = super().fixtures()[:2]
            # Make the two completed matches distinct ordered club pairs.
            base[1]["team_a"] = 3
            def fixture(fid, home, away):
                return dict(match(fid, 18, "2026-12-29T15:00:00Z"),
                            team_h=home, team_a=away,
                            team_h_difficulty=3, team_a_difficulty=3)
            return base + [fixture(4,1,2),fixture(5,1,3),
                           fixture(6,3,1),fixture(7,3,2)]
    r = replacement(FullInventory(), catalog(), "Hold", ["P64"], n=2, horizon=2,
                    forecast_provider=Forecast({1:[0,0],64:[0,0]}))
    assert r["outgoing"]["schedule"]["blank_gameweeks"] == [15,16]
    assert r["outgoing"]["recent_status"] == "available"
    assert r["evidence_status"] == "complete"
    assert not any("inventory is incomplete" in w for w in r["warnings"])
