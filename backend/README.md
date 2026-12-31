# Podling Python Runtime, Gateway & MCP

The Python 3.12+ backend for Podling, pairing with [Fizgig](https://github.com/delfianto/container-builds/tree/main/images/fizgig). It houses the Starlette WebUI HTTP gateway, the StreamableHTTP Model Context Protocol (MCP) server, the process supervisor, the SQLite-backed dataset captioning engine, and the offline model catalog CLI (`fizgig_local`).

See [AGENTS.md](AGENTS.md) for the complete architecture, safety contracts, and quality gates.

## Directory Structure

```text
backend/
├── pyproject.toml              # Package metadata (setuptools), Ruff, Basedpyright
├── uv.lock                     # Locked dependencies (Python >=3.12, --extra mcp)
├── src/
│   ├── fizgig_mcp/
│   │   ├── webui.py            # HTTP gateway: compiled SPA, stateless /api/* proxy, telemetry, /ui-api/local/bundles, /api/dataset-captioner/*
│   │   ├── server.py           # StreamableHTTP MCP server (/mcp + /health) with Bearer auth & DNS rebinding checks
│   │   ├── adapter.py          # Loopback FizgigAPI client and 28 named MCP tools
│   │   ├── caption_jobs.py     # SQLite batch captioning engine (llama.rs daemon or remote URL)
│   │   ├── supervise.py        # Process supervisor for webui and server only
│   │   └── smoke_test.py       # Read-only MCP protocol smoke probe
│   └── fizgig_local/
│       ├── catalog.py          # models.json v1 validator and atomic prefs.json applier
│       ├── offline.py          # FIZGIG_OFFLINE=1 audit hook and HF offline env flags
│       └── __main__.py         # CLI (`python -m fizgig_local list|validate|apply`)
├── tests/
│   ├── test_caption_jobs.py
│   ├── test_caption_lifecycle.py
│   ├── test_catalog.py
│   ├── test_gateway_contracts.py
│   ├── test_mcp.py
│   ├── test_runtime.py
│   └── test_webui.py
└── tools/
    ├── __init__.py
    └── smoke.py                # Read-only WebUI HTTP/auth smoke probe (`--url`, `--password-file`)
```

## Setup & Checks

`--extra mcp` (`mcp==2.3.0`, `pillow>=11`, `pyyaml>=6.0.3`) provides the MCP SDK and transitive runtime dependencies (`starlette`, `uvicorn`, `httpx2`, `pydantic`) required by both the gateway and MCP server.

```sh
cd backend
uv sync --locked --extra mcp
uv run --locked --extra mcp ruff format --check src tests tools
uv run --locked --extra mcp ruff check src tests tools
uv run --locked --extra mcp basedpyright
uv run --locked --extra mcp python -m unittest discover -s tests -v
```

## Components

1. **HTTP Gateway (`fizgig_mcp.webui`)** — Serves the compiled Vue bundle (`FIZGIG_WEBUI_DIST`), injects `<meta name="fizgig-token">`, proxies `/api/*` statelessly per browser session, enriches `/api/stats` with cached GPU/CPU telemetry, exposes `/ui-api/local/bundles`, and owns `/api/dataset-captioner/*` (`CaptionJobs`, single writer for `jobs.sqlite3`). Upstream Fizgig is reached via `FIZGIG_UPSTREAM_URL` (default `http://127.0.0.1:18081`).
2. **MCP Companion (`fizgig_mcp.server` + `fizgig_mcp.adapter`)** — Exposes 28 named tools over StreamableHTTP at `/mcp` (plus unauthenticated `/health`), authenticated by `Authorization: Bearer <FIZGIG_PASSWORD>` and guarded by `FIZGIG_MCP_ALLOWED_HOSTS`. Calls the HTTP gateway over loopback (`FIZGIG_API_URL`, default `http://127.0.0.1:8081`). Tool groups:
   - Status, telemetry, paths, logs: `get_status`, `get_gpu_stats`, `get_paths`, `get_logs`
   - Run history & outputs: `list_runs`, `get_run`, `get_run_loss`, `get_run_files`, `get_run_samples`, `list_outputs`
   - Queue: `list_queue`, `get_queue_item`, `start_queue`, `hold_queue`
   - Families, preflight & training control: `list_families`, `get_family`, `prepare_training`, `start_training`, `queue_training`, `pause_training`, `resume_training`, `stop_training`
   - Datasets & manual caption editing: `list_datasets`, `get_dataset_info`, `get_caption`, `set_caption`
   - Local catalog (read-only): `list_model_bundles`, `validate_model_bundle`
3. **Offline Catalog & Policy (`fizgig_local`)** — Validates `models.json` (`version: 1`) against manifest inventories, file sizes, and safetensors header metadata (no tensor mapping, no SHA256 verification, no symlinking), and applies validated selections atomically to `prefs.json` via CLI (`python -m fizgig_local apply`). `fizgig_local.offline` blocks non-loopback sockets inside Python workers when `FIZGIG_OFFLINE=1`.
4. **Supervisor (`fizgig_mcp.supervise`)** — Starts and reaps only `fizgig_mcp.webui` and `fizgig_mcp.server`; Fizgig runs externally.

## Read-only smoke checks (authorized targets only)

```sh
uv run --locked --extra mcp python -m fizgig_mcp.smoke_test --url "$MCP_URL" --token-file "$MCP_TOKEN_FILE"
uv run --locked --extra mcp python tools/smoke.py --url "$WEBUI_URL" --password-file "$WEBUI_PASSWORD_FILE"
```

`tools/smoke.py` expects an authorized target configured with `password_on is True` and `output_default == "/workspace/output_loras"`. Never print credential contents.

## Training dispatch checks

Both `start_training` and `queue_training` require a planner response with string lists for `problems` and `warnings`. Missing or malformed results, a failed validation, and outstanding issues prevent submission. For a held queue, the adapter checks the hold again after planning unless the caller supplied `allow_dispatch=true`. Other clients can still change the shared queue between the final check and the upstream add operation.
