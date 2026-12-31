# syntax=docker/dockerfile:1

FROM oven/bun:1-slim AS frontend-build
# The Vue content mapper runs in Node during the TypeScript build.
COPY --from=node:26.15.0-bookworm-slim /usr/local/bin/node /usr/local/bin/node
# The Node 26 executable links against libatomic, which Bun's image omits.
RUN apt-get update \
    && apt-get install -y --no-install-recommends libatomic1 \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /build/frontend
COPY frontend/package.json frontend/bun.lock ./
RUN bun install --frozen-lockfile
COPY frontend/ ./
RUN bun run build

FROM python:3.12-slim
LABEL org.opencontainers.image.title="Podling" \
    org.opencontainers.image.source="https://github.com/delfianto/podling" \
    org.opencontainers.image.description="Fizgig custom WebUI gateway, MCP companion, and dataset captioning backend"

COPY --from=ghcr.io/astral-sh/uv:latest /uv /usr/local/bin/uv

WORKDIR /opt/podling
COPY backend/pyproject.toml backend/uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --extra mcp --no-install-project
COPY backend/src ./src
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --frozen --no-dev --extra mcp

COPY --from=frontend-build /build/frontend/dist /opt/podling-webui

ENV PATH="/opt/podling/.venv/bin:$PATH" \
    PYTHONUNBUFFERED=1 \
    FIZGIG_WEBUI_DIST=/opt/podling-webui

EXPOSE 8081
EXPOSE 8083
CMD ["python", "-m", "podling.runtime.supervisor"]
