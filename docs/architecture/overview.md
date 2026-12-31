# Podling Architecture Overview

Podling is a two-workspace monorepo shipping a single container image that fronts **Fizgig** (the external GPU training engine) and optional **`llama.rs`** captioning inference.

## System boundaries and data flow

```text
                        ┌──────────────────────────────────────────────┐
                        │            Podling Container                 │
                        │      (python -m podling.runtime.supervisor)  │
                        │                                              │
Browser ───────────────►│  HTTP Gateway (:8081)                        │
(cookie + X-Fizgig-Token│  ├─ Static Vue SPA (/opt/podling-webui)      │
                        │  ├─ /api/v1/* owned routes (OpenAPI 3.1)     │
                        │  ├─ Stateless /api/* proxy + /api/log SSE    │───────► External Fizgig
                        │  ├─ /api/stats (nvidia-smi + /proc/stat)     │         (FIZGIG_UPSTREAM_URL,
                        │  ├─ /ui-api/local/bundles (alias)            │          default 127.0.0.1:18081)
                        │  └─ /api/dataset-captioner/* (alias)         │
                        │        │  (CaptionJobs)                      │
                        │        ├─► SQLite: jobs.sqlite3              │
                        │        └─► llama.rs daemon (:8094 loopback)  │
                        │            or remote FIZGIG_CAPTION_URL      │
                        │                                              │
MCP Client ────────────►│  MCP Server (:8083)                          │
(Bearer FIZGIG_PASSWORD)│  ├─ /mcp (StreamableHTTP, 28 named tools)    │
                        │  ├─ /health (unauthenticated probe)          │
                        │  └─ FizgigAPI ───────────────────────────────┼──► Loopback Gateway
                        │      (FIZGIG_API_URL: 127.0.0.1:8081)        │    (http://127.0.0.1:8081)
                        └──────────────────────────────────────────────┘
```

## Process ownership

| Component | Owner | Responsibilities |
| --- | --- | --- |
| Browser SPA (`frontend/`) | Podling | User workflows (`Cockpit`, `Composer`, `Datasets`, `Workbench`, `System`), draft-vs-live isolation, schema-driven forms, virtualized dataset grids, and client-side validation. |
| HTTP Gateway (`podling.api.app`) | Podling | Compiled asset delivery, CSRF meta injection, per-request stateless cookie proxying, SSE streaming, cached GPU/CPU telemetry enrichment, owned `/api/v1/*` routes (with `/ui-api/local/bundles`, `/api/dataset-captioner/*`, and `/api/plan` compatibility aliases), and sole ownership of batch caption jobs (`CaptionJobs` -> `jobs.sqlite3`). (`fizgig_mcp.webui` remains a compatibility shim.) |
| MCP Companion (`podling.mcp.server`) | Podling | StreamableHTTP endpoint (`/mcp`) with Bearer auth and DNS-rebinding host checks, 28 named tools, loopback service login to the HTTP gateway, preflight plan validation via `podling.domains.training`, queue-hold checks, and atomic manual `set_caption` edits via `podling.domains.datasets`. (`fizgig_mcp.{server,adapter}` remain compatibility shims.) |
| Supervisor (`podling.runtime.supervisor`) | Podling | Launches and reaps only the HTTP gateway (`podling.api.app`) and MCP companion (`podling.mcp.server`) as separate OS process groups. Terminates both groups if either exits. (`fizgig_mcp.supervise` remains a compatibility shim.) |
| Local catalog & policy (`podling.domains.catalog` / `podling.runtime`) | Podling | CLI preflight (`list`, `validate`, `apply`) for `models.json` v1 against `/catalog` and `/models` without loading tensors, plus `FIZGIG_OFFLINE=1` Python audit hook. (`fizgig_local` remains a compatibility shim.) |
| Owned API contracts (`contracts/`) | Podling | Deterministic OpenAPI 3.1.0 schema ([`contracts/openapi.yaml`](../../contracts/openapi.yaml)), generated TypeScript types (`frontend/src/contracts/generated/openapi.ts`), Zod runtime validators, and anonymized shared fixtures (`contracts/fixtures/`). |
| Training engine & shared queue | Fizgig (external) | Active training subprocesses, checkpoint writing, live run state, and shared queue execution. |
| Caption inference | `llama.rs` (optional) | Multi-stage vision/text completions via either a private loopback `llama daemon` spawned per job or an external HTTP endpoint (`FIZGIG_CAPTION_URL`). |

## Shared mounts

| Path | Env var(s) | Access pattern |
| --- | --- | --- |
| `/datasets` | `FIZGIG_DATASET_ROOT` (captioning), `FIZGIG_DATASETS_ROOT` (MCP) | Training images and `.txt` sidecars. Both batch no-clobber apply and manual atomic `set_caption` target this root. |
| `/workspace/output_loras` | `FIZGIG_OUTPUT_ROOT` | Trained outputs, checkpoints, and preview samples. |
| `/workspace/user_data` | `FIZGIG_USER_DATA`, `FIZGIG_CAPTION_STATE` | `prefs.json`, `web_state.json`, `logs/`, and `caption-jobs/jobs.sqlite3`. |
| `/etc/fizgig/models.json` | `FIZGIG_MODEL_CATALOG` | Declarative local model bundle catalog (version 1). |
| `/catalog` and `/models` | `FIZGIG_MANIFEST_ROOT`, `FIZGIG_MODELS_ROOT` | Read-only family inventories and local model weight files. |

## Authentication and session isolation

1. **Browser sessions** flow through the HTTP gateway statelessly. `podling.api.app` clears cookies on its shared `httpx.AsyncClient` before and after every upstream call so cookies never bleed between anonymous and authenticated browsers. `<meta name="fizgig-token">` is injected per HTML response and forwarded via `X-Fizgig-Token`.
2. **MCP service authentication** uses constant-time `Authorization: Bearer <token>` (`FIZGIG_PASSWORD` or `FIZGIG_AUTH_FILE`) plus `FIZGIG_MCP_ALLOWED_HOSTS`. `FizgigAPI` performs its own loopback login to `FIZGIG_API_URL` (`127.0.0.1`, `localhost`, or `::1` only).
3. **Local Vite development proxy** (`frontend/server/fizgig-proxy.ts`) is loopback-only and reads credentials from environment or secret file solely for local host development. It is excluded from the production container image.

## Cross-process coordination constraints

- The HTTP gateway and MCP server run in **separate OS processes**. In-memory Python locks (`auth_lock`, `mutation_lock`, `gpu_lock`), caches, and `asyncio.Task` objects apply only within their own process.
- **`CaptionJobs` in the HTTP gateway is the sole writer for `jobs.sqlite3`.** Any future MCP caption-job command must route through that owner instead of opening `jobs.sqlite3` directly for writes.
- **Residual queue-dispatch race:** When `queue_training` runs with `allow_dispatch=false`, it checks `web_queue.held` before and after planning. Because Fizgig owns the shared queue across clients, another client can still release the queue between the final read and upstream `queue/add`. Only an atomic upstream conditional add can eliminate that window.
- **No silent mutation replay:** Transport timeouts or disconnects during upstream writes return an uncertain-outcome error instructing callers to inspect status before retrying.

## Target layout direction

The [migration plan](../../plan.md) moves the repository incrementally without changing runtime contracts:

1. Rename `webui/` -> `frontend/` and `mcp/` -> `backend/` (Phase P2).
2. Reorganize Vue code by feature under `frontend/src/{app,features,shared,styles}/` (Phase P3).
3. Split Python modules under `backend/src/podling/{api,mcp,core,domains,integrations,runtime}/` (Phases P4–P6).
4. Export owned OpenAPI contracts and converge dev/production onto the single Python gateway (Phase P7).

See [ADR 0001: Modular monorepo](../decisions/0001-modular-monorepo.md) for why one deployable image and two workspaces are retained.
