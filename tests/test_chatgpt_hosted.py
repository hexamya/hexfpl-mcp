"""Synthetic certificate and tool boundary tests; no upstream requests."""
import asyncio
from datetime import datetime, timedelta, timezone
from urllib.parse import quote_from_bytes

import httpx
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

from hexfpl_mcp.chatgpt_hosted import CHATGPT_SAN, ChatGPTIngress, create_chatgpt_server, valid_chatgpt_leaf


def make_cert(name, *, ca=False, signer=None, san=None, eku=None, expired=False):
    key = ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
    now = datetime.now(timezone.utc)
    builder = (x509.CertificateBuilder().subject_name(subject)
               .issuer_name(signer[0].subject if signer else subject)
               .public_key(key.public_key()).serial_number(x509.random_serial_number())
               .not_valid_before(now - timedelta(days=2))
               .not_valid_after(now + timedelta(days=-1 if expired else 1))
               .add_extension(x509.BasicConstraints(ca=ca, path_length=None), critical=True))
    if san is not None:
        builder = builder.add_extension(x509.SubjectAlternativeName([x509.DNSName(san)]), critical=False)
    if eku is not None:
        builder = builder.add_extension(x509.ExtendedKeyUsage([eku]), critical=False)
    return builder.sign(signer[1] if signer else key, hashes.SHA256()), key


def escaped(cert):
    return quote_from_bytes(cert.public_bytes(serialization.Encoding.PEM), safe="").encode()


def test_client_cert_identity():
    ca = make_cert("test connectors intermediate", ca=True)
    other = make_cert("test connectors intermediate", ca=True)
    def leaf(**kwargs):
        return make_cert("irrelevant CN", **{
            "signer": ca, "san": CHATGPT_SAN, "eku": ExtendedKeyUsageOID.CLIENT_AUTH, **kwargs
        })[0]

    assert valid_chatgpt_leaf(escaped(leaf()), ca[0])
    for cert in (leaf(signer=other), leaf(san="other.example"),
                 leaf(san="*.prod.connectors.openai.com"), leaf(san=None),
                 leaf(eku=ExtendedKeyUsageOID.SERVER_AUTH), leaf(eku=None),
                 leaf(expired=True), leaf(ca=True), leaf(signer=None)):
        assert not valid_chatgpt_leaf(escaped(cert), ca[0])
    assert not valid_chatgpt_leaf(b"not-a-certificate", ca[0])


def test_ingress_fail_closed():
    ca = make_cert("test intermediate", ca=True)
    leaf = make_cert("client", signer=ca, san=CHATGPT_SAN, eku=ExtendedKeyUsageOID.CLIENT_AUTH)[0]
    from starlette.responses import PlainTextResponse
    async def upstream(scope, receive, send):
        assert not any(k.startswith(b"x-hexfpl-mtls-") for k, _ in scope["headers"])
        await PlainTextResponse("upstream")(scope, receive, send)
    async def check():
        app = ChatGPTIngress(upstream, ca[0])
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                     base_url="https://test.example") as http:
            good = [(b"x-hexfpl-mtls-verify", b"SUCCESS"), (b"x-hexfpl-mtls-cert", escaped(leaf))]
            for headers in ([], good[:1], good[1:],
                            [(good[0][0], b"FAILED"), good[1]],
                            good + [good[0]], good + [good[1]],
                            [good[0], (good[1][0], b"invalid")]):
                assert (await http.post("/mcp", headers=headers)).status_code == 403
            assert (await http.post("/mcp", headers=good)).text == "upstream"
    asyncio.run(check())


@pytest.mark.parametrize("live_data", [False, True])
def test_public_catalog(live_data, monkeypatch):
    from hexfpl_mcp.server import PUBLIC_TOOLS
    monkeypatch.setenv("HEXFPL_ACCOUNT_SNAPSHOT", "/private/must-not-be-exposed.json")
    server = create_chatgpt_server("mcp.example.com", live_data=live_data)
    tools = asyncio.run(server.list_tools())
    expected = {"estimate_points"} | ({t.__name__ for t in PUBLIC_TOOLS} if live_data else set())
    assert {t.name for t in tools} == expected
    assert len(tools) == (17 if live_data else 1)
    assert all(t.annotations.readOnlyHint and t.outputSchema for t in tools)
