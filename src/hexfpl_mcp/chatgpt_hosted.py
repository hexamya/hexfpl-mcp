"""Read-only ChatGPT MCP ingress behind a mutually authenticated TLS proxy."""

import os
import asyncio
import httpx
import re
from datetime import datetime, timezone
from pathlib import Path
from urllib.parse import unquote_to_bytes

import uvicorn
from cryptography import x509
from cryptography.exceptions import InvalidSignature, UnsupportedAlgorithm
from cryptography.x509.oid import ExtendedKeyUsageOID
from mcp.server.fastmcp import FastMCP
from mcp.server.transport_security import TransportSecuritySettings
from starlette.responses import PlainTextResponse

from .native import register_native
from .private_predictions import register_private_tools
from .server import INSTRUCTIONS, LOCAL_READ, PUBLIC_READ, PUBLIC_TOOLS, client, estimate_points

CHATGPT_SAN = "mtls.prod.connectors.openai.com"


def valid_chatgpt_leaf(escaped_pem: bytes, intermediate: x509.Certificate) -> bool:
    """Check identity in addition to the proxy's TLS chain and proof of possession."""
    if not escaped_pem or len(escaped_pem) > 16384:
        return False
    try:
        leaf = x509.load_pem_x509_certificate(unquote_to_bytes(escaped_pem))
        leaf.verify_directly_issued_by(intermediate)
        now = datetime.now(timezone.utc)
        if not leaf.not_valid_before_utc <= now <= leaf.not_valid_after_utc:
            return False
        san = leaf.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
        eku = leaf.extensions.get_extension_for_class(x509.ExtendedKeyUsage).value
        try:
            if leaf.extensions.get_extension_for_class(x509.BasicConstraints).value.ca:
                return False
        except x509.ExtensionNotFound:
            pass
        return (
            CHATGPT_SAN in san.get_values_for_type(x509.DNSName)
            and ExtendedKeyUsageOID.CLIENT_AUTH in eku
        )
    except (ValueError, TypeError, x509.ExtensionNotFound, x509.DuplicateExtension,
            InvalidSignature, UnsupportedAlgorithm):
        return False


class ChatGPTIngress:
    """Trust only headers overwritten by Nginx over a permission-restricted socket.

    A certificate in an HTTP header alone is NOT authentication. Nginx must have
    already verified the TLS client, including possession of its private key.
    Never serve this wrapper on an Internet-facing TCP listener.
    """

    def __init__(self, app, intermediate: x509.Certificate):
        self.app = app
        self.intermediate = intermediate

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            headers = scope.get("headers", [])
            verified = [v for k, v in headers if k.lower() == b"x-hexfpl-mtls-verify"]
            certs = [v for k, v in headers if k.lower() == b"x-hexfpl-mtls-cert"]
            if verified != [b"SUCCESS"] or len(certs) != 1 or not valid_chatgpt_leaf(
                certs[0], self.intermediate
            ):
                await PlainTextResponse("Forbidden\n", status_code=403)(scope, receive, send)
                return
            # Do not expose proxy authentication headers to tools or SDK contexts.
            scope = {**scope, "headers": [
                (k, v) for k, v in headers
                if k.lower() not in (b"x-hexfpl-mtls-verify", b"x-hexfpl-mtls-cert")
            ]}
        await self.app(scope, receive, send)


def create_chatgpt_server(hostname: str, *, live_data: bool = False) -> FastMCP:
    if not re.fullmatch(r"[a-z0-9](?:[a-z0-9.-]*[a-z0-9])?", hostname) or "." not in hostname:
        raise ValueError("Expected a lowercase DNS hostname without scheme or port")
    server = FastMCP(
        "HexFPL",
        instructions=INSTRUCTIONS + (
            " Use public manager profile and locked gameweek picks when a Team ID is supplied."
            if live_data else " Only offline point estimation is enabled."
        ),
        streamable_http_path="/mcp",
        stateless_http=True,
        json_response=True,
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=[hostname],
            allowed_origins=[f"https://{hostname}", "https://chatgpt.com"],
        ),
    )
    if live_data:
        register_native(server)
        for tool in PUBLIC_TOOLS:
            server.add_tool(tool, annotations=PUBLIC_READ)
        register_private_tools(server, client, PUBLIC_READ)
    server.add_tool(estimate_points, annotations=LOCAL_READ)
    return server


async def protocol_preflight(hostname, *, live_data=False):
    """Local in-process protocol probe; no socket, certificate bypass or upstream call."""
    server = create_chatgpt_server(hostname, live_data=live_data)
    app = server.streamable_http_app()
    expected = {"estimate_points"} | ({t.__name__ for t in PUBLIC_TOOLS} if live_data else set())
    from .private_predictions import configured_provider
    if live_data and configured_provider() is not None:
        expected.add("get_hexfpl_predictions")
    async with server.session_manager.run():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),
                                     base_url=f"https://{hostname}",
                                     headers={"Accept": "application/json, text/event-stream"}) as http:
            async def rpc(method, params, rid):
                response = await http.post("/mcp", json={"jsonrpc": "2.0", "id": rid,
                                             "method": method, "params": params})
                response.raise_for_status()
                message = response.json()
                if message.get("id") != rid or "result" not in message or "error" in message:
                    raise RuntimeError("MCP protocol preflight failed")
                return message["result"]
            init = await rpc("initialize", {"protocolVersion": "2025-03-26",
                         "capabilities": {}, "clientInfo": {"name": "local-preflight", "version": "1"}}, 1)
            if not init.get("protocolVersion"):
                raise RuntimeError("MCP initialize failed")
            http.headers["MCP-Protocol-Version"] = init["protocolVersion"]
            response = await http.post("/mcp", json={"jsonrpc": "2.0", "method": "notifications/initialized"})
            response.raise_for_status()
            listed = await rpc("tools/list", {}, 2)
            tools = listed["tools"]
            if ({t["name"] for t in tools} != expected or
                    not all(t.get("annotations", {}).get("readOnlyHint") is True
                            and t.get("outputSchema") for t in tools)):
                raise RuntimeError("MCP tool catalog preflight failed")
            # Deliberately invalid inputs: validation must reject without network.
            invalid = await rpc("tools/call", {"name": "estimate_points", "arguments": {}}, 3)
            if invalid.get("isError") is not True:
                raise RuntimeError("MCP input validation preflight failed")
    return len(expected)


def main():
    hostname = os.environ["HEXFPL_PUBLIC_HOST"]
    live_data = os.environ.get("HEXFPL_ENABLE_LIVE_DATA") == "1"
    intermediate = x509.load_pem_x509_certificate(
        Path(os.environ["HEXFPL_MTLS_INTERMEDIATE"]).read_bytes()
    )
    if not intermediate.extensions.get_extension_for_class(x509.BasicConstraints).value.ca:
        raise ValueError("Expected the official OpenAI connectors intermediate CA")
    socket = Path(os.environ["HEXFPL_MTLS_SOCKET"])
    if not socket.is_absolute():
        raise ValueError("Expected an absolute Unix socket path")
    # Fail before listening if the exact hosted tool registration cannot
    # initialize and serve protocol requests. The external 403 probe stays intact.
    asyncio.run(asyncio.wait_for(protocol_preflight(hostname, live_data=live_data), timeout=20))
    server = create_chatgpt_server(hostname, live_data=live_data)
    try:
        uvicorn.run(
            ChatGPTIngress(server.streamable_http_app(), intermediate),
            uds=str(socket),
            proxy_headers=False,
            access_log=False,
            limit_concurrency=16,
            timeout_keep_alive=5,
        )
    finally:
        client.close()


if __name__ == "__main__":
    main()
