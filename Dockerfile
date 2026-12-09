FROM python:3.12-slim AS builder
WORKDIR /build
COPY pyproject.toml README.md LICENSE ./
COPY src/hexfpl_mcp/ src/hexfpl_mcp/
RUN python -m pip wheel --no-cache-dir --wheel-dir /wheels .

FROM python:3.12-slim AS runtime
ENV PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 PIP_NO_CACHE_DIR=1
COPY --from=builder /wheels /wheels
RUN python -m pip install --no-index --find-links=/wheels hexfpl-mcp \
    && rm -rf /wheels \
    && groupadd --gid 10001 hexfpl \
    && useradd --uid 10001 --gid 10001 --create-home --shell /usr/sbin/nologin hexfpl
WORKDIR /home/hexfpl
USER 10001:10001
ENTRYPOINT ["hexfpl-mcp"]
CMD ["--transport", "stdio"]
