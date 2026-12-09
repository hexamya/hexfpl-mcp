import httpx
import pytest
from hexfpl_mcp.client import FPLClient
from hexfpl_mcp.analytics import search, differentials

DATA = {"teams": [{"id": 1, "short_name": "ARS"}],
        "element_types": [{"id": 3, "singular_name_short": "MID"}],
        "elements": [{"id": 1, "first_name": "Test", "second_name": "Player", "web_name": "Player", "team": 1, "element_type": 3, "now_cost": 65, "total_points": 60, "form": "6.0", "selected_by_percent": "4.0", "minutes": 500, "status": "a"}]}


def test_cache():
    calls = []
    def handler(request):
        calls.append(request.url.path)
        return httpx.Response(200, json=DATA)
    client = FPLClient(transport=httpx.MockTransport(handler))
    try:
        client.bootstrap()["elements"].clear()
        assert len(client.bootstrap()["elements"]) == 1
        assert calls == ["/api/bootstrap-static/"]
    finally:
        client.close()


def test_search():
    assert search(DATA, "test player")[0]["price_m"] == 6.5
    assert search(DATA, "absent") == []


def test_differentials():
    assert differentials(DATA)[0]["id"] == 1
    assert differentials(DATA, max_ownership=2) == []
    with pytest.raises(ValueError):
        differentials(DATA, limit=100)
