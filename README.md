# Podling

Podling is the desktop-first WebUI, authenticated HTTP gateway, Model Context Protocol (MCP) server, offline model catalog resolver, and optional dataset captioning backend for **Fizgig**.

## Relationship to external services

- **Fizgig** is the external GPU LoRA and fine-tuning engine. It remains authoritative for live training processes, model workers, and shared queue execution.
- **Podling** owns the browser interface, session-forwarding HTTP gateway, MCP tool policy, declarative local model bundle preflight (`fizgig_local`), and optional SQLite-backed dataset captioning jobs (`CaptionJobs`).
- **`llama.rs`** (optional) provides vision/text inference for multi-stage dataset captioning—either as a private loopback `llama daemon` spawned per job or as an external HTTP service configured via `FIZGIG_CAPTION_URL`.

## Architecture

```text
Browser ───────────────────► HTTP Gateway (:8081) ──────────► External Fizgig
  (cookie + X-Fizgig-Token)    ├─ compiled Vue SPA             (FIZGIG_UPSTREAM_URL,
                               ├─ /api/v1/* owned routes        default 127.0.0.1:18081)
                               ├─ /api/* stateless proxy
                               ├─ /ui-api/local/bundles (alias)
                               ├─ /api/stats enrichment
                               └─ /api/dataset-captioner/* ──► SQLite (jobs.sqlite3)
                                  (alias for /api/v1/captioning/*)
                                                               └─ optional llama.rs

MCP Client ────────────────► MCP Server (:8083) ────────────► Loopback HTTP Gateway
  (Bearer FIZGIG_PASSWORD)     ├─ /mcp (StreamableHTTP)        (FIZGIG_API_URL,
                               └─ /health                       default 127.0.0.1:8081)

Both Python processes are supervised by: python -m podling.runtime.supervisor
```

The HTTP gateway and MCP companion run as separate OS processes under `podling.runtime.supervisor` (`fizgig_mcp.supervise` remains as a compatibility shim). They do not share in-memory Python locks or caches. `CaptionJobs` in the HTTP gateway is the sole writer for `jobs.sqlite3`.

## Workspaces

| Workspace | Stack | Owns |
| --- | --- | --- |
| [`frontend/`](frontend/README.md) | Vue 3.5, VoidZero Vite+ (`vp`), TypeScript, Tailwind CSS v4, DaisyUI 5, Pinia 4, Playwright | Five-workspace UI (`Cockpit`, `Composer`, `Datasets`, `Workbench`, `System`), local dev BFF proxy, unit/integration specs, and synthetic Chromium workflows. |
| [`backend/`](backend/README.md) | Python 3.12+, `uv`, Starlette, Uvicorn, FastMCP (`mcp==2.3.0`), Pydantic, Pillow, PyYAML | `podling` (`api`, `mcp`, `core`, `domains`, `integrations`, `runtime`) behind `fizgig_mcp` and `fizgig_local` compatibility shims. |
| [`contracts/`](contracts/openapi.yaml) | OpenAPI 3.1.0 + JSON fixtures | Exported schema (`openapi.yaml`) for Podling-owned `/api/v1/*` routes and anonymized shared fixtures (`fixtures/{captioning,training,datasets}/`) verified by both backend and frontend tests. |

## Prerequisites

- **Bun** `1.4.5+` and **Node.js** `26.15+` (Node runs the Vue content mapper during TypeScript builds)
- **Python** `3.12+` and **[`uv`](https://docs.astral.sh/uv/)**
- **Playwright Chromium** for browser tests (`bunx playwright install --only-shell chromium`; add `--with-deps` on minimal Linux hosts)
- **Docker** and **Compose v2+** for building or running the container image
- **`just`** (optional task runner wrapping the native commands below via [`justfile`](justfile))

## Quick start

### Install dependencies

```sh
just setup
# Native equivalents:
(cd frontend && bun install --frozen-lockfile)
(cd backend && uv sync --locked --extra mcp)
```

### Run locally

Start the Python HTTP gateway pointing at an authorized Fizgig upstream (no active job is started by booting the gateway):

```sh
cd backend
FIZGIG_UPSTREAM_URL=http://127.0.0.1:18081 \
FIZGIG_WEBUI_DIST=../frontend/dist \
FIZGIG_WEBUI_HOST=127.0.0.1 \
FIZGIG_WEBUI_PORT=8081 \
uv run --locked --extra mcp python -m podling.api.app
```

Run the Vite development server or preview server in a second shell:

```sh
cd frontend
bun run dev --host 127.0.0.1 --port 5173 --strictPort
# Or serve the built bundle via Vite preview:
bun run build && bun run preview --host 127.0.0.1 --port 8084 --strictPort
```

Build the production container image (or review [`compose.yaml`](compose.yaml) for a loopback-bound local Compose example with runtime secrets and mounts):

```sh
docker build --tag podling:local .
```

## Ports and access

| Surface | Default bind | Auth model | Notes |
| --- | --- | --- | --- |
| HTTP Gateway (container) | `0.0.0.0:8081` | Browser session cookie + `X-Fizgig-Token` CSRF meta tag | Serves SPA, `/api/v1/*`, `/api/*`, `/ui-api/local/bundles`, and `/api/dataset-captioner/*`. |
| HTTP Gateway (common host mapping) | `127.0.0.1:8082` | Same as above | Commonly mapped `127.0.0.1:8082->8081/tcp` on the host. |
| MCP Server (`/mcp`, `/health`) | `0.0.0.0:8083` | `Authorization: Bearer <FIZGIG_PASSWORD>` + `FIZGIG_MCP_ALLOWED_HOSTS` | `/health` is unauthenticated; all `/mcp` requests require Bearer auth and DNS-rebinding host validation. |
| Vite dev / preview (local) | `127.0.0.1:5173` / `127.0.0.1:8084` | Stateless per-browser forwarding to Python gateway (opt-in loopback-only `PODLING_DEV_AUTOLOGIN=1`) | Loopback only; uses `FIZGIG_API_URL` (default `http://127.0.0.1:8082`, or `http://127.0.0.1:8081` under `just dev`). |
| Private `llama.rs` daemon (optional) | `127.0.0.1:8094` | Loopback only | Started per caption job when `FIZGIG_CAPTION_CONFIG` is set without `FIZGIG_CAPTION_URL`. |

Note the distinct URL environment variables:

- `FIZGIG_UPSTREAM_URL` (HTTP gateway -> external Fizgig, default `http://127.0.0.1:18081`)
- `FIZGIG_API_URL` (MCP server -> loopback HTTP gateway, default `http://127.0.0.1:8081`; requires `127.0.0.1`, `localhost`, or `::1`)
- `FIZGIG_API_URL` (Vite dev proxy -> target gateway, default `http://127.0.0.1:8082`)

## Data ownership and paths

| Container path | Environment variable | Owner / role |
| --- | --- | --- |
| `/datasets` | `FIZGIG_DATASET_ROOT` (captioning) / `FIZGIG_DATASETS_ROOT` (MCP) | Shared training images and `.txt` caption sidecars. Preserve both env vars. |
| `/workspace/output_loras` | `FIZGIG_OUTPUT_ROOT` | Trained LoRA outputs, checkpoints, and sample previews. |
| `/workspace/user_data` | `FIZGIG_USER_DATA` | `prefs.json`, `web_state.json`, training logs (`logs/`), and default caption state dir. |
| `/workspace/user_data/caption-jobs/jobs.sqlite3` | `FIZGIG_CAPTION_STATE` | Caption job metadata, drafts, previews, and daemon logs (owned by HTTP gateway). |
| `/etc/fizgig/models.json` | `FIZGIG_MODEL_CATALOG` | Declarative local model bundle catalog (version 1). |
| `/catalog` | `FIZGIG_MANIFEST_ROOT` | Upstream family manifest inventories (`<family>/inventory.json`). |
| `/models` | `FIZGIG_MODELS_ROOT` | Read-only local model weights resolved by `fizgig_local`. |

## Verification and testing

All automated suites run hermetically against temporary directories, fake HTTP workers, or Playwright-intercepted synthetic services. They never require GPUs, real datasets, credentials, or a running trainer.

With `just`: `just check` (includes `just check-contracts`), `just contracts`, `just test`, `just test-browser`, `just coverage`, `just build`, or `just smoke <mcp|webui> <url> <secret-file>` (requires an explicit authorized target). Native workspace commands:

### WebUI gate

```sh
(
  cd frontend
  bun run check
  bun run typecheck
  bun test
  bun run test
  bun run build
  bun run test:browser
)
```

### Python gate

```sh
(
  cd backend
  uv run --locked --extra mcp ruff format --check src tests tools
  uv run --locked --extra mcp ruff check src tests tools
  uv run --locked --extra mcp basedpyright
  uv run --locked --extra mcp python -m podling.api.contracts.export --check
  uv run --locked --extra mcp python -m unittest discover -s tests -v
)
```

## Active guides

- [Migration plan and compatibility register](plan.md)
- [Repository engineering guide](AGENTS.md)
- [WebUI engineering guide](frontend/AGENTS.md) and [WebUI README](frontend/README.md)
- [Python & MCP engineering guide](backend/AGENTS.md) and [Python README](backend/README.md)
- [Documentation index](docs/README.md)
- [Dataset captioning and catalog configuration](config/README.md)
