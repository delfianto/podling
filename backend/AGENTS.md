# Python Runtime, Gateway & MCP Workspace Guide

This workspace houses Podling's Python 3.12+ backend: the Starlette HTTP WebUI gateway, the StreamableHTTP Model Context Protocol (MCP) companion, the process supervisor, the SQLite-backed dataset caption job engine, the offline model catalog resolver (`fizgig_local`), and read-only smoke probes.

Read [../AGENTS.md](../AGENTS.md) for cross-workspace rules and [../plan.md](../plan.md) for the migration tracker.

---

## 1. Technology Stack & Dependencies

| Layer | Technology | Details |
| :--- | :--- | :--- |
| **Python Runtime** | Python 3.12+ | Target version `py312` in `pyproject.toml`. |
| **Package Manager** | `uv` | Locked via `uv.lock`; use `uv sync --locked --extra mcp`. |
| **Dependencies (`--extra mcp`)** | `mcp==2.3.0`, `pillow>=11`, `pyyaml>=6.0.3` | `[project] dependencies` is currently empty. `--extra mcp` supplies both the MCP SDK and transitive runtime packages (`starlette`, `uvicorn`, `httpx2`, `pydantic`), so `--extra mcp` is required for the gateway, MCP server, and tests. |
| **MCP Transport** | StreamableHTTP (`stateless_http=True`, `json_response=True`) | `fizgig_mcp.server` serves `/mcp` (Bearer-authenticated) and `/health` (unauthenticated). It does **not** expose a `stdio` transport. |
| **Linter & Formatter** | Ruff | Configured in `pyproject.toml` (`[tool.ruff] target-version = "py312"`). |
| **Type Checker** | Basedpyright | Configured in `pyproject.toml` (`typeCheckingMode = "standard"`, `include = ["src", "tests"]`). |
| **Tests** | Python `unittest` | Standard discovery via `python -m unittest discover -s tests -v`. |
| **Network Policy** | `fizgig_local.offline` | Python `sys.addaudithook` loopback policy when `FIZGIG_OFFLINE=1` (default). Runtime policy only, not an OS/container sandbox. |

---

## 2. Directory Structure

```text
backend/
├── pyproject.toml                  # Build config (setuptools), Ruff, Basedpyright, dev group
├── uv.lock                         # Locked dependency tree
├── README.md                       # Human-readable backend overview
├── AGENTS.md                       # Backend architecture, tool surface & safety contracts
├── src/
│   ├── fizgig_mcp/
│   │   ├── webui.py                # Starlette HTTP gateway: SPA, CSRF meta, stateless /api/* proxy, /api/stats enrichment, /ui-api/local/bundles, /api/dataset-captioner/*
│   │   ├── server.py               # StreamableHTTP MCP entrypoint (/mcp + /health), BearerAuth, DNS rebinding checks
│   │   ├── adapter.py              # FizgigAPI loopback client & registration of all 28 named MCP tools
│   │   ├── caption_jobs.py         # SQLite-backed batch captioning engine (witness/distill/validate/format, llama daemon or remote URL, no-clobber apply)
│   │   ├── supervise.py            # Process supervisor launching ONLY fizgig_mcp.webui and fizgig_mcp.server
│   │   └── smoke_test.py           # Read-only MCP protocol smoke test against an authorized target
│   └── fizgig_local/
│       ├── catalog.py              # Manifest-backed models.json v1 validator & atomic prefs.json applier
│       ├── offline.py              # FIZGIG_OFFLINE=1 audit hook & HF offline environment flags
│       └── __main__.py             # CLI entrypoint (`python -m fizgig_local list|validate|apply`)
├── tests/
│   ├── test_caption_jobs.py        # Remote URL config and validated job sidecar preservation tests
│   ├── test_caption_lifecycle.py   # Stage ordering, cancellation, restart recovery, partial failure & apply rechecks
│   ├── test_catalog.py             # Manifest validation, safetensors header checks, CLI apply & offline policy tests
│   ├── test_gateway_contracts.py   # Proxy headers/cookies, SSE cursors, caption CSRF/limits, telemetry device & no-replay tests
│   ├── test_mcp.py                 # BearerAuth, 28-tool adapter behavior, planning, queue hold & atomic set_caption tests
│   ├── test_runtime.py             # Supervisor process-group reaping, offline flags & concurrent telemetry coalescing
│   └── test_webui.py               # SPA CSRF injection, auth rejection, local bundles & telemetry enrichment tests
└── tools/
    ├── __init__.py
    └── smoke.py                    # Read-only WebUI HTTP/auth smoke test (`--url`, `--password-file`)
```

---

## 3. Process Boundaries: Gateway vs. MCP Companion

- **Supervisor (`fizgig_mcp.supervise`)** starts and reaps **two** child process groups:
  1. `python -m fizgig_mcp.webui` — HTTP gateway (default `0.0.0.0:8081`).
  2. `python -m fizgig_mcp.server` — StreamableHTTP MCP server (default `0.0.0.0:8083`).
  It does **not** supervise Fizgig itself; Fizgig is an external service reached via `FIZGIG_UPSTREAM_URL` (default `http://127.0.0.1:18081`). If either child exits, the supervisor sends `SIGTERM` (escalating to `SIGKILL` after 25s) to both process groups and returns non-zero.
- **HTTP Gateway (`fizgig_mcp.webui`)**:
  - Serves compiled Vue assets from `FIZGIG_WEBUI_DIST` (`/opt/podling-webui` in Docker; code fallback `/opt/fizgig-webui`), injects `<meta name="fizgig-token" content="...">` on HTML responses, and sets immutable caching on `assets/`.
  - Proxies `/api/*` statelessly per request (clears shared `httpx.AsyncClient` cookies before and after each call so browser sessions never leak between users), preserves multiple `Set-Cookie` headers and binary bytes, and streams `/api/log` and `text/event-stream` responses without buffering.
  - Enriches `/api/stats` via `TelemetryCollector` (`nvidia-smi`, `/proc/stat`, `/sys/class/hwmon`) with single-flight locking, timeout fallback, and last-good retention. Updates `active_cuda_device` only after an accepted `/api/prefs` response (never on error or `ok: false`).
  - Serves `/ui-api/local/bundles` only after verifying the browser session against upstream `/api/state`.
  - Owns `/api/dataset-captioner/*` via `CaptionJobs` (the sole writer to `jobs.sqlite3`), enforcing upstream session check, CSRF token check, `application/json`, and an 8,192-byte request body cap on `POST` actions.
- **MCP Companion (`fizgig_mcp.server` + `fizgig_mcp.adapter`)**:
  - Enforces constant-time `BearerAuth` (`Authorization: Bearer <token>`, sourced from `FIZGIG_PASSWORD` or `FIZGIG_AUTH_FILE`, default `/run/secrets/FIZGIG_PASSWORD`) on all requests except `/health`.
  - Enables DNS rebinding protection using `FIZGIG_MCP_ALLOWED_HOSTS` (default `localhost:*,127.0.0.1:*,fizgig:*`).
  - Connects to the HTTP gateway via `FIZGIG_API_URL` (default `http://127.0.0.1:8081`); non-loopback hosts are rejected (`127.0.0.1`, `localhost`, `::1` only). Uses `trust_env=False`, an 8 MiB response cap, and secret redaction.
  - Because the gateway and MCP server run in separate OS processes, Python locks (`auth_lock`, `mutation_lock`, `gpu_lock`) only serialize calls within their own process.

---

## 4. Actual MCP Tool Surface (28 Named Tools)

Verified against `create_server(...).list_tools()` in `src/fizgig_mcp/adapter.py`. There is no raw/arbitrary HTTP request tool.

- **Status, Telemetry, Paths & Logs (4 read):**
  `get_status`, `get_gpu_stats`, `get_paths`, `get_logs`
- **Run History & Outputs (6 read):**
  `list_runs`, `get_run`, `get_run_loss`, `get_run_files`, `get_run_samples`, `list_outputs`
- **Shared Queue (2 read, 2 write):**
  `list_queue`, `get_queue_item`, `start_queue`, `hold_queue`
- **Families, Preflight & Training Control (3 read, 5 write):**
  `list_families`, `get_family`, `prepare_training`, `start_training`, `queue_training`, `pause_training`, `resume_training`, `stop_training`
- **Datasets & Manual Caption Editing (3 read, 1 write):**
  `list_datasets`, `get_dataset_info`, `get_caption`, `set_caption`
- **Local Model Catalog (2 read):**
  `list_model_bundles`, `validate_model_bundle`

*Note:* Applying catalog bundles to `prefs.json` is CLI-only (`python -m fizgig_local apply`) and is intentionally **not** exposed as an MCP write tool.

---

## 5. Safety & Storage Contracts

### 5.1 Training Dispatch & Queue Safety
- Both `start_training` and `queue_training` require a planner response with string lists for `problems` and `warnings`. Missing or malformed results, `ok != true` without problems, or any outstanding problem/warning prevent submission.
- `queue_training` rejects adding to an unheld queue unless `allow_dispatch=true`, and rechecks the queue hold after planning when `allow_dispatch=false`. Other clients can still modify the shared queue between the final read and upstream `queue/add`.
- On timeout, disconnect, or transport failure during `FizgigAPI.request()`, the call fails immediately with an uncertain-outcome message instructing the caller to read status before retrying; mutating requests are never automatically replayed.

### 5.2 Dataset Captioning vs. Manual Caption Editing
- **Batch caption jobs (`fizgig_mcp.caption_jobs`)** read `FIZGIG_DATASET_ROOT` (default `/datasets`), `FIZGIG_CAPTION_CONFIG`, `FIZGIG_CAPTION_STATE` (default `/workspace/user_data/caption-jobs/jobs.sqlite3`), `FIZGIG_CAPTION_RUNNER` (default `llama`), and optional `FIZGIG_CAPTION_URL`. Generation, preview (capped at 12 rows in status), and explicit apply are separate steps. Apply rechecks source identity stamps, unique case-folded stems, and sidecar absence, then writes sibling temporary files with exclusive creation (no-clobber — never overwrites existing sidecars).
- **Manual MCP `set_caption`** reads `FIZGIG_DATASETS_ROOT` (default `/datasets`), enforces path confinement and the 65,536-byte UTF-8 limit, refuses symlink targets, and intentionally replaces one approved `.txt` sidecar atomically via a `.caption-*` sibling temporary file and `os.replace`.

### 5.3 Offline Catalog Hydration (`fizgig_local`)
- Reads `FIZGIG_MODEL_CATALOG` (default `/etc/fizgig/models.json`, `version: 1`) against `FIZGIG_MANIFEST_ROOT` (`/catalog`), `FIZGIG_MODELS_ROOT` (`/models`), and configured `external_roots`.
- Enforces relative path confinement (`inside()`), checks exact file `size_bytes` when recorded in the manifest, and reads only the safetensors 8-byte little-endian header length (`<= 64 MiB`) and JSON tensor metadata without mapping tensor payloads.
- Rejects Krea 2 text encoders with `I8` dtype, Anima assets with `I8`/`U8` dtypes, and SDXL checkpoints missing `conditioner.embedders.*` tensors. It does **not** verify SHA256 checksums or symlink weights into `/workspace/models`.
- `Catalog.apply()` preflights all requested bundles (at most one per family), clears stale optional keys for newly selected families, preserves unrelated preferences, and writes `prefs.json` atomically (plus optional `--initialize-state` for `web_state.json`).

### 5.4 Offline Runtime Policy (`fizgig_local.offline`)
- When `FIZGIG_OFFLINE` defaults to `"1"`, `install()` sets `HF_HUB_OFFLINE=1`, `TRANSFORMERS_OFFLINE=1`, `HF_DATASETS_OFFLINE=1`, and `HF_HUB_DISABLE_TELEMETRY=1`, and adds a `sys.addaudithook` rejecting non-loopback `socket.getaddrinfo` and `socket.connect` calls. Setting `FIZGIG_OFFLINE=0` disables it. It is an in-process Python runtime policy, not an OS or container sandbox.

---

## 6. Development & Quality Gates

```sh
cd backend

# 1. Install locked environment (required extra supplies gateway + MCP runtime)
uv sync --locked --extra mcp

# 2. Formatting, lint & static typecheck
uv run --locked --extra mcp ruff format --check src tests tools
uv run --locked --extra mcp ruff check src tests tools
uv run --locked --extra mcp basedpyright

# 3. Full unit & integration test suite (hermetic, no GPU/live services)
uv run --locked --extra mcp python -m unittest discover -s tests -v
```

### Read-only live smoke checks (authorized targets only)

Verify deployment assumptions before running `tools/smoke.py`: it asserts `password_on is True` and `output_default == "/workspace/output_loras"` on `/api/prefs`. Never print secret contents.

```sh
uv run --locked --extra mcp python -m fizgig_mcp.smoke_test --url "$MCP_URL" --token-file "$MCP_TOKEN_FILE"
uv run --locked --extra mcp python tools/smoke.py --url "$WEBUI_URL" --password-file "$WEBUI_PASSWORD_FILE"
```

---

## 7. Git & Documentation Rules

- Make strictly local Conventional Commits on `main`. Never push without explicit user instruction.
- Update this guide, `README.md`, and the applicable root docs in the same commit whenever MCP tools, routes, CLI flags, environment variables, or catalog rules change.
