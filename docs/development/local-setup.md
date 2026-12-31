# Local Development Setup

This guide covers installing dependencies, running the WebUI and Python HTTP gateway locally without disrupting an active Fizgig trainer, and executing all automated quality gates.

## Prerequisites

- **Bun** `1.4.5+` and **Node.js** `26.15+` (Node runs the Vue content mapper during TypeScript builds)
- **Python** `3.12+` and **[`uv`](https://docs.astral.sh/uv/)**
- **Playwright Chromium** for browser tests (`bunx playwright install --only-shell chromium`; add `--with-deps` on minimal Linux hosts)
- **Docker** and **Compose v2+** for container builds and Compose validation

## Frozen installs

```sh
just setup
# Native equivalents:
(cd frontend && bun install --frozen-lockfile)
(cd backend && uv sync --locked --extra mcp)
```

Gateway runtime dependencies (`httpx2`, `pillow`, `pydantic`, `pyyaml`, `starlette`, `uvicorn`) are declared directly under `[project] dependencies` in `backend/pyproject.toml`. `--extra mcp` adds the `mcp` dependency required for the MCP companion server and full test suite.

## Running locally without disrupting training

Start the Python HTTP gateway pointed at an authorized Fizgig upstream (`FIZGIG_UPSTREAM_URL`):

```sh
cd backend
FIZGIG_UPSTREAM_URL=http://127.0.0.1:18081 \
FIZGIG_WEBUI_DIST=../frontend/dist \
FIZGIG_WEBUI_HOST=127.0.0.1 \
FIZGIG_WEBUI_PORT=8081 \
uv run --locked --extra mcp python -m podling.api.app
```

In a second terminal, run Vite dev (with HMR) or preview:

```sh
cd frontend
# Vite dev server (proxies /api/* to FIZGIG_API_URL, default http://127.0.0.1:8082)
bun run dev --host 127.0.0.1 --port 5173 --strictPort

# Or build and serve the production bundle via Vite preview
bun run build && bun run preview --host 127.0.0.1 --port 8084 --strictPort
```

The Vite dev plugin (`frontend/server/fizgig-proxy.ts`) and local preview server (`frontend/server/prod-server.ts`, invoked via `bun run start`) forward `/api/*`, `/ui-api/*`, and HTML CSRF `<meta name="fizgig-token">` bootstrap statelessly per browser session to the Python HTTP gateway (`FIZGIG_API_URL`). Duplicate Node telemetry, catalog, preference, and shared-session auth code have been retired. Optional auto-login (`PODLING_DEV_AUTOLOGIN=1`) is disabled by default and restricted strictly to loopback binds and loopback clients. Production containers serve `dist/` exclusively through Python with no Node process at runtime.

Never start, stop, queue, overwrite, or publish real training or captioning work during development verification.

## Verification gates

### WebUI gate (`frontend/`)

```sh
cd frontend
bun run check
bun run typecheck
bun test
bun run test
bun run build
bun run test:browser
```

- `bun test` and `bun run test` run the same specs under Bun and Vitest respectively. Run both for code changes.
- Rebuild (`bun run build`) before `bun run test:browser`; Playwright loads `dist/` with intercepted synthetic services and requires no GPU, backend, or credentials.

### Python gate (`backend/`)

```sh
cd backend
uv run --locked --extra mcp ruff format --check src tests tools
uv run --locked --extra mcp ruff check src tests tools
uv run --locked --extra mcp basedpyright
uv run --locked --extra mcp python -m podling.api.contracts.export --check
uv run --locked --extra mcp python -m unittest discover -s tests -v
```

Use `just contracts` to regenerate [`contracts/openapi.yaml`](../../contracts/openapi.yaml) and `frontend/src/contracts/generated/openapi.ts` after owned `/api/v1/*` schema changes, and `just check-contracts` to verify zero drift.

### Checking staged work alongside dirty edits

Do not run `bun run format` directly in a working tree that contains unrelated unstaged edits. Export the staged index to a temporary directory first:

```sh
check_dir=$(mktemp -d)
git checkout-index --all --prefix="$check_dir/"
```

Run checks inside `$check_dir`, verify results, and remove `$check_dir` when finished.

See [../architecture/overview.md](../architecture/overview.md), [../../frontend/AGENTS.md](../../frontend/AGENTS.md), and [../../backend/AGENTS.md](../../backend/AGENTS.md) for component-level contracts.
