"""Read-only ChatGPT MCP ingress behind a mutually authenticated TLS proxy."""

import os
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
