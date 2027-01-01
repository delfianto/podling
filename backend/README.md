# Podling Python Runtime, Gateway & MCP

The Python 3.12+ backend for Podling, pairing with [Fizgig](https://github.com/delfianto/container-builds/tree/main/images/fizgig). Source lives under `backend/src/podling/`, covering the Starlette WebUI HTTP gateway, the StreamableHTTP Model Context Protocol (MCP) server, the process supervisor, the SQLite-backed dataset captioning engine, hardware telemetry, and the offline model catalog CLI. Thin compatibility shims remain under `fizgig_mcp` and `fizgig_local`.

See [AGENTS.md](AGENTS.md) for the complete architecture, safety contracts, and quality gates.

## Directory Structure

```text
backend/
├── pyproject.toml                   # Package metadata (setuptools), direct runtime deps, --extra mcp, Ruff, Basedpyright
├── uv.lock                          # Locked dependencies (Python >=3.12)
├── src/
│   ├── podling/
│   │   ├── api/                     # HTTP gateway: app, dependencies, __main__, middleware/session, routes/{catalog,captioning,proxy,spa}
│   │   ├── mcp/                     # Stateful StreamableHTTP SSE MCP server: server, auth, api_bridge, elicitation, prompts, __main__, tools/{monitoring,training,datasets,catalog,prep,captioning,workbench}
│   │   ├── core/                    # Layered TOML settings/naming (settings.py), config (from_env), paths, redaction, errors
│   │   ├── domains/
│   │   │   ├── captioning/          # Strict models, SQLite repo, images, pipeline, no-clobber publishing, CaptionJobs service
│   │   │   ├── catalog/             # models.json v1 validator and atomic prefs.json applier
│   │   │   ├── datasets/            # Shared dataset path confinement, inspection, and atomic UTF-8 caption I/O
│   │   │   ├── telemetry/           # Single-flight telemetry cache & physical GPU index selection
│   │   │   └── training/            # Shared plan normalization, draft/schema validation, mutation outcomes & TrainingDomainService
│   │   ├── integrations/
│   │   │   ├── fizgig/              # Browser cookie forwarding, loopback service auth, HTTP client, schemas
│   │   │   ├── hardware/            # nvidia-smi & Linux CPU/hwmon probes
│   │   │   └── llama/               # Remote completion HTTP client & owned loopback daemon lifecycle
│   │   ├── runtime/                 # Supervisor, offline policy, catalog CLI, read-only smoke probes
│   │   └── caption_jobs.py          # Compatibility shim re-exporting podling.domains.captioning symbols
│   ├── fizgig_mcp/                  # Compatibility shims (webui, server, adapter, caption_jobs, supervise, smoke_test)
│   └── fizgig_local/                # Compatibility shims (catalog, offline, __main__)
├── tests/
│   ├── __init__.py
│   ├── unit/                        # test_core_config, test_catalog, test_runtime, test_telemetry, test_fizgig_client, test_captioning_*, test_llama_integration, test_manual_caption_separation, test_training_*, test_mutation_outcomes, test_datasets_domain
│   ├── integration/                 # test_webui, test_mcp, test_caption_jobs, test_caption_lifecycle, test_captioning_gateway, test_cross_interface_parity
│   └── contracts/                   # test_gateway_contracts, test_compatibility_surfaces
└── tools/
    ├── __init__.py
    └── smoke.py                     # Compatibility shim forwarding to podling.runtime.smoke.main_webui
```

Top-level smoke wrappers live at [`../scripts/smoke/mcp_smoke.py`](../scripts/smoke/mcp_smoke.py) and [`../scripts/smoke/webui_smoke.py`](../scripts/smoke/webui_smoke.py).

## Setup & Checks

Core runtime packages (`httpx2`, `pillow`, `pydantic`, `pyyaml`, `starlette`, `uvicorn`) are declared directly in `[project] dependencies`, allowing a gateway-only wheel install. Add `--extra mcp` (`mcp==2.3.0`) for the StreamableHTTP MCP server and the full test suite.

```sh
cd backend
uv sync --locked --extra mcp
uv run --locked --extra mcp ruff format --check src tests tools ../scripts/smoke
uv run --locked --extra mcp ruff check src tests tools ../scripts/smoke
uv run --locked --extra mcp basedpyright
uv run --locked --extra mcp python -m unittest discover -s tests -v
```

## Configuration (`config.toml`)

Copy `backend/config.example.toml` to `backend/config.toml` (gitignored) or `~/.config/podling/config.toml`, or point `PODLING_CONFIG` at an explicit TOML file. Precedence: explicit args / CLI flags > environment variables > `config.toml` > built-in defaults. The `[naming]` table controls LoRA naming (`lora_pattern`, default `"{family}_{dataset}"`) and regex trigger extraction (`trigger_regex`, default `"^[^_]+_(.+)$"`, with fallback to the full folder name when empty or unmatched).

```sh
uv run --locked --extra mcp python -m podling.core.settings --show
uv run --locked --extra mcp python -m podling.core.settings --dataset igo_kheren_natanya --family krea2
```

## Components

1. **HTTP Gateway (`podling.api.app`; `fizgig_mcp.webui` shim)** — Serves the compiled Vue bundle (`FIZGIG_WEBUI_DIST`), injects `<meta name="fizgig-token">`, proxies `/api/*` statelessly per browser session, enriches `/api/stats` with cached GPU/CPU telemetry, exposes `/api/v1/{captioning,datasets,training,system}/*` alongside legacy `/ui-api/local/bundles` and `/api/dataset-captioner/*` aliases (contracts exported to `../contracts/openapi.yaml` via `just contracts`), and owns `CaptionJobs` (single writer for `jobs.sqlite3`). Upstream Fizgig is reached via `FIZGIG_UPSTREAM_URL` (default `http://127.0.0.1:18081`).
2. **MCP Companion (`podling.mcp.server` + `podling.mcp.tools`; `fizgig_mcp.{server,adapter}` shims)** — Exposes 57 named tools (35 read, 22 write, preserving all 28 original tool names and read/write classifications) and 3 workflow prompts over stateful StreamableHTTP SSE at `/mcp` (plus unauthenticated `/health`), authenticated by `Authorization: Bearer <FIZGIG_PASSWORD>` and guarded by `FIZGIG_MCP_ALLOWED_HOSTS`. Calls the HTTP gateway over loopback (`FIZGIG_API_URL`, default `http://127.0.0.1:8081`). Supports MCP `report_progress` notifications (backed by Gateway `/api/v1/captioning/jobs/{job}/events` SSE for zero-polling batch captioning), two-way `ctx.elicit` confirmation on advisory warnings, and cooperative `llama.rs` VRAM yielding before training dispatch. See [AGENTS.md](AGENTS.md#4-actual-mcp-tool-surface-57-named-tools--3-workflow-prompts) for the full tool listing.
3. **Offline Catalog & Policy (`podling.domains.catalog.catalog`, `podling.runtime.{cli,offline}`; `fizgig_local` shims)** — Validates `models.json` (`version: 1`) against manifest inventories, file sizes, and safetensors header metadata (no tensor mapping, no SHA256 verification, no symlinking), and applies validated selections atomically to `prefs.json` via CLI (`python -m podling.runtime.cli apply` or `python -m fizgig_local apply`). `podling.runtime.offline` blocks non-loopback sockets inside Python workers when `FIZGIG_OFFLINE=1`.
4. **Supervisor (`podling.runtime.supervisor`; `fizgig_mcp.supervise` shim)** — Starts and reaps only `podling.api.app` and `podling.mcp.server`; Fizgig runs externally.

## Read-only smoke checks (authorized targets only)

```sh
uv run --locked --extra mcp python ../scripts/smoke/mcp_smoke.py --url "$MCP_URL" --token-file "$MCP_TOKEN_FILE"
uv run --locked --extra mcp python ../scripts/smoke/webui_smoke.py --url "$WEBUI_URL" --password-file "$WEBUI_PASSWORD_FILE"
```

Preserved compatibility invocations (`python -m fizgig_mcp.smoke_test` and `python tools/smoke.py`) call the same implementation in `podling.runtime.smoke`. The WebUI smoke probe expects an authorized target configured with `password_on is True` and `output_default == "/workspace/output_loras"`. Never print credential contents.

## Training dispatch checks

Both `start_training` and `queue_training` require a planner response with string lists for `problems` and `warnings`. Missing or malformed results, a failed validation, and outstanding issues prevent submission. For a held queue, the adapter checks the hold again after planning unless the caller supplied `allow_dispatch=true`. Other clients can still change the shared queue between the final check and the upstream add operation.
