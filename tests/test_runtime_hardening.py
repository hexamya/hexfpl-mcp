import asyncio
from concurrent.futures import ThreadPoolExecutor
from threading import Event, Lock

import httpx
import pytest

from hexfpl_mcp.client import FPLClient
from hexfpl_mcp.request_budget import begin, finish, stats
from hexfpl_mcp.chatgpt_hosted import protocol_preflight


def test_unrelated_keys_progress_and_same_key_coalesces():
    entered, release = Event(), Event()
    lock = Lock()
    calls = []
    def handler(req):
        with lock:
            calls.append(req.url.path)
        if req.url.path.endswith("bootstrap-static/"):
            entered.set()
            assert release.wait(5)
        return httpx.Response(200, json=[] if req.url.path.endswith("fixtures/") else {"events": []})
    client = FPLClient(httpx.MockTransport(handler))
    try:
        with ThreadPoolExecutor(max_workers=3) as pool:
            a = pool.submit(client.bootstrap)
            assert entered.wait(2)
            b = pool.submit(client.bootstrap)
            try:
                assert pool.submit(client.fixtures).result(timeout=2) == []
            finally:
                release.set()
            assert a.result(timeout=2) == b.result(timeout=2)
        assert calls.count("/api/bootstrap-static/") == 1
        assert calls.count("/api/fixtures/") == 1
    finally:
        client.close()


def test_payload_bound_and_no_cookie_replay(monkeypatch):
    import hexfpl_mcp.client as module
    seen = []
    def handler(req):
        seen.append(req.headers.get("cookie"))
        return httpx.Response(200, content=b'{"data":"xxxxxxxxxxxxxxxx"}',
                              headers={"Set-Cookie": "session=secret; Path=/"})
    client = FPLClient(httpx.MockTransport(handler))
    try:
        monkeypatch.setattr(module, "MAX_RESPONSE_BYTES", 8)
        with pytest.raises(RuntimeError, match="oversized"):
            client.bootstrap()
        monkeypatch.setattr(module, "MAX_RESPONSE_BYTES", 1024)
        assert client.bootstrap()["data"]
        client.player(1)
        assert seen == [None, None, None]
    finally:
        client.close()


def test_budget_prevents_new_network_calls_and_counts_cache():
    requests = []
    client = FPLClient(httpx.MockTransport(lambda req: (requests.append(req), httpx.Response(200, json={}))[1]))
    token = begin(30)
    try:
        client.bootstrap()
        client.bootstrap()
        assert stats() == {"upstream": 1, "cache_hits": 1, "upstream_errors": 0}
    finally:
        finish(token)
    token = begin(0)
    try:
        with pytest.raises(RuntimeError, match="budget"):
            client.player(1)
        assert len(requests) == 1
    finally:
        finish(token)
        client.close()


@pytest.mark.parametrize("live_data, expected", [(False, 1), (True, 50)])
def test_hosted_protocol_preflight(monkeypatch, live_data, expected):
    monkeypatch.delenv("HEXFPL_PRIVATE_API_URL", raising=False)
    monkeypatch.delenv("HEXFPL_PRIVATE_API_TOKEN", raising=False)
    assert asyncio.run(protocol_preflight("mcp.example.com", live_data=live_data)) == expected


def test_cache_byte_budget_lru_and_independent_objects(monkeypatch):
    import hexfpl_mcp.client as module
    monkeypatch.setattr(module, "MAX_CACHE_BYTES", 100)
    calls = []
    def handler(req):
        calls.append(req.url.path)
        return httpx.Response(200, json={"data": "x"*30})
    client = FPLClient(httpx.MockTransport(handler))
    try:
        first = client.player(1)
        first["data"] = "mutated"
        client.player(2)
        assert client.player(1)["data"] == "x"*30
        client.player(3)
        assert list(client._cache) == ["element-summary/1/", "element-summary/3/"]
        assert client._cache_bytes == sum(len(v[1]) for v in client._cache.values()) <= 100
        assert all(isinstance(v[1], bytes) for v in client._cache.values())
        client.player(2)
        assert calls.count("/api/element-summary/2/") == 2
    finally:
        client.close()
    assert client._cache_bytes == 0


def test_cache_oversized_entry_not_retained_and_expiry(monkeypatch):
    import hexfpl_mcp.client as module
    monkeypatch.setattr(module, "MAX_CACHE_BYTES", 30)
    client = FPLClient(httpx.MockTransport(lambda req: httpx.Response(200, json={"data": "x"*60})))
    try:
        assert client.player(1)["data"] == "x"*60
        assert not client._cache and client._cache_bytes == 0
        with client._condition:
            client._store("expired", -1, b'{}')
            client._store("new", 30, b'{}')
            assert list(client._cache) == ["new"] and client._cache_bytes == 2
    finally:
        client.close()
