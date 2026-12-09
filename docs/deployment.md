# Container deployment (trusted local development)

This is a development image, not a publicly hosted MCP service. The multi-stage
Dockerfile builds wheels and installs them into a Python 3.12 slim runtime;
the final process runs as UID/GID 10001. The build context is allowlisted.
Neither account snapshots nor .env files belong in the image. The base tag and
dependency ranges are floating; this is not a bit-for-bit reproducible build.
CI verifies the Linux build, not other platforms or CPU architectures.

## Build

```sh
docker build -t hexfpl-mcp:local .
```

## stdio (default)

Use Docker as the MCP client's subprocess command, with interactive stdin but
no TTY. Do not manually type JSON-RPC into a terminal expecting an interactive
chat application.

```json
{
  "mcpServers": {
    "hexfpl": {
      "command": "docker",
      "args": ["run", "--rm", "-i", "--read-only", "--cap-drop=ALL",
        "--security-opt=no-new-privileges",
        "--tmpfs", "/tmp:rw,nosuid,nodev,noexec,size=32m", "hexfpl-mcp:local"]
    }
  }
}
```

This config shape is illustrative; clients differ. For offline reference
resources and prompts add `--network none` before the image name. Public data
tools need network access and provider permission. If using personal context,
prefer the existing native stdio setup; do not bake personal files into images.

## Streamable HTTP (Linux host networking)

```sh
docker run --rm --network host --read-only --cap-drop=ALL \
  --security-opt=no-new-privileges \
  --tmpfs /tmp:rw,nosuid,nodev,noexec,size=32m \
  hexfpl-mcp:local --transport streamable-http --port 8000
```

Connect to http://127.0.0.1:8000/mcp from a trusted local client. The CLI remains
bound to 127.0.0.1. Host networking shares the host network namespace, so it
reduces network isolation; only use it on a trusted local Linux machine.
Docker Desktop host networking varies by version/settings and is not tested.
On Windows/macOS without host networking, use stdio in Docker or native HTTP.
Bridge-network `-p 8000:8000` is not supported by the loopback-bound service.
No public port is exposed by default. HTTP never registers local account tools.

## CI and public deployment

The docker job builds an image and tests actual stdio and HTTP MCP connections,
structured outputs and the private-tool boundary. The stdio smoke runs with
network disabled; HTTP smoke only calls reference/validation paths, not FPL.
No image is pushed to a registry. No live credentials are used.

Public hosting remains gated on provider authorization, TLS, authentication,
request limits and a security review. Do not expose the development server via
tunnels or reverse proxies. Before production, pin reviewed base-image digests
and dependencies, scan images and establish an update policy.
