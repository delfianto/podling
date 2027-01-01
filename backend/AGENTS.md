# Python Runtime, Gateway & MCP Workspace Guide

This workspace houses Podling's Python 3.12+ backend under `backend/src/podling/`: the Starlette HTTP WebUI gateway, the StreamableHTTP Model Context Protocol (MCP) companion, the process supervisor, the SQLite-backed dataset caption job engine, the offline model catalog resolver, hardware telemetry collection, and read-only smoke probes. Thin compatibility shims remain under `fizgig_mcp` and `fizgig_local` for external entry points and legacy imports.

Read [../AGENTS.md](../AGENTS.md) for cross-workspace rules and [../plan.md](../plan.md) for the migration tracker.

---

## 1. Technology Stack & Dependencies

| Layer | Technology | Details |
| :--- | :--- | :--- |
| **Python Runtime** | Python 3.12+ | Target version `py312` in `pyproject.toml`. |
| **Package Manager** | `uv` | Locked via `uv.lock`; use `uv sync --locked --extra mcp` for the full backend and test suite. |
| **Core Dependencies (`[project] dependencies`)** | `httpx2>=2.18.1`, `pillow>=11`, `pydantic>=2.14.4`, `pyyaml>=6.0.3`, `starlette>=1.10.0`, `uvicorn>=0.57.0` | Directly declared so a **gateway-only wheel** (`podling-*.whl`) can import `podling.api.app`, `podling.caption_jobs`, `podling.domains.catalog.catalog`, `podling.runtime.{cli,offline,smoke,supervisor}`, `fizgig_mcp.{webui,caption_jobs}`, and `fizgig_local.catalog` without `mcp` installed. |
| **Optional Extra (`--extra mcp`)** | `mcp==2.3.0`, `pillow>=11`, `pyyaml>=6.0.3` | Required for the StreamableHTTP MCP server (`podling.mcp.*` / `fizgig_mcp.{server,adapter}`), MCP smoke probes, and the full test suite. |
| **MCP Transport** | Stateful StreamableHTTP SSE (`stateless_http=False`, `json_response=False`) | `podling.mcp.server` (`fizgig_mcp.server` shim) serves `/mcp` (Bearer-authenticated, supporting `report_progress` SSE notifications, `ctx.elicit` two-way confirmation, and workflow prompts) and `/health` (unauthenticated). It does **not** expose a `stdio` transport. |
| **Linter & Formatter** | Ruff | Configured in `pyproject.toml` (`[tool.ruff] target-version = "py312"`). |
| **Type Checker** | Basedpyright | Configured in `pyproject.toml` (`typeCheckingMode = "standard"`, `include = ["src", "tests", "tools"]`). |
| **Tests** | Python `unittest` | Nested discovery across `tests/{unit,integration,contracts}/` via `python -m unittest discover -s tests -v`. |
| **Network Policy** | `podling.runtime.offline` (`fizgig_local.offline` shim) | Python `sys.addaudithook` loopback policy when `FIZGIG_OFFLINE=1` (default). Runtime policy only, not an OS/container sandbox. |

---

## 2. Directory Structure

```text
backend/
├── pyproject.toml                       # Build config (setuptools), direct deps, --extra mcp, Ruff, Basedpyright
├── uv.lock                              # Locked dependency tree
├── README.md                            # Human-readable backend overview
├── AGENTS.md                            # Backend architecture, tool surface & safety contracts
├── src/
│   ├── podling/
│   │   ├── api/                         # Starlette HTTP gateway: app, dependencies, __main__, middleware/session, routes/{catalog,captioning,proxy,spa}
│   │   ├── mcp/                         # Stateful StreamableHTTP SSE MCP server: server, auth, api_bridge, elicitation, prompts, __main__, tools/{monitoring,training,datasets,catalog,prep,captioning,workbench}
│   │   ├── core/                        # Layered TOML settings & naming (settings.py), typed config (from_env), paths, redaction, domain errors
│   │   ├── domains/
│   │   │   ├── captioning/              # Strict models, SQLite repository, images, pipeline, no-clobber publishing, CaptionJobs service
│   │   │   ├── catalog/                 # Manifest-backed models.json v1 validator & atomic prefs.json applier
│   │   │   ├── datasets/                # Shared dataset path confinement/normalization, inspection, shot-balance audit, pagination, and atomic UTF-8 caption I/O
│   │   │   ├── telemetry/               # Single-flight telemetry cache & physical GPU index selection
│   │   │   └── training/                # Shared plan normalization, preset/default hydration, draft/schema validation, mutation outcomes & TrainingDomainService
│   │   ├── integrations/
│   │   │   ├── fizgig/                  # Stateless browser forwarding vs loopback FizgigServiceAuth, HTTP client, schemas
│   │   │   ├── hardware/                # nvidia-smi & Linux CPU/hwmon probes
│   │   │   └── llama/                   # Remote health/completion HTTP client & owned loopback daemon lifecycle
│   │   ├── runtime/                     # Process supervisor, offline audit hook, catalog CLI, read-only smoke probes
│   │   └── caption_jobs.py              # Compatibility shim re-exporting podling.domains.captioning symbols
│   ├── fizgig_mcp/                      # Compatibility shims (webui, server, adapter, caption_jobs, supervise, smoke_test)
│   └── fizgig_local/                    # Compatibility shims (catalog, offline, __main__)
├── tests/
│   ├── __init__.py
│   ├── unit/                            # test_core_config, test_catalog, test_runtime, test_telemetry, test_fizgig_client, test_captioning_*, test_llama_integration, test_manual_caption_separation, test_training_*, test_mutation_outcomes, test_datasets_domain
│   ├── integration/                     # test_webui, test_mcp, test_caption_jobs, test_caption_lifecycle, test_captioning_gateway, test_cross_interface_parity
│   └── contracts/                       # test_gateway_contracts, test_compatibility_surfaces
└── tools/
    ├── __init__.py
    └── smoke.py                         # Compatibility shim forwarding to podling.runtime.smoke.main_webui
```

Explicit top-level smoke wrappers live in [`../scripts/smoke/mcp_smoke.py`](../scripts/smoke/mcp_smoke.py) and [`../scripts/smoke/webui_smoke.py`](../scripts/smoke/webui_smoke.py).

---

## 3. Process Boundaries: Gateway vs. MCP Companion

- **Supervisor (`python -m podling.runtime.supervisor`; `fizgig_mcp.supervise` shim)** starts and reaps **two** child process groups:
  1. `python -m podling.api.app` — HTTP gateway (default `0.0.0.0:8081`).
  2. `python -m podling.mcp.server` — StreamableHTTP MCP server (default `0.0.0.0:8083`).
  It does **not** supervise Fizgig itself; Fizgig is an external service reached via `FIZGIG_UPSTREAM_URL` (default `http://127.0.0.1:18081`). If either child exits, the supervisor sends `SIGTERM` (escalating to `SIGKILL` after 25s) to both process groups and returns non-zero.
- **HTTP Gateway (`podling.api.app`; `fizgig_mcp.webui` shim)**:
  - Serves compiled Vue assets from `FIZGIG_WEBUI_DIST` (`/opt/podling-webui` in Docker; code fallback `/opt/fizgig-webui`), injects `<meta name="fizgig-token" content="...">` on HTML responses, and sets immutable caching on `assets/`.
  - Proxies `/api/*` statelessly per request via `podling.api.middleware.session` and `podling.integrations.fizgig.authentication` (clears shared `httpx.AsyncClient` cookies before and after each call so browser sessions never leak between users), preserves multiple `Set-Cookie` headers and binary bytes, and streams `/api/log` and `text/event-stream` responses without buffering.
  - Enriches `/api/stats` via `TelemetryCollector` (`podling.domains.telemetry.collector` + `podling.integrations.hardware.{nvidia_smi,linux_cpu}`) with single-flight locking, timeout fallback, and last-good retention. Updates `active_cuda_device` only after an accepted `/api/prefs` response (never on error or `ok: false`).
  - Serves `/ui-api/local/bundles` only after verifying the browser session against upstream `/api/state`.
  - Owns `/api/dataset-captioner/*` and `/api/v1/captioning/*` (including `/api/v1/captioning/jobs/{job}/events` SSE stream) via `CaptionJobs` (the sole writer to `jobs.sqlite3`), enforcing upstream session check, CSRF token check, `application/json`, and an 8,192-byte request body cap on `POST` actions.
  - Ordered route table keeps `/api/v1/{system,datasets,training,captioning}/*`, `/ui-api/local/bundles`, and `/api/dataset-captioner/*` ahead of generic `/api/{rest:path}`, with the SPA fallback `/{rest:path}` last. Owned API contracts are defined in `podling/api/contracts/{schemas,openapi,ts_codegen,export}.py` and exported to `../contracts/openapi.yaml` and `../frontend/src/contracts/generated/openapi.ts` (`just contracts` / `just check-contracts`).
- **MCP Companion (`podling.mcp.server` + `podling.mcp.tools`; `fizgig_mcp.{server,adapter}` shims)**:
  - Enforces constant-time `BearerAuth` (`Authorization: Bearer <token>`, sourced from `FIZGIG_PASSWORD` or `FIZGIG_AUTH_FILE`, default `/run/secrets/FIZGIG_PASSWORD`) on all requests except `/health`.
  - Enables DNS rebinding protection using `FIZGIG_MCP_ALLOWED_HOSTS` (default `localhost:*,127.0.0.1:*,fizgig:*`).
  - Connects to the HTTP gateway via `FIZGIG_API_URL` (default `http://127.0.0.1:8081`); non-loopback hosts are rejected (`127.0.0.1`, `localhost`, `::1` only). Uses `trust_env=False`, an 8 MiB response cap, and secret redaction via `podling.integrations.fizgig.client.FizgigAPI` and `podling.mcp.api_bridge.McpApiBridge`.
  - Because the gateway and MCP server run in separate OS processes, Python locks (`auth_lock`, `mutation_lock`, `gpu_lock`) only serialize calls within their own process.

---

## 4. Actual MCP Tool Surface (57 Named Tools + 3 Workflow Prompts)

Verified against `create_server(...).list_tools()` and locked by SHA-256 digest in `tests/contracts/test_compatibility_surfaces.py` (preserving all 28 original tool names and read/write classifications). There is no raw/arbitrary HTTP request tool.

- **Status, Telemetry, Paths & Logs (`tools/monitoring.py`, 4 read):**
  `get_status`, `get_gpu_stats`, `get_paths`, `get_logs`
- **Run History & Outputs (`tools/monitoring.py`, 6 read):**
  `list_runs`, `get_run`, `get_run_loss`, `get_run_files`, `get_run_samples`, `list_outputs`
- **Shared Queue & Live Control (`tools/training.py`, 2 read, 7 write):**
  `list_queue`, `get_queue_item`, `start_queue`, `hold_queue`, `remove_queue_item`, `move_queue_item`, `trigger_run_action`, `set_sample_override`, `set_active_gpu`
- **Families, Preset Hydration, Preflight & Training Control (`tools/training.py`, 5 read, 5 write):**
  `list_families`, `get_family`, `list_training_presets`, `build_training_config`, `prepare_training`, `start_training` (optional `confirm_warnings` + two-way `ctx.elicit`), `queue_training` (optional `confirm_warnings` + two-way `ctx.elicit`), `pause_training`, `resume_training`, `stop_training`
- **Dataset Image Prep (`tools/prep.py`, 4 read, 2 write):**
  `get_prep_options`, `preview_dataset_prep`, `configure_face_detector`, `test_face_detection` (base64 stripped), `start_dataset_prep` (streaming progress when `wait=True`, keeps `originals/` by default), `get_prep_status`
- **Batch Captioning & Cooperative `llama.rs` (`tools/captioning.py`, 4 read, 4 write):**
  `list_caption_presets`, `start_caption_job` (subscribes to Gateway SSE `/events` when `wait=True`), `get_caption_job`, `get_latest_caption_job`, `cancel_caption_job`, `apply_caption_job`, `get_caption_daemon_status`, `yield_caption_daemon_vram`
- **Datasets, Shot-Balance Audit & Captions (`tools/datasets.py`, 6 read, 3 write):**
  `list_datasets`, `get_dataset_info`, `get_caption`, `set_caption`, `list_captions`, `audit_dataset_shot_balance`, `check_trigger_tokens`, `bulk_affix_captions` (`dry_run=True` default), `bulk_replace_captions` (`dry_run=True` default)
- **Workbench Metadata & Block Studio (`tools/workbench.py`, 2 read, 1 write):**
  `inspect_checkpoint_metadata`, `get_lora_block_layout`, `save_block_weighted_lora`
- **Local Model Catalog (`tools/catalog.py`, 2 read):**
  `list_model_bundles`, `validate_model_bundle`
- **Workflow Prompts (`prompts.py`, 3 prompts):**
  `character_lora_end_to_end`, `caption_and_audit_dataset`, `inspect_and_tune_lora_blocks`

*Note:* Applying catalog bundles to `prefs.json` is CLI-only (`python -m podling.runtime.cli apply` or `python -m fizgig_local apply`) and is intentionally **not** exposed as an MCP write tool.

---

## 5. Safety & Storage Contracts

### 5.1 Training Dispatch & Queue Safety
- Both `start_training` and `queue_training` require a planner response with string lists for `problems` and `warnings` (normalized once via `podling.domains.training.validation.normalize_plan_response`). Missing or malformed results, `ok != true` without problems, or any outstanding problem/warning prevent submission.
- `queue_training` rejects adding to an unheld queue unless `allow_dispatch=true`, and rechecks the queue hold after planning when `allow_dispatch=false`. `mutation_lock` serializes calls only within the MCP OS process; other clients (browser or external) can still modify the shared queue between the final read and upstream `queue/add` until upstream Fizgig offers an atomic conditional add protocol.
- On timeout, disconnect, or transport failure during `FizgigAPI.request()`, the call fails immediately with an uncertain-outcome message instructing the caller to read status before retrying; mutating requests are never automatically replayed.

### 5.2 Dataset Captioning vs. Manual Caption Editing
- **Batch caption jobs (`podling.domains.captioning.service.CaptionJobs`; `podling.caption_jobs` and `fizgig_mcp.caption_jobs` shims)** read `FIZGIG_DATASET_ROOT` (default `/datasets`), `FIZGIG_CAPTION_CONFIG`, `FIZGIG_CAPTION_STATE` (default `/workspace/user_data/caption-jobs/jobs.sqlite3`), `FIZGIG_CAPTION_RUNNER` (default `llama`), optional `FIZGIG_CAPTION_URL` (e.g. unified `llama.rs 0.4.x` daemon `http://127.0.0.1:8090`), and `FIZGIG_CAPTION_UNLOAD_ON_FINISH` (default `1`). When connected to a `llama.rs 0.4.x` daemon, jobs validate preset models/vision capabilities against `/api/profiles`, run distinct-model witness stages in parallel when `/api/runtime` reports `max_loaded_models >= 2`, and best-effort `POST /api/unload` used profiles on exit. Generation (`pipeline.py`), preview (capped at 12 rows in status), and sidecar publishing (`publishing.py`) are cleanly separated. Jobs default to zero-swap contiguous model-group execution (`batch_size=0`, optional `1..1000` outer chunking) with per-GPU multi-slot concurrency (`parallel_requests`, default `2`, `1..8` on `llama.rs` daemons) and per-slot SQLite witness persistence (`record_witness_slot`). Consecutive same-model stages fuse into one resident worker group, unloading finished models cooperatively between groups; when `auto_apply_variant` is set, completed images stream `.txt` sidecars immediately as the final group finishes each image. Interrupted, cancelled, or failed jobs resume via `POST /api/v1/captioning/jobs/{job}/resume` (optionally upgrading `parallel_requests` and `auto_apply_variant`). Both explicit `/apply` and streaming auto-apply recheck source identity stamps, unique case-folded stems, and sidecar absence, then write sibling temporary files with exclusive creation (no-clobber — never overwrites existing sidecars).
- **Manual MCP `set_caption`** reads `FIZGIG_DATASETS_ROOT` (default `/datasets`), enforces path confinement and the 65,536-byte UTF-8 limit, refuses symlink targets, and intentionally replaces one approved `.txt` sidecar atomically via a `.caption-*` sibling temporary file and `os.replace`.

### 5.3 Offline Catalog Hydration (`podling.domains.catalog.catalog`; `fizgig_local.catalog` shim)
- Reads `FIZGIG_MODEL_CATALOG` (default `/etc/fizgig/models.json`, `version: 1`) against `FIZGIG_MANIFEST_ROOT` (`/catalog`), `FIZGIG_MODELS_ROOT` (`/models`), and configured `external_roots`.
- Enforces relative path confinement (`resolve_inside_root`), checks exact file `size_bytes` when recorded in the manifest, and reads only the safetensors 8-byte little-endian header length (`<= 64 MiB`) and JSON tensor metadata without mapping tensor payloads.
- Rejects Krea 2 text encoders with `I8` dtype, Anima assets with `I8`/`U8` dtypes, and SDXL checkpoints missing `conditioner.embedders.*` tensors. It does **not** verify SHA256 checksums or symlink weights into `/workspace/models`.
- `Catalog.apply()` preflights all requested bundles (at most one per family), clears stale optional keys for newly selected families, preserves unrelated preferences, and writes `prefs.json` atomically (plus optional `--initialize-state` for `web_state.json`).

### 5.4 Offline Runtime Policy (`podling.runtime.offline`; `fizgig_local.offline` shim)
- When `FIZGIG_OFFLINE` defaults to `"1"`, `install()` sets `HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1`, `HF_DATASETS_OFFLINE=1`, and `HF_HUB_DISABLE_TELEMETRY=1`, and adds a `sys.addaudithook` rejecting non-loopback `socket.getaddrinfo` and `socket.connect` calls. Setting `FIZGIG_OFFLINE=0` disables it. It is an in-process Python runtime policy, not an OS or container sandbox.

### 5.5 Layered TOML Configuration & Naming (`podling.core.settings`)
- Search order: explicit `config_path` -> `PODLING_CONFIG` -> `./config.toml` -> `backend/config.toml` -> `$XDG_CONFIG_HOME/podling/config.toml` (`~/.config/podling/config.toml`) -> built-in defaults. Existing `FIZGIG_*` env vars override TOML values cleanly.
- Copy `backend/config.example.toml` (generic defaults, zero host paths) to gitignored `backend/config.toml` with minimal overrides only. Never store passwords/secrets in TOML (`[server].auth_file` stores only the secret file path).
- When `environ` is explicitly supplied to `load_backend_config(environ=...)` / `*.from_env(environ)`, automatic file discovery is disabled unless `PODLING_CONFIG` or `allow_file_discovery=True` is set, keeping tests hermetic from operator `backend/config.toml`.
- `[naming]` defines `lora_pattern` (default `"{family}_{dataset}"`, placeholders `{family}`, `{dataset}`, `{trigger}`), `trigger_regex` (default `"^[^_]+_(.+)$"`), `trigger_group` (default `1`), and `trigger_template` (default `"{match}"`), backing `suggest_lora_name`, `CaptionJobs.start` (when `trigger` is omitted), and `recommend_training_params` (when `trigger` is empty).

---

## 6. Development & Quality Gates

```sh
cd backend

# 1. Install locked environment (--extra mcp required for MCP server + full tests)
uv sync --locked --extra mcp

# 2. Formatting, lint & static typecheck
uv run --locked --extra mcp ruff format --check src tests tools ../scripts/smoke
uv run --locked --extra mcp ruff check src tests tools ../scripts/smoke
uv run --locked --extra mcp basedpyright

# 3. Full unit, integration & contract suite (hermetic, no GPU/live services)
uv run --locked --extra mcp python -m unittest discover -s tests -v
```

### Read-only live smoke checks (authorized targets only)

Verify deployment assumptions before running the WebUI smoke check: it asserts `password_on is True` and `output_default == "/workspace/output_loras"` on `/api/prefs`. Never print secret contents.

```sh
# Primary wrappers
uv run --locked --extra mcp python ../scripts/smoke/mcp_smoke.py --url "$MCP_URL" --token-file "$MCP_TOKEN_FILE"
uv run --locked --extra mcp python ../scripts/smoke/webui_smoke.py --url "$WEBUI_URL" --password-file "$WEBUI_PASSWORD_FILE"

# Preserved compatibility entry points
uv run --locked --extra mcp python -m fizgig_mcp.smoke_test --url "$MCP_URL" --token-file "$MCP_TOKEN_FILE"
uv run --locked --extra mcp python tools/smoke.py --url "$WEBUI_URL" --password-file "$WEBUI_PASSWORD_FILE"
```

---

## 7. Git & Documentation Rules

- Make strictly local Conventional Commits on `main`. Never push without explicit user instruction.
- Update this guide, `README.md`, and the applicable root docs in the same commit whenever MCP tools, routes, CLI flags, environment variables, or catalog rules change.
