# Workspaces and API Ownership

## Five WebUI workspaces

Podling consolidates training, data curation, checkpoint evaluation, and system configuration into five top-level routes navigated from the horizontal header (`Alt+1`–`Alt+5`):

| Route | Workspace | Key capabilities |
| --- | --- | --- |
| `/cockpit` | **Cockpit** | Live run KPIs, EMA loss curve, `Epoch × Prompt` sample matrix, streaming `/api/log` SSE console, checkpoint downloads, queue controls, and history (`?tab=history`). |
| `/composer` | **Composer** | Two-tier schema-driven training draft (`Essentials` and `?mode=expert`), preset diffing, preflight `/api/plan` verification, and explicit warning confirmation before start or queue add. |
| `/datasets` | **Datasets** | Virtualized **Review** grid (handles 10,000 entries with bounded DOM) and full-resolution lightbox, **Caption Studio** (`?tab=captions`) with bulk tools and AI Auto-Caption drawer, and **Image Prep** (`?tab=prep`). |
| `/workbench` | **Workbench** | Parametric block weight equalizer (`Block Studio`), epoch comparison (`LoRA Royale`), profiler, and safetensors metadata inspector (`?tool=metadata`). |
| `/system` | **System** | Appearance, font scale, density, field explanations (`fizgig.ui.*`), GPU/CPU/storage telemetry, resolved paths, and read-only `fizgig_local` model bundle status. |

See [../../frontend/AGENTS.md](../../frontend/AGENTS.md) for layout rules, theme tokens, keyboard shortcuts, and frontend correctness contracts.

## Draft vs. live run isolation

- Composer maintains its draft state separately from live training telemetry and run history.
- Upstream's `__SAMPLE_LIVE` pseudo-key is suppressed from normal drafting so selecting a preset or editing fields can never silently mutate `.sample_override.json` on an active run.
- Live sample overrides are sent only through the explicit `LivePreviewDrawer` action.

## API ownership

| Route prefix | Owner | Behavior |
| --- | --- | --- |
| `/api/v1/system/bundles` | Podling gateway (`podling.domains.catalog`) | Versioned read of `FIZGIG_MODEL_CATALOG` (`models.json` v1) only after verifying the caller's session against upstream `/api/state`. |
| `/api/v1/datasets/inspect` | Podling gateway (`podling.domains.datasets`) | Versioned read-only dataset folder inspection (`?dataset=...`), mirroring MCP `get_dataset_info` with path confinement and the 10,000-image cap. |
| `/api/v1/training/plan` | Podling gateway (`podling.domains.training`) | Normalized training plan preflight (`POST`), returning validated `ok`/`problems`/`warnings` lists without dispatching jobs. |
| `/api/v1/captioning/*` | Podling gateway (`CaptionJobs`) | Versioned routes for caption options, latest job, job start (`202`), status (12-row preview cap), cancel (`202`), and explicit no-clobber apply (`200`). `POST` routes require upstream session auth, matching `X-Fizgig-Token`, `application/json`, and `<= 8,192` bytes. |
| `/ui-api/local/bundles` | Compatibility alias | Preserved alias matching `GET /api/v1/system/bundles`. |
| `/api/dataset-captioner/*` | Compatibility alias | Preserved aliases matching `/api/v1/captioning/*`. |
| `/api/plan` | Compatibility alias | Preserved upstream path normalized identically to `POST /api/v1/training/plan`. |
| `/api/stats` | Proxied + enriched | Proxies upstream stats and enriches with cached `nvidia-smi` multi-GPU and `/proc/stat` + `hwmon` CPU readings, tracking `active_cuda_device` only after accepted `/api/prefs` responses. |
| `/api/log` (and SSE) | Proxied streaming | Streams incrementally with `no-cache, no-transform`, `X-Accel-Buffering: no`, and preserved `Last-Event-ID` cursor. |
| Other `/api/*` | Proxied upstream Fizgig | Stateless per-request forwarding of cookies, `X-Fizgig-Token`, query encoding, binary bytes, `Content-Disposition`, `Cache-Control`, and multiple `Set-Cookie` headers. |
| `/mcp` and `/health` | Podling MCP server | StreamableHTTP 28-tool surface (Bearer auth + DNS rebinding check) and unauthenticated upstream connectivity probe. |

Owned `/api/v1/*` schemas are exported deterministically to [`contracts/openapi.yaml`](../../contracts/openapi.yaml) and [`frontend/src/contracts/generated/openapi.ts`](../../frontend/src/contracts/generated/openapi.ts) via `just contracts` and verified via `just check-contracts`.

## Dataset captioning safety rules

Batch captioning (`CaptionJobs`) enforces three separate phases: **generate**, **preview**, and **apply**.

- Only eligible non-symlink image files with unique case-folded stems and no existing `.txt` sidecar are processed.
- `limit=0` processes all eligible images; positive limits apply after filtering.
- Multi-stage presets run `witnesses` independently -> optional `distill` -> optional `validate_image` -> optional `format_caption` (`long`, `short`, `taggy`).
- Generating or failing a job never writes `.txt` sidecars.
- Explicit apply rechecks source identity stamps, unique stems, and sidecar absence, then creates files via exclusive sibling temporary writes (no-clobber). Manual MCP `set_caption` is separate and intentionally replaces one approved sidecar atomically within the 65,536-byte UTF-8 limit.

See [../../config/captioning/README.md](../../config/captioning/README.md) for captioning preset YAML configuration and [../../backend/AGENTS.md](../../backend/AGENTS.md) for MCP contracts.
