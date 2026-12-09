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


@pytest.mark.parametrize("status,error", [(401, ValueError), (403, ValueError),
                                          (404, ValueError), (429, RuntimeError), (503, RuntimeError)])
def test_public_errors_are_redacted(status, error):
    c = FPLClient(transport=httpx.MockTransport(lambda req: httpx.Response(status, text="synthetic sensitive body")))
    try:
        with pytest.raises(error) as exc:
            c.bootstrap()
        assert "synthetic sensitive body" not in str(exc.value)
    finally:
        c.close()


def test_no_session_cookies_and_minimal_profile_cache():
    requests = []
    def handler(req):
        requests.append(req)
        assert "cookie" not in req.headers and "authorization" not in req.headers
        return httpx.Response(200, headers={"Set-Cookie": "session=synthetic; Path=/"},
                              json={"id": 1, "name": "Test", "player_first_name": "SyntheticIdentity"})
    c = FPLClient(transport=httpx.MockTransport(handler))
    try:
        assert c.entry(1) == {"id": 1, "name": "Test"}
        assert c.entry(1) == {"id": 1, "name": "Test"}
        c.entry(2)
        assert len(requests) == 2
    finally:
        c.close()


def test_bad_json_is_not_cached():
    calls = []
    def handler(req):
        calls.append(req)
        return httpx.Response(200, text="not-json synthetic secret") if len(calls) == 1 else httpx.Response(200, json=DATA)
    c = FPLClient(transport=httpx.MockTransport(handler))
    try:
        with pytest.raises(RuntimeError) as exc:
            c.bootstrap()
        assert "synthetic secret" not in str(exc.value)
        assert c.bootstrap() == DATA
        assert len(calls) == 2
    finally:
        c.close()


def test_no_redirect_and_network_error_redaction():
    c = FPLClient(transport=httpx.MockTransport(lambda req: httpx.Response(302, headers={"Location": "https://example.test/"})))
    try:
        with pytest.raises(RuntimeError, match="HTTP 302"):
            c.bootstrap()
    finally:
        c.close()
    def timeout(req):
        raise httpx.ReadTimeout("sensitive synthetic detail", request=req)
    c = FPLClient(transport=httpx.MockTransport(timeout))
    try:
        with pytest.raises(RuntimeError, match="network error") as exc:
            c.fixtures()
        assert "synthetic detail" not in str(exc.value)
    finally:
        c.close()
