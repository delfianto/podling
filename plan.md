# Podling repository migration plan

**Status — planning complete, implementation pending.** The starting revision for this plan is `d04f39d`. The first implementation item is **P1.1**. This document and the [WebUI engineering guide](frontend/AGENTS.md) are the planning deliverables. The paths under “Target ownership” are proposed. Do not assume those paths, generated clients, routes or commands exist yet.

[Progress](#progress-and-dependencies) · [Target structure](#target-ownership) · [Compatibility](#compatibility-register) · [Validation](#validation-playbook) · [Handoff](#f-phase-close-and-handoff)

## How another agent should use this file

1. Start at the repository root. Read the user’s current instructions, this file, the applicable workspace guides and any newer root guide. Check `git status -sb`, `git log -5 --oneline`, `git diff` and `git diff --cached`. Resolve paths against the current tree and the handoff log below.
2. Pick the first unchecked item with satisfied dependencies within the authorized scope. Read its whole phase, including verification and rollback. Record the task ID, baseline commit and any relevant pre-existing edits in the handoff log.
3. Reproduce behavior before moving code. Add missing characterization tests first. For a confirmed defect, demonstrate a failing regression test, fix it in a separate change and rerun that assertion. Preserve existing behavior during a move unless a behavior change is explicitly intended.
4. Use `git mv` for tracked moves when practical. Keep changes small enough to review and revert. Keep import, build and test discovery changes needed for a move in the same commit. Avoid combining renames with reformatting, dependency upgrades or redesigns.
5. Check a box only after its work and applicable tests pass. Mark blocked or partial work in the log and leave its box open. A checked phase exit requires the listed evidence. Update stale paths in this plan, the guides and commands as part of each move.
6. Record the files changed, reproducible commands, observed outcomes, remaining risks and next ID. Use commit IDs once available. Do not create a commit just to record its own hash. Keep local conventional commits on `main` and do not push without explicit instruction.

Use `[ ]` for outstanding work and `[x]` for verified work. If a task has to be split, retain its ID as the parent, add lettered child IDs and check the parent only after every child passes. If the user changes the scope, record the decision and superseded work explicitly.

### Progress and dependencies

| ID | Milestone | Depends on | Main proof | Risk |
| --- | --- | --- | --- | --- |
| [P0](#p0-baseline-and-findings) | Baseline and handoff | Existing implementation | Test inventory, architecture inventory, current guide | Low |
| [P1](#p1-make-the-repository-understandable-and-runnable) | Developer entry points and documentation | P0 | Fresh checkout can follow root instructions | Low |
| [P2](#p2-rename-workspaces-without-changing-package-behavior) | Rename language workspaces | P1 | Locked installs, both test suites and image build from new paths | Medium |
| [P3](#p3-organize-the-webui-by-feature) | Organize Vue by feature | P2 | Unchanged routes, workflows, rendering and request behavior | Medium |
| [P4](#p4-separate-python-interfaces-runtime-and-external-integrations) | Separate Python entry points and integrations | P2, coordinate with P3 | HTTP, MCP, CLI, process and image parity | Medium |
| [P5](#p5-extract-the-captioning-domain) | Extract captioning domain | P4 | Existing SQLite state and safe file publication survive | Medium |
| [P6](#p6-share-training-and-dataset-rules-across-interfaces) | Share training and dataset rules | P3, P4, P5 | HTTP and MCP agree on common rules, preserve distinct consent | High |
| [P7](#p7-define-owned-contracts-and-converge-development-with-production) | Version owned APIs and simplify dev proxy | P6 | Contract checks, compatibility and dev/production parity | High |

Recommended sequence is P1 through P5 before the next major feature. Keep one deployable image and two language workspaces. There is no dependency on introducing an orchestration platform, separate service repositories, a database replacement or a different training engine.

## P0 Baseline and findings

- [x] **P0.1** Identify current architecture, entry points, tests, deployment paths and places where responsibility overlaps. Evidence is the inventory below and the source at `d04f39d`.
- [x] **P0.2** Establish automated regression coverage. The baseline commits `778a17d`, `cd70df3`, `643d454`, `b31dc0f`, `de62973` and `d04f39d` contain the tests and related correctness fixes.
- [x] **P0.3** Document the current WebUI design, CSS rules, state boundaries, correctness guarantees and verification workflow in `webui/AGENTS.md`. Keep the guide with the frontend during P2.
- [x] **P0.4** Write this phased implementation and validation tracker. No directory renames or runtime changes are included in the documentation task.

### What exists today

| Area | Source of truth today | Issue to address |
| --- | --- | --- |
| Repository | [README](README.md), [Dockerfile](Dockerfile), [CI](.github/workflows/ci.yml) | Root README gives little operational context. Build paths assume `webui` and `mcp`. There is no common task runner. |
| Frontend | `webui/src/App.vue`, `main.ts`, `pages/`, `components/`, `composables/`, `stores/`, `utils/` | Feature changes span many directories. The shell, display settings and shared controls already offer useful boundaries. |
| Browser contracts | `webui/shared/types.ts`, `webui/src/api/{client,schemas}.ts`, [legacy API notes](docs/archive/05-backend-shim-and-api-contract.md) | Types, runtime normalization, Python models and historical examples can drift. Upstream payloads vary by version. |
| Local development | `webui/vite.config.ts`, `server/fizgig-proxy.ts`, `server/prod-server.ts` under `webui/` | TS proxy handles login, cookies, local catalog, telemetry and streams. The standalone server is a separate way to serve the UI. |
| Production | `mcp/src/fizgig_mcp/webui.py` | Starlette serves compiled Vue assets, forwards browser sessions, proxies Fizgig, enriches stats and handles local catalog and caption routes in one module. |
| MCP | `mcp/src/fizgig_mcp/{server,adapter}.py` | Auth, transport, named tools, upstream HTTP, planning and local file access need clearer ownership. MCP is one interface to the Python application. |
| Captioning | `mcp/src/fizgig_mcp/caption_jobs.py` | Strict models, job scheduling, SQLite, image conversion, model protocol, daemon lifecycle and sidecar publication are coupled. |
| Catalog and offline mode | `mcp/src/fizgig_local/{catalog,offline,__main__}.py` | Local configuration, validation, CLI and worker policy must survive the Python package changes. |
| Runtime | `mcp/src/fizgig_mcp/supervise.py`, `smoke_test.py`, `mcp/tools/smoke.py` | The supervisor runs the gateway and MCP as separate processes. The upstream trainer is external. Two smoke entry points test different things. |
| Guides and examples | [Python guide](backend/AGENTS.md), [UI guide](frontend/AGENTS.md), [docs](docs/README.md), [config](config/README.md) | Some guides describe older names, colors, paths and capabilities. Verify against working source. Preserve historical evidence. |

At planning time the working tree also contained pre-existing changes to `webui/src/components/cockpit/KpiMetricsStrip.vue`, `webui/src/components/datasets/DatasetCaptionJobs.vue` and `webui/src/components/datasets/DatasetCaptionStudio.vue`. Recheck this at implementation time. Never sweep those changes into a rename or overwrite them. If they still overlap a planned move, use a clean isolated worktree or postpone that move while completing independent work. Do not reset, automatically stash or publish another contributor’s changes.

### Regression baseline to preserve

The counts below belong to the starting revision. Rerun the suites before implementation and record any difference. Treat an unexplained drop as a test discovery defect until investigated.

| Evidence | Baseline | Meaning and limits |
| --- | --- | --- |
| TypeScript | 96 tests across 19 files | Same specs pass under Bun and Vitest. Count these once. Includes proxy loopback tests. |
| Python | 47 tests | Includes Python 3.12, gateway, real MCP client against a fake worker, SQLite, temporary images, CLI and runtime tests. |
| Chromium | 9 scenarios | Production bundle, intercepted services and synthetic data. Three repeated runs passed. No real training or destructive jobs. |
| Coverage | 89.37% Bun line coverage, 74% Python combined coverage with branch measurement | Different denominators. Vue templates and browser-only code are outside the Bun figure. Do not combine the percentages or accept coverage alone as proof. |
| Live smoke | 28 MCP tools discovered and ten read-only calls passed | Historical evidence against a running container. Repeat only against an authorized target. A local browser test does not prove deployed behavior. |
| Sensitivity | Six deliberate regressions failed their intended tests in an isolated copy | Changed draft, lost caption edit, stale loss, unbounded grid, truncated completion and failed planner. Keep these assertions meaningful. |

The baseline has **152 distinct tests**. A test count is useful for detecting lost coverage. A correct migration must preserve the behaviors below, including failure and cleanup paths.

## Target ownership

```text
podling/
├── README.md, AGENTS.md, plan.md, justfile
├── Dockerfile, compose.yaml
├── frontend/                    Vue, assets, browser tests, Bun lockfile
│   ├── src/{app,features,shared,styles}/
│   └── tests/browser/
├── backend/                     One Python project and uv lockfile
│   ├── src/podling/
│   │   ├── api/                 Starlette entry point, middleware, routes
│   │   ├── mcp/                 MCP entry point, auth, named tools
│   │   ├── core/                Configuration, paths, errors, logging
│   │   ├── domains/             Training, datasets, captioning, catalog, telemetry
│   │   ├── integrations/        Fizgig HTTP, llama, hardware
│   │   └── runtime/             Supervisor, offline policy, CLI
│   └── tests/{unit,integration,contracts}/
├── contracts/{openapi.yaml,fixtures/}
├── config/{captioning,examples}/
├── scripts/{dev,smoke}/
├── docs/{architecture,development,deployment,features,decisions,archive}/
└── .github/workflows/
```

This is a destination map. Create directories when moving real responsibilities into them. Avoid empty packages and speculative abstractions.

```text
Vue → same-origin HTTP → API routes ──┐
                                      ├→ domain operations → Fizgig, llama, SQLite, files, hardware
MCP client → bearer auth → MCP tools ─┘
```

- **Podling** owns user workflows, frontend, gateway, tool policy, validation of its own requests, local catalog integration and caption jobs. **Fizgig** remains the external training engine and authority for live training and shared queue state.
- Route and tool handlers authenticate, parse, enforce interface-specific permissions, call operations and map results. Keep business decisions testable without Starlette, MCP client objects or Vue.
- Share Python source for common rules. The HTTP gateway and MCP server run in separate processes. A Python object, task, cache or `asyncio.Lock` cannot coordinate both processes. Keep one writer for caption jobs. Route any future MCP job command to that owner.
- The existing MCP process calls a loopback HTTP API. Keep that topology until its replacement has explicit session, retry and authorization tests. A shared service must not lead to a gateway calling itself or validating and submitting a mutation twice.
- Keep browser session cookies per request. Keep MCP service credentials and local development auto-login separate. Never turn a browser route into a privileged service credential proxy.

### Compatibility register

| Surface | Preserve or migrate explicitly |
| --- | --- |
| Distribution | Docker builds Vue assets, uses a Python 3.12 runtime, places the app under `/opt/podling`, sets `FIZGIG_WEBUI_DIST=/opt/podling-webui` and runs `python -m fizgig_mcp.supervise` today. |
| Ports | Gateway defaults to container `8081`. MCP defaults to `8083` with `/mcp` and `/health`. Host `8082` is a common gateway mapping. `8084` is a local dev/preview convention. Avoid assuming the same port is free everywhere. |
| Upstream | Gateway `FIZGIG_UPSTREAM_URL` defaults to `http://127.0.0.1:18081`. MCP `FIZGIG_API_URL` defaults to `http://127.0.0.1:8081` and requires loopback. TS dev proxy uses the same variable name with a different default, `http://127.0.0.1:8082`. Keep their configuration scopes distinct. |
| Authentication | Preserve `FIZGIG_PASSWORD`, `FIZGIG_AUTH_FILE`, `FIZGIG_MCP_ALLOWED_HOSTS`, `X-Fizgig-Token`, CSRF meta injection, browser cookie forwarding and URL token support for browser media/streams. Redact secrets and query tokens in evidence. |
| Data | Captioning reads `FIZGIG_DATASET_ROOT`. The MCP adapter reads `FIZGIG_DATASETS_ROOT`. Both default to `/datasets`. Preserve both until a tested alias policy exists. Track `FIZGIG_OUTPUT_ROOT`, `FIZGIG_USER_DATA`, `FIZGIG_MANIFEST_ROOT`, `FIZGIG_MODELS_ROOT` and `FIZGIG_MODEL_CATALOG`. |
| Caption runtime | Preserve `FIZGIG_CAPTION_CONFIG`, `FIZGIG_CAPTION_STATE`, `FIZGIG_CAPTION_RUNNER` and `FIZGIG_CAPTION_URL`. Default state is `/workspace/user_data/caption-jobs/jobs.sqlite3`. Existing jobs, logs, presets and relative registry paths must survive. |
| UI settings | Preserve `fizgig.ui.*` storage, dismissed-session identity, preview-pane choice, browser paths, query parameters and hashes. Keep shortcuts and the current light/dark theme. |
| HTTP | Keep existing `/api/*`, `/ui-api/local/bundles`, `/api/dataset-captioner/*`, SPA deep links and static asset behavior. Preserve status codes, stream framing, byte cursors, query encoding, binary content, cache and download headers. |
| Tool surface | Snapshot names, input schemas, annotations, response shapes, limits and authorization of all 28 existing tools from discovery. Keep `python -m fizgig_local` and the read-only smoke entry points usable through migration. |

## P1 Make the repository understandable and runnable

**Starting point** — current directory names and runtime entry points. This phase can ship without changing application behavior.

- [x] **P1.1** Expand the root README. Include purpose, relationship to Fizgig and llama, architecture diagram, supported workspaces, quick start, prerequisites, local versus container ports, browser and MCP access, test commands, data ownership and pointers to the active guides.
- [x] **P1.2** Add a root `AGENTS.md` with cross-workspace ownership, command locations, deployment invariants, local commit policy, handling of dirty work and explicit rules for tests that may touch a real service. Link the two scoped guides. Keep UI-specific styling instructions in the frontend guide.
- [x] **P1.3** Audit `mcp/AGENTS.md` and `mcp/README.md` against actual tool discovery and source. Correct stale tool names, runtime paths, dependencies, catalog guarantees and descriptions of unavailable scripts. Distinguish the HTTP gateway from the MCP companion.
- [x] **P1.4** Create `docs/architecture/overview.md` and `docs/decisions/0001-modular-monorepo.md`. Document process ownership, the data flow above, why one Python project suffices and what evidence would justify a future separate worker.
- [x] **P1.5** Organize development, deployment and feature guides. Preserve numbered design audits and review assets together under `docs/archive/` once current information has been extracted. Repair relative image, HTML and Markdown links. Label older palettes, rail layouts and prototype features historical.
- [x] **P1.6** Add a root `justfile` delegating to native scripts. Define `setup`, `dev`, `dev-frontend`, `dev-backend`, `check`, `test`, `test-frontend`, `test-backend`, `test-browser`, `coverage`, `build` and `smoke`. List prerequisites and native alternatives. Keep installs frozen, checks non-mutating and browser builds fresh. Require an explicit smoke target. Avoid killing existing sessions or starting training.
- [x] **P1.7** Document a local Compose example for the existing image, including an external upstream, loopback host bindings, secrets supplied at runtime, required mounts and optional caption service. Use a project-specific name and temporary data in tests. Do not assume container loopback reaches a sibling container. Validate with `docker compose config --quiet` using synthetic configuration.
- [x] **P1.8** Inventory example YAML and the registry/preset path relationships before relocating to `config/`. Keep the existing examples usable or document their exact migration. Add a parse-only fixture test with no daemon launch.
- [x] **P1.exit** From a fresh checkout follow the README, list tasks, run WebUI and Python gates, validate local links and render the Compose config. Check that setup, validation and tests never start real work. Record evidence and update the next ID.

**Rollback** — revert the affected documentation or wrapper commit. Native workspace commands remain available.

## P2 Rename workspaces without changing package behavior

- [x] **P2.1** Capture the current CI job commands, import paths, test discovery, Docker build inputs, watch paths, ignored output and user-facing commands. Search tracked references with `git grep -nE 'webui/|mcp/|working-directory:|fizgig_mcp|fizgig_local'`. Classify directory references separately from URLs, module names and environment variables.
- [x] **P2.2** Move `webui/` to `frontend/` with its guide, package metadata, lockfile and browser tests. Update Docker asset copy sources, CI working directories, wrapper tasks, documentation, plan links and path-based tooling. Keep the existing Vite aliases and runtime dist location stable.
- [x] **P2.3** Move `mcp/` to `backend/` with its guide, tests, smoke tools, pyproject and lockfile. Update Docker COPY sources, uv cache/CI paths, wrappers and docs. Retain `fizgig_mcp`, `fizgig_local` and `--extra mcp` through this phase. The public `/mcp` route must remain intact.
- [x] **P2.4** Recreate ignored dependencies and generated output from lockfiles in an isolated clean checkout. Verify no hidden dependency on a prior `.venv`, `node_modules`, local dist, host model catalog or credentials. Check build context exclusions for local state, secrets and caches.
- [x] **P2.5** Repeat the reference search. Document intentional remaining names such as container paths, historical docs or compatibility flags. Inspect `git diff --cached --summary` to check rename detection and confirm unrelated files have not moved.
- [x] **P2.exit** Run both language gates, build the image, inspect its entry point and assets, verify workflow paths and smoke the isolated package. Update the command section to the new real paths. No route, UI, tool schema or persistence changes are expected.

### P2.1 Reference classification

| Category | References | P2 action |
| --- | --- | --- |
| Workspace directories & build inputs | `webui/` and `mcp/` in `Dockerfile` (`AS webui-build`, `WORKDIR /build/webui`, `COPY webui/...`, `COPY mcp/...`), `.github/workflows/ci.yml` (`working-directory`), `justfile` (`frontend_dir`, `backend_dir`), `README.md`, `AGENTS.md`, `webui/{AGENTS,README}.md`, `mcp/{AGENTS,README}.md`, `docs/{README,architecture/*,development/*,deployment/*,features/*}`, active relative source links in `docs/archive/{README,01..07}*.md`, and active top link in `plan.md`. | Rename to `frontend/` in **P2.2** and `backend/` in **P2.3**. |
| Python packages & entry points | `fizgig_mcp`, `fizgig_local`, `CMD ["python", "-m", "fizgig_mcp.supervise"]`, `python -m fizgig_mcp.{webui,server,smoke_test}`, `python -m fizgig_local`, test imports under `mcp/tests/`, and `--extra mcp`. | **Preserve unchanged in P2** (renamed/layered in P4). |
| Public routes & container paths | HTTP routes `/mcp` and `/health`, container paths `/opt/podling` and `FIZGIG_WEBUI_DIST=/opt/podling-webui` (plus code fallback `/opt/fizgig-webui`). | **Preserve unchanged.** |
| Tooling aliases & env vars | Vite aliases `@` -> `./src` and `@shared` -> `./shared`, all `FIZGIG_*` environment variables, and browser `fizgig.ui.*` keys. | **Preserve unchanged.** |
| Historical records | P0/P1 inventory tables and handoff rows in `plan.md`, plus narrative prose inside `docs/archive/`. | **Preserve as historical baseline** (repair relative Markdown links only). |

**P2.5 Post-rename verification:** Repeating `git grep -nE 'webui/|mcp/' -- . ':!plan.md' ':!docs/archive/*'` returned only intentional matches: `fizgig_mcp/` package paths in `backend/{AGENTS,README}.md` and the phase-direction note in `docs/architecture/overview.md`. Remaining `fizgig_mcp`, `fizgig_local`, `--extra mcp`, `/mcp`, and `/opt/podling-webui` names are intentional compatibility surfaces until later phases. Git rename detection recorded `136` renames in `d688deb` (`P2.2`, all 3 dirty `.vue` files `R100`) and `24` renames in `f15e121` (`P2.3`, all `R100` except `97%`/`99%` edited guides) with zero unrelated moves.

**Rollback** — revert each workspace move with its CI, Docker and docs path updates as a unit. Leave external mounts and stored data untouched.

## P3 Organize the WebUI by feature

**Goal** — a developer can change a workflow, its state and tests in one feature directory. Keep shared primitives accessible across workspaces without pulling in feature stores. Follow the scoped frontend guide throughout. Paths here are relative to the renamed `frontend/`.

### P3A — Establish shared boundaries

- [x] **P3.1** Inventory imports across `src/pages`, `components`, `composables`, `stores`, `utils` and `shared/types.ts`. Capture before screenshots with synthetic data, routes, browser request shapes and core interaction tests. Identify consumers in other workspaces before moving a store.

**P3.1 Import & store-consumer inventory (baseline `a1b4f71`):**

- **Current boundary overlaps:** `components/common/PlanOverlayPopup.vue` imports `stores/overlay.ts`; `api/schemas.ts` mixes shared dataset/caption parsers with run-only parsers (`checkpoints`, `samples`, `runs`, `loss`); `shared/types.ts` includes Composer-only `FormStateResponse`/`PlanValidationResponse`; `api/client.ts` includes Workbench-only URL helpers (`royaleImageUrl`, `profilerReportUrl`) and formatting helper `formatBytes`; `utils/` mixes shared helpers (`format`, `hardware`) with feature math (`dataset-grid`, `image-viewport`, `block-layout`, `run-history`).
- **Cross-workspace store consumers:**
  - `useSchemaStore`: `App`, Composer, Datasets (`DatasetsPage`, `use-dataset-captions`), Cockpit (`StandbyBanner`).
  - `useRunStore`: `App`, Shell (`AppHeader`, `TopTelemetryBar`), Cockpit, Composer (`ComposerActions`, `use-training-actions`, `use-training-device`), Workbench (`WorkbenchPage`, `BlockExport`, `WorkbenchBlockProfiler`, `WorkbenchLoraRoyale`), System (`SystemPage`).
  - `useComposerStore`: `App`, Shell (`AppHeader`), Composer/Schema, Cockpit (`CockpitPage`, `CockpitQueueSubView`), Datasets (`DatasetsPage`, `DatasetCaptionStudio`), Workbench (`use-block-weights`), System (`SystemModelCatalogCard`).
  - `useSystemStore`: `App`, Shell (`AppHeader`), System, Composer (`ComposerPage`, `ComposerReadinessCard`, `SchemaField`), `use-training-device`.
  - `usePlanOverlayStore`: `App`/`PlanOverlayPopup`, Composer (`use-training-actions`).
- **Pre-existing dirty file policy during P3A:** Keep minimal temporary compatibility re-exports at `src/components/common/index.ts`, `src/api/client.ts`, `shared/types.ts`, and `src/utils/index.ts` solely for the 3 unstaged `.vue` files (`KpiMetricsStrip.vue`, `DatasetCaptionJobs.vue`, `DatasetCaptionStudio.vue`) until P3.8/P3.11 reconcile and migrate them.
- **Baseline captures:** 12 synthetic 1440×900 screenshots (`cockpit-{dark,light,history-dark}`, `composer-{dark,expert-dark}`, `datasets-{review-dark,captions-dark,captions-light,prep-dark}`, `workbench-dark`, `system-dark`, `login-dark`) plus per-route `requests.json` captured via reusable Playwright script in conversation scratch (`p3-baseline/`).
- [x] **P3.2** Move the router, shell, bootstrap and auth gate into `src/app/`. Keep a single app entry and update `index.html` if it moves. Preserve first-paint appearance, global shortcuts, visibility-aware polling and logout cleanup. Keep router lazy loading and direct navigation working.
- [x] **P3.3** Move common controls to `src/shared/ui/` and `WorkspaceLayout` to `src/shared/layout/`. Keep `useWorkspaceTab` in shared navigation. Route application-specific overlay actions through app composition or typed events. A shared button, card or modal must not import Pinia feature stores.
- [x] **P3.4** Put HTTP transport and encoding in `src/shared/api/`. Keep response parsing and request types close to their feature where only one consumes them. Create explicit shared interfaces for genuinely common dataset, run, schema and hardware information. Remove temporary re-exports once all consumers have moved.
- [x] **P3.5** Separate formatting helpers, generic composables and test infrastructure. Keep layout math, block weights and media gestures in their owning feature. Move colocated tests with source. Move `browser/` to `tests/browser/` and update Playwright discovery, TypeScript inclusion, working directory assumptions, CI and README commands.
- [x] **P3.6** Move style ownership into `src/styles/` with one CSS entry, local fonts, tokens, both themes, typography and global primitives. Preserve Tailwind import order, DaisyUI configuration, relative `@reference` paths, layer precedence, root attributes and Vite scanning. Move fragile page-specific global selectors into explicit scoped classes and add a visual regression check before removal.

### P3B — Migrate one vertical feature at a time

| Target under `src/features/` | Current inputs | Boundaries to retain |
| --- | --- | --- |
| `datasets/` | `DatasetsPage.vue`, `components/datasets/`, `use-dataset-captions`, `use-image-prep`, `use-image-viewport`, dataset grid/viewport math | `review/`, `caption-editor/`, `auto-caption/`, `image-prep/`, `shared/` for grid and caption session |
| `workbench/` | `WorkbenchPage.vue`, workbench components, block layout and weights, workbench status | `block-studio/`, `profiler/`, `royale/`, `metadata/`, shared checkpoint selection |
| `composer/` | `ComposerPage.vue`, composer and schema controls, draft store, recipe, expert, device and training actions | `essential/`, `expert/`, `schema/`, `submission/`, one draft owner |
| `cockpit/` | `CockpitPage.vue`, cockpit and telemetry components, session composable, run store, run-history helpers | `monitor/`, `queue/`, `history/`, `telemetry/`, explicit shared reads for other features |
| `system/` | `SystemPage.vue`, system components, preferences, catalog and hardware UI | Settings screens own editing. The app shell can consume appearance and hardware state through narrow shared interfaces. |

- [x] **P3.7** Start with Datasets. Move the reviewer, original-image loader, lightbox, viewport composable, geometry and specs together. Keep `VirtualDatasetGrid` and its layout functions shared by Review and Caption Studio. Verify full-resolution selection and lazy thumbnails with 10,000 entries.
- [x] **P3.8** Extract Caption Studio filter state, utility drawer, editor row and bulk operations. Split Auto-Caption into configuration, progress, results and job lifecycle. Keep drafts at session level. Verify jobs, status polling, switching folders, preview, apply, failed saves and virtual row unmounts. Reconcile any existing local Auto-Caption changes deliberately.
- [x] **P3.9** Move Workbench and preserve selection across tools. Verify stale family responses, server block IDs, bounds and finite values, reset on source change and explicit overwrite permission. Confirm metadata and profiler views remain accessible.
- [x] **P3.10** Move Composer and its field controls. Separate preset and family initialization, draft edits, planning and dispatch. Keep controls driven by the upstream schema. Split `SchemaField.vue` only at genuine field-kind boundaries. Preserve dependent field updates, hidden values, zeroes, false, custom names, per-field reset, nested clone isolation and warning review.
- [x] **P3.11** Move Cockpit and isolate active, archived and dismissed monitor sessions. Extract `SampleMatrixGrid.vue` into data grouping, matrix rendering, selection, comparison and viewer behavior. Split `LossChartCanvas.vue` into pure series processing, render geometry and interactions. Preserve chart zoom and selection, high-DPI output, live prompt isolation and bounded stream memory.
- [x] **P3.12** Move System and identify the one owner for stored preferences, GPU state and catalog data. Preserve theme switching on sign-in, compact density, font scaling and the current scope of settings. Verify rejected preference writes and device changes without a GPU.
- [x] **P3.13** Check the import graph. Remove circular feature imports, stale barrel re-exports and obsolete directories. Add a narrow automated check for shared UI importing feature endpoints or stores. Verify a deliberately invalid import fails the check in a throwaway copy.
- [x] **P3.exit** Run the WebUI gates and visual matrix after each feature. Confirm no lost unit or browser discovery. Compare production screenshots, browser request counts, action payloads and navigation. Explain any visual change individually. Confirm workspace docs and the scoped guide reference the new tree.

**Rollback** — revert the last feature move and its import rewrites. Keep temporary compatibility exports only while real callers remain. Do not revert other features or erase operator drafts.

## P4 Separate Python interfaces, runtime and external integrations

**Goal** — make the existing Python project express the product’s responsibilities. Keep a single `backend/pyproject.toml` and `backend/uv.lock`. Keep code that depends on a transport out of pure business rules.

| Current module | Target under `backend/src/podling/` |
| --- | --- |
| `fizgig_mcp/webui.py` | `api/app.py`, `api/dependencies.py`, `api/middleware/`, `api/routes/`, `domains/telemetry/`, `integrations/hardware/` |
| `fizgig_mcp/server.py` | `mcp/server.py`, `mcp/auth.py` |
| `fizgig_mcp/adapter.py` | `mcp/tools/`, `integrations/fizgig/{client,authentication,schemas}.py` and shared operations in P6 |
| `fizgig_mcp/caption_jobs.py` | Initially move intact behind a compatible import. Extract `domains/captioning/` and `integrations/llama/` in P5. |
| `fizgig_local/catalog.py` | `domains/catalog/` and narrowly shared path helpers |
| `fizgig_local/__main__.py`, `offline.py` | `runtime/cli.py`, `runtime/offline.py` with compatible CLI and hook imports |
| `fizgig_mcp/supervise.py` | `runtime/supervisor.py` |
| `fizgig_mcp/smoke_test.py`, `tools/smoke.py` | Explicit read-only smoke commands under `scripts/smoke/` or thin wrappers calling installed package functions |

- [x] **P4.1** Before renaming, capture import paths, console entry points, CLI help, tool discovery, route table, installed package files and the supervisor’s child commands. Include environment references in Docker, scripts and external deployment instructions. Preserve externally used module entry points with thin shims where needed.

### P4.1 Python baseline inventory

- **Snapshots in scratch (`p4-baseline/`):** `mcp-tools-28.json` (**28 tools**, SHA-256 `9a2f16b235d1eefececf077a731064a47d36087f96298ac5ff45241012b37ea0`), `routes.json`, `cli-help.json`, and `wheel-files.json` (`podling-0.1.0-py3-none-any.whl`, 15 entries: `fizgig_local/{__init__,__main__,catalog,offline}.py`, `fizgig_mcp/{__init__,adapter,caption_jobs,server,smoke_test,supervise,webui}.py`, and 4 `dist-info` files).
- **Module entry points & shims to preserve:** `python -m fizgig_mcp.supervise` (supervisor spawning `[sys.executable, "-m", "fizgig_mcp.webui"]` and `[sys.executable, "-m", "fizgig_mcp.server"]`), `python -m fizgig_mcp.webui`, `python -m fizgig_mcp.server`, `python -m fizgig_mcp.smoke_test`, `python -m fizgig_local`, and `python tools/smoke.py`.
- **Ordered route tables:**
  - Gateway: `GET|HEAD /ui-api/local/bundles`, `GET|HEAD|POST /api/dataset-captioner/{action}`, `GET|HEAD|POST /api/dataset-captioner/{job}/{action}`, `GET|HEAD|POST|PUT|DELETE /api/{rest:path}`, `GET|HEAD /{rest:path}`.
  - MCP: `/mcp` (StreamableHTTP behind `BearerAuth`), `GET|HEAD /health` (unauthenticated).
- **Environment variables across `Dockerfile`, `compose.yaml`, `justfile`, `config/`, and `docs/`:** `FIZGIG_API_URL`, `FIZGIG_AUTH_FILE`, `FIZGIG_CAPTION_CONFIG`, `FIZGIG_CAPTION_RUNNER`, `FIZGIG_CAPTION_STATE`, `FIZGIG_CAPTION_URL`, `FIZGIG_DATASET_ROOT`, `FIZGIG_DATASETS_ROOT`, `FIZGIG_MANIFEST_ROOT`, `FIZGIG_MCP_ALLOWED_HOSTS`, `FIZGIG_MCP_PORT`, `FIZGIG_MODEL_CATALOG`, `FIZGIG_MODELS_ROOT`, `FIZGIG_OFFLINE`, `FIZGIG_OUTPUT_ROOT`, `FIZGIG_PASSWORD`, `FIZGIG_PASSWORD_FILE`, `FIZGIG_UPSTREAM_URL`, `FIZGIG_USER_DATA`, `FIZGIG_WEBUI_DIST`, `FIZGIG_WEBUI_HOST`, `FIZGIG_WEBUI_PORT`.
- [x] **P4.2** Introduce the `podling` namespace with setuptools discovery. Verify an installed wheel from outside the repository with development dependencies absent. Declare direct runtime imports explicitly. Check that a gateway-only install can import the gateway or document the required runtime extra. Keep existing `--extra mcp` consumers working until a coordinated dependency change.
- [x] **P4.3** Centralize typed configuration, path roots, redaction and domain errors in `core/`. Resolve configuration at the entry point, inject dependencies and avoid reading secrets on import. Preserve the distinct upstream and loopback URL rules. Test missing, malformed, conflicting and intentionally disabled configuration.
- [x] **P4.4** Extract ASGI composition and lifespan handling. Keep local caption and catalog routes ahead of generic proxy routes. Keep SPA fallback last. Preserve CSRF injection, independent browser cookies, auth failure behavior, private cache controls, static asset caching and safe file resolution. Test anonymous requests after authenticated requests.
- [x] **P4.5** Separate telemetry hardware probes from cache and selection logic. Keep single-flight refresh, timeout handling, missing hardware fallbacks and last-good readings. Use the physical GPU index even when it differs from the array position. Apply a preference only after success. Validate missing tools, multiple devices, malformed readings and no GPU.
- [x] **P4.6** Extract MCP bearer middleware, host checks, server lifecycle and tool registration. Group tools by training/queue, datasets, catalog and monitoring. Preserve descriptions, read/write annotations, named operations, input bounds and output redaction. Do not expose a generic arbitrary-request tool.
- [x] **P4.7** Extract the Fizgig integration. Keep user-session forwarding separate from service login. Preserve response size limits, transport timeouts, explicit auth refresh, binary responses and SSE streaming. Tests must prove that ambiguous mutating failures are never replayed.
- [x] **P4.8** Move catalog and offline runtime. Keep manifest paths confined to configured roots, detect duplicate selections, validate file sizes and header lengths, preflight all choices before replacing preferences and preserve unrelated preferences and existing web state. Test CLI and hook behavior with temporary files and mocked hooks.
- [x] **P4.9** Move supervisor and update Docker CMD plus child module paths together. Preserve child startup failure handling, process groups, signal propagation, bounded shutdown, forced termination and reaping. Verify no imported module launches a worker, installs global hooks or probes hardware on import.
- [x] **P4.10** Group Python tests by unit, integration and contract scope. Add package markers needed by `unittest discover` on Python 3.12. Ensure nested suites and sibling imports work on a fresh checkout. Update `backend/AGENTS.md` and `backend/README.md` with any changes to tools, adapter endpoints or catalog schema.
- [x] **P4.exit** Pass Python, image and compatibility gates. Compare actual discovery with the baseline. Exercise supervisor failure and health behavior in isolation. Verify compatibility imports, module execution, CLI, static assets, proxying and both authenticated interfaces.

**Rollback** — restore the previous package entry points and Docker CMD as a unit. Retain compatibility imports until external references are accounted for. Avoid touching datasets, model weights or the caption database in this phase.

## P5 Extract the captioning domain

Keep one job owner, local SQLite and the existing inference protocol. The initial extraction requires no change to the database schema, prompts, preset semantics, image eligibility or published caption text.

| Module | Owns | Tests to retain or add |
| --- | --- | --- |
| `domains/captioning/models.py` | Strict preset, stage, start and apply models, variants, job states | Unknown fields, missing profiles, invalid bounds, boolean-as-integer, unavailable variants |
| `repository.py` | Schema initialization, transactions, status, counts, preview and latest-by-folder | Existing DB, isolation, rollback, interrupted jobs, preview cap and ordering |
| `images.py` | Folder resolution, ordered eligibility, source stamps, EXIF and image sizing | Unicode paths, case-folded duplicate stems, hidden files, symlinks, sidecars, orientation, malformed and changed sources |
| `integrations/llama/client.py` | Remote health and completion protocol | HTTP errors, invalid JSON, missing message, unfinished or empty output, timeout, model and generation parameters |
| `integrations/llama/daemon.py` | Owned local process startup, liveness and cleanup | Port already used, child exit, startup timeout, cancellation, kill escalation. Never stop an externally managed service. |
| `pipeline.py` | Witnesses, distillation, validation, formatting and per-image errors | Request ordering, image attachment, evidence isolation, draft flow, malformed formatter and partial failure |
| `publishing.py` | Explicit variant publication, collision checks and trigger handling | Idempotency, edits after inference, deleted/renamed files, no partial output, no replacement of existing sidecars |
| `service.py` | Start, cancel, close, recover, status and apply coordination | Simultaneous starts, immediate cancel, restart, terminal failure and cleanup |

- [x] **P5.1** Freeze a synthetic baseline using a temporary dataset, deterministic image fixtures, mocked inference, a pre-move SQLite file and public API responses. Record status fields, error codes, variant names and preview limits. Use a copy of the synthetic DB for migration testing.

### P5.1 Captioning baseline contract

- **Scratch artifacts (`p5-baseline/`, captured against `a907298`):** `dataset/` (15 eligible PNGs with `img_03.png` corrupt, `existing.png`+`existing.txt`, colliding `dup.png`+`DUP.jpg`, hidden `.hidden.png`, plus `fail_only/`, `cancel_dir/`, `empty_dir/`), `presets.yaml`, `daemon.yaml`, immutable `pre-move-jobs.sqlite3` (snapshotted before `apply` with `complete`, `failed`, `cancelled`, and synthetic `running_fixture` rows), and `api-baseline.json`.
- **SQLite schema (`jobs.sqlite3`):** `jobs(id PK, folder, preset, trigger, status, stage, error, total)` and `images(job, name, stamp, evidence DEFAULT '[]', draft, long, short, taggy, error, PRIMARY KEY (job, name))`.
- **Public API contract:** `options` returns `variants: ["long"]` (direct) or `["long", "short", "taggy"]` (when `format_caption` is configured). `status` renames DB `error` to `failure`, includes `generated`, `failed`, and `preview` capped at **12** rows ordered alphabetically by `name` (`img_01.png`..`img_12.png` on the 15-image fixture). `latest` returns the highest `rowid` job for the folder (lifespan `recover()` transitions `running_fixture` to `status="interrupted"`, `failure="Caption server restarted"`).
- **Error matrix & apply digest:** Verified `400` (bad folder / unknown preset / no eligible images), `401` (unauthenticated upstream), `403` (bad CSRF token), `404` (unknown job / unknown action), `409` (cancel non-running / apply incomplete), `413` (>8,192-byte payload), `415` (non-JSON `Content-Type`), `422` (strict `limit=True` / invalid `variant`), `502` (upstream `HTTPError`), and `503` (unconfigured or invalid config YAML). Applying `"short"` wrote 14 files (`"tok, clean portrait\n"`, SHA-256 `17033c0039a9869bbe99e17778a521262e09b0384e7234adfbd75c3328e68a61`), left `existing.txt` untouched, created no sidecar for `dup`/`DUP`/`.hidden`/`img_03`, and skipped all 14 on re-apply (`"taggy"`). Only the 14 generated `img_*.txt` files were removed afterward so source `.png` inodes/stamps stay intact for `P5.exit` replay against a copy of `pre-move-jobs.sqlite3`.
- [x] **P5.2** Extract schemas and repository first. Keep a compatibility façade through the transition. Test database reopen, newest job per folder, recovery of running jobs only and exact success/failure counts. Preserve `jobs.sqlite3` and the original schema.
- [x] **P5.3** Extract image preparation. Verify container-visible `/datasets/...` paths and configured host roots. Keep the file checks at selection, inference and apply. Confirm `limit=0` remains unlimited among eligible inputs and a positive limit is applied after filtering.
- [x] **P5.4** Extract remote and local inference lifecycles. Validate configured URL and registry profiles, preserve loopback constraints for a private daemon and never attach to an existing listener. Mock process creation and HTTP transport. Verify closing before the first task step and cancellation during inference.
- [x] **P5.5** Extract pipeline stages without changing their order. Witness inputs remain independent. Distillation consumes observations. Validation receives the image, observations and available draft. Formatting uses the final text. An individual bad result must not end processing of unrelated images or publish its intermediate draft.
- [x] **P5.6** Extract publishing. Require explicit apply of a complete job. Recheck path, source identity, current unique stem and sidecar absence. Keep complete sibling temporary-file publication with exclusive creation, preserve new manual edits and skip repeated apply. Do not substitute overwriting rename for no-clobber publication. Verify missing variant, prefix deduplication and written/skipped counts.
- [x] **P5.7** Keep manual MCP caption editing separate. It intentionally replaces one approved sidecar atomically, enforces the UTF-8 byte limit and cleans up temporary files on failure. Test exact 65,536-byte and over-limit input. Preserve redaction and confinement.
- [x] **P5.8** Extract lifecycle and wire it to the gateway. Exercise options, latest, status, start, cancel and apply over ASGI. Check authentication, CSRF, JSON content type, the 8,192-byte request limit and validation errors. Keep the distinction between generation and writing files visible in the UI.
- [x] **P5.exit** Run all Python and browser gates. Reopen the baseline DB under the new code. Verify no sidecars on preview, failure or cancellation. Compare output bytes and counts after explicit apply. Verify no orphan processes, leaked files or stale running status.

**Rollback** — return to the façade or previous image against the unchanged schema. If a future change needs a schema migration, plan backup, restoration and mixed-version behavior separately before writing to any operator state.

## P6 Share training and dataset rules across interfaces

**Goal** — one implementation of each common decision, with explicit differences between WebUI and MCP permissions. Migrate one operation at a time behind existing routes. Leave unsupported upstream operations on the compatibility proxy.

- [x] **P6.1** Build an operation matrix covering current HTTP and MCP reads, planning, mutations, retry handling, side effects, credentials, paths and response formats. Identify where the browser talks to a proxied Fizgig route and where Podling already owns the action. List any fields present only in one transport.

### P6.1 HTTP vs. MCP operation matrix

| Group | HTTP Gateway (Browser) | MCP Companion (28 Tools) | Ownership & Credentials | Transport-Only Fields, Side Effects & Retries |
| --- | --- | --- | --- | --- |
| Status & Queue (read) | `GET /api/run`, `GET /api/queue/item` | `get_status`, `list_queue`, `get_queue_item` | Proxied to Fizgig (`cookie` + `X-Fizgig-Token` vs Bearer + loopback `FizgigServiceAuth`). | `list_queue` projects `["web_queue"]`; zero retries on timeout/error. |
| Telemetry (read) | `GET /api/stats` | `get_gpu_stats` | Fizgig base payload enriched by Podling `TelemetryCollector` in gateway. | Single-flight hardware cache with last-good fallback. |
| Prefs & Paths (read) | `GET /api/prefs` | `get_paths` | Proxied to Fizgig (same auth boundary). | Browser receives full prefs; MCP projects only `{datasets, output, models, cache, cuda_device}` and never returns `HF_TOKEN` or `web_password`. |
| Families & Forms (read) | `GET /api/schema`, `GET /api/presets`, `POST /api/preset`, `POST /api/form/state`, `POST /api/captions/trigger_check` | `list_families`, `get_family` | Proxied to Fizgig. | MCP `list_families` projects `{key, display_name, media, experimental}`. |
| History, Media & Logs (read) | `GET /api/runs`, `/api/runs/loss`, `/api/checkpoints`, `/api/samples`, `/api/outputs`, `/api/media`, `/api/thumb`, `/api/download`, SSE `/api/log` | `list_runs`, `get_run`, `get_run_loss`, `get_run_files`, `get_run_samples`, `list_outputs`, `get_logs` | Proxied to Fizgig except MCP `get_logs`, which reads local `FIZGIG_USER_DATA/logs/*.log` directly (`<=1000` lines, redacted). | `get_run_files` confines output dirs to `FIZGIG_OUTPUT_ROOT`; `/api/log` streams incrementally without buffering. |
| Local Catalog (read) | `GET /ui-api/local/bundles` | `list_model_bundles`, `validate_model_bundle` (`apply` is CLI-only) | Owned by Podling (`podling.domains.catalog`), session-gated against upstream `/api/state`. | Read-only via HTTP/MCP; atomic `prefs.json` write via `python -m podling.runtime.cli apply` / `fizgig_local apply`. |
| Datasets & Captions (read) | `GET /api/datasets`, `GET /api/captions` | `list_datasets` (proxied), `get_dataset_info`, `get_caption` (local `FIZGIG_DATASETS_ROOT`) | Mixed: browser reads proxied Fizgig; MCP inspects `FIZGIG_DATASETS_ROOT` directly. | MCP enforces 10,000-image cap, 65,536-byte UTF-8 cap, path confinement, and password redaction. |
| Training Plan (preflight) | `POST /api/plan` | `prepare_training` | Shared normalization rule (`problems`/`warnings` string lists; omitted `ok` accepted when valid; explicit `ok: false` never authorizes dispatch). | MCP runs local draft/schema preflight first and echoes `{family, values, image_folder, submitted: False}`. |
| Training & Queue Mutations | `POST /api/start`, `/api/queue/add`, `/api/pause`, `/api/resume`, `/api/stop`, `/api/queue/start`, `/api/queue/hold` | `start_training`, `queue_training`, `pause_training`, `resume_training`, `stop_training`, `start_queue`, `hold_queue` | Proxied single-hop to Fizgig. Gateway keeps `/api/start` & `/api/queue/add` stateless (no double validation). | Browser sends `cuda_device` and allows single-use local warning confirmation bound to `{path, snapshot, warnings}`; MCP omits `cuda_device`, never overrides warnings, and requires held queue (rechecked post-plan) or `allow_dispatch=True`. Zero replay on timeout/disconnect (`FizgigAPI` retries once only on `401`/`403`). |
| Caption & Prep Mutations | `POST /api/captions/save` (proxied, `batchSize=8`), `/api/prep/*`, `/api/blocks/*` (proxied), `/api/dataset-captioner/*` (owned `CaptionJobs` on `FIZGIG_DATASET_ROOT`, `os.link` no-clobber) | `set_caption` (owned on `FIZGIG_DATASETS_ROOT`, 65,536-byte UTF-8 cap, atomic `os.replace`) | Separate batch no-clobber (`FIZGIG_DATASET_ROOT`) vs manual atomic overwrite (`FIZGIG_DATASETS_ROOT`). | Browser Auto-Caption requires explicit `apply` after generation and never overwrites existing `.txt` sidecars; MCP `set_caption` intentionally replaces one approved sidecar. |
- [x] **P6.2** Introduce transport-independent request and result types for the first shared operation. Start with read-only plan interpretation. Normalize upstream results once. Keep validation independent from dispatch. Require recognizable problem and warning lists. Preserve the existing compatibility case of valid lists without an explicit `ok`. An explicit failed validation cannot authorize a launch.
- [x] **P6.3** Extract `domains/training/{models,service,validation}.py`. Preserve path and output limits, family schema allowlists, LoRA naming restrictions and separation of run-control fields from draft values. Validate the intended family, dataset and complete draft before sending a job. Exercise normal, rejected, changed and malformed plans against both interfaces.
- [x] **P6.4** Keep warning confirmation local to the specific UI action, snapshot, GPU and warning set. Invalidate it after use or any material change. MCP returns outstanding warnings for review without automatic submission. Never propagate an implicit override from one interface to the other.
- [x] **P6.5** Preserve explicit dispatch consent for an unheld queue. Recheck the hold immediately before adding if consent is absent. Test release during planning and two concurrent requests. Record the residual race between the final read and upstream add. Only an atomic upstream conditional add or equivalent protocol can close it across clients. Do not claim a local lock solves that race.

> **Residual cross-client race note (P6.5):** `FizgigAPI.mutation_lock` serializes `start_training`, `queue_training`, and `start_queue` only within the MCP server OS process. Browser sessions or external clients can still release the shared queue between the post-plan `GET /api/run` check and `POST /api/queue/add`. Closing that TOCTOU window across clients requires an atomic conditional add protocol in upstream Fizgig.
- [x] **P6.6** Define mutation outcome categories for success, rejection and uncertain outcome. On timeout, disconnect or ambiguous response after dispatch, return actionable guidance to read run/queue state before another submission. Test that no silent second mutation occurs. Keep explicit pause, resume, stop, hold and release semantics unchanged.
- [x] **P6.7** Extract common dataset path resolution, caption pairing and read/write validation where contracts match. Compare empty and absent captions, UTF-8, valid blank saves, corrupt input, missing files and folder changes. Bound batch concurrency. A save for a previous folder or older edit must not overwrite current drafts.
- [x] **P6.8** Wire HTTP handlers and named MCP tools through their respective authentication and permission checks. Avoid round trips through the same domain operation from both ends of a proxied call. Use test spies to count upstream reads and writes. Compare equivalent outputs using shared synthetic fixtures.
- [x] **P6.exit** Run unit, integration, parity and browser gates. Demonstrate zero dispatches for malformed/rejected inputs, exactly one for an accepted submission, no automatic replay after a timeout, and an explicit explanation of remaining cross-process limits.

**Rollback** — switch the affected operation back to its previous adapter and rerun the same compatibility cases. Never mirror or replay write requests to compare implementations.

## P7 Define owned contracts and converge development with production

### P7A — Contracts and incremental rollout

- [x] **P7.1** Inventory every Podling-owned operation, proxy route and consumer. Choose the first versioned endpoint from a stable read such as caption options. Keep a mapping from old path, method and response to the proposed route. Do not prefix unowned Fizgig endpoints automatically.

### P7.1 Owned operations vs. proxied Fizgig routes

| Owned route (`/api/v1/*`) | `operationId` | Legacy compatibility path | Method & response | Consumer(s) |
| --- | --- | --- | --- | --- |
| `/api/v1/captioning/options` *(first versioned read)* | `getCaptioningOptions` | `GET /api/dataset-captioner/options` | `200` `CaptionOptionsResponse` | `use-caption-job.ts` |
| `/api/v1/captioning/jobs/latest?folder=...` | `getLatestCaptioningJob` | `GET /api/dataset-captioner/latest` | `200` `CaptionLatestJobResponse` | `use-caption-job.ts` |
| `/api/v1/captioning/jobs` | `startCaptioningJob` | `POST /api/dataset-captioner/start` | `202` `CaptionJobStatusResponse` (CSRF, `<=8,192` bytes) | `use-caption-job.ts` |
| `/api/v1/captioning/jobs/{job}` | `getCaptioningJobStatus` | `GET /api/dataset-captioner/{job}/status` | `200` `CaptionJobStatusResponse` | `use-caption-job.ts` |
| `/api/v1/captioning/jobs/{job}/cancel` | `cancelCaptioningJob` | `POST /api/dataset-captioner/{job}/cancel` | `202` `CaptionCancelResponse` (CSRF, `<=8,192` bytes) | `use-caption-job.ts` |
| `/api/v1/captioning/jobs/{job}/apply` | `applyCaptioningJob` | `POST /api/dataset-captioner/{job}/apply` | `200` `CaptionApplyResponse` (CSRF, `<=8,192` bytes) | `use-caption-job.ts` |
| `/api/v1/system/bundles` | `getSystemLocalBundles` | `GET /ui-api/local/bundles` | `200` `LocalBundlesResponseModel` | `system.ts` (`fetchLocalBundles`) |
| `/api/v1/datasets/inspect?dataset=...` | `inspectDatasetFolder` | *(new owned HTTP read; mirrors MCP `get_dataset_info`)* | `200` `DatasetInspectionResponse` | Future dataset UI / external clients |
| `/api/v1/training/plan` | `validateTrainingPlan` | `POST /api/plan` | `200` `TrainingPlanResponseModel` (normalized) | `composer.ts` / MCP loopback `FizgigAPI` (retained on `/api/plan`) |

**Unowned Fizgig compatibility proxy routes (never prefixed with `/api/v1/*`):**
- Auth, prefs & telemetry: `/api/login`, `/api/logout`, `/api/state`, `/api/prefs`, `/api/stats` (gateway-enriched)
- Schema & form: `/api/schema`, `/api/presets`, `/api/preset`, `/api/form/state`, `/api/captions/trigger_check`
- Training, queue, history & media: `/api/run`, `/api/run/now`, `/api/run/sample_override`, `/api/start`, `/api/pause`, `/api/resume`, `/api/stop`, `/api/queue/{add,hold,start,remove,move,item}`, `/api/runs`, `/api/runs/loss`, `/api/samples`, `/api/checkpoints`, `/api/outputs`, `/api/thumb`, `/api/media`, `/api/download`, `/api/log`
- Fizgig datasets, prep & workbench: `/api/datasets`, `/api/captions`, `/api/captions/save`, `/api/prep/*`, `/api/studio/*`, `/api/profile/*`, `/api/royale/*`, `/api/metadata`
- [x] **P7.2** Define Pydantic request, response and error models for owned operations, including authentication, enumeration, nullability, byte limits, conflict and cancellation behavior. Starlette does not generate the required OpenAPI document from these models by itself. Choose and document a deterministic schema export command, pin dependencies and preserve stable operation IDs.
- [x] **P7.3** Export `contracts/openapi.yaml` from the Python source and route metadata. Add a reproducible command to generate frontend TypeScript types from it. Keep generated code in a clearly labeled directory. Avoid hand-maintained copies of generated models. Validate actual network data at runtime for untrusted and variable responses.
- [x] **P7.4** Add shared JSON fixtures under `contracts/fixtures/{training,datasets,captioning}/`. Include valid, warning, rejected, truncated, missing-field, null, zero and legacy alias examples. Use anonymized, deterministic values. Verify fixtures against actual ASGI responses and frontend parsers. Explicitly classify intentionally invalid fixtures.
- [x] **P7.5** Introduce versioned aliases incrementally for Podling-owned capabilities. Update one frontend consumer at a time. Check response status, headers, query encoding, input validation, error shape and permission parity. Keep an inventory of remaining callers on old paths.

**Remaining callers on legacy compatibility paths (after P7.5):**
- `frontend/src/features/composer/store/composer.ts` and MCP loopback `FizgigAPI.plan()` still call `POST /api/plan` (normalized identically to `POST /api/v1/training/plan`).
- External scripts/clients may still call `GET /ui-api/local/bundles` and `/api/dataset-captioner/*` (kept active with parity tests in `test_v1_alias_parity.py`).
- All unowned upstream Fizgig routes remain on `/api/*`.
- [x] **P7.6** Add CI regeneration and drift checks, including missing or untracked generated files. Regenerate twice from clean inputs and compare results. Demonstrate that changing a required response field without updating clients or fixtures fails CI. Update route and developer docs with the same change.

| Proposed namespace | Scope |
| --- | --- |
| `/api/v1/datasets/*` | Owned dataset operations |
| `/api/v1/captioning/*` | Caption job discovery, lifecycle and publication |
| `/api/v1/training/*` | Owned planning and orchestration |
| `/api/v1/system/*` | Owned catalog and telemetry |
| Existing `/api/*` and `/ui-api/local/bundles` | Upstream compatibility and existing callers during transition |
| `/mcp` and `/health` | Existing MCP transport and health surface |

### P7B — One gateway implementation for dev and production

- [x] **P7.7** Compare Node/Vite and Python behavior using the same fake upstream. Record login/CSRF handling, per-browser cookie isolation, catalog access, selected GPU, failed preference writes, auth expiry, streaming, disconnects and static media. Keep intentional development conveniences explicit.

### P7.7 Node/Vite proxy vs. Python gateway parity matrix

Observed against an identical loopback synthetic Fizgig upstream (setting `FIZGIG_PASSWORD`, `FIZGIG_MODEL_CATALOG`, and `FIZGIG_DATASET_ROOT`/`FIZGIG_DATASETS_ROOT`, without `FIZGIG_CAPTION_CONFIG`):

| Dimension | Legacy Node/Vite proxy (`frontend/server/fizgig-proxy.ts`) | Python HTTP gateway (`podling.api.app`) | Disposition |
| --- | --- | --- | --- |
| 1. Login & HTML CSRF `<meta name="fizgig-token">` | Does **not** inject `<meta name="fizgig-token">` or forward upstream root `Set-Cookie` headers (`has_meta=false`, `set_cookies=[]`). Holds one process-wide auto-login token/cookie. | Fetches `GET /` per request with caller `Cookie`, injects `<meta name="fizgig-token">`, and preserves multiple `Set-Cookie` headers (`['root_a=1; Path=/', 'root_b=2; Path=/']`). | **Divergence fixed in P7.8:** Vite HTML bootstrap fetches CSRF meta and `Set-Cookie` headers from Python. |
| 2. Per-browser cookie isolation | **Shared session bleed:** strips browser cookies and injects one auto-logged-in cookie (`session=auto-1; scope=test`) for both authenticated (`200`) and anonymous (`200`) clients. | **Strictly isolated:** forwards each browser's cookies statelessly and clears `httpx.AsyncClient.cookies` before/after every call (auth `200`, anon `401`). | **Bug fixed in P7.8:** remove shared Node session state; keep optional auto-login loopback-only & opt-in (`PODLING_DEV_AUTOLOGIN=1`). |
| 3. Local catalog (`/api/v1/system/bundles`, `/ui-api/local/bundles`) | Unauthenticated `200` direct filesystem read (no upstream session check; `externalRoots` present). | Session-gated against upstream `/api/state` (`401` anonymous, `200` authenticated; `externalRoots` present). | **Security divergence fixed in P7.8/P7.10:** delegate catalog reads to Python gateway. |
| 4. Selected GPU sync (`POST /api/prefs` -> `GET /api/stats`) | Duplicate `nvidia-smi`, `/proc/stat`, and `hwmon` collectors plus `activeCudaDeviceIndex` in Node process memory. | Single `TelemetryCollector` in `podling.domains.telemetry` using `podling.integrations.hardware` probes. | **Duplication retired in P7.10:** route `/api/stats` and `/api/prefs` exclusively through Python. |
| 5. Rejected preference writes (`ok: false` / `error`) | Checks `!prefsJson.error && prefsJson.ok !== false` before updating `activeCudaDeviceIndex` (`200` pass-through). | `extract_accepted_cuda_device()` checks the same condition so `active_cuda_device` stays unchanged (`200` pass-through). | Parity preserved via Python gateway. |
| 6. Auth expiry (`401`/`403` upstream) | Intercepts `401`/`403` and silently re-authenticates once with host password (never shows `LoginGateScreen`). | Stateless `401`/`403` pass-through so browser handles expiry cleanly via `LoginGateScreen`. | **Intentional dev convenience isolated:** opt-in loopback-only `PODLING_DEV_AUTOLOGIN=1` for local HTML login; default matches production. |
| 7. SSE streaming (`/api/log`) & disconnects | Streams chunked `text/event-stream` (`38` bytes), destroys Node stream on `req` close; forwards `Last-Event-ID`. | Streams raw chunks incrementally via `aiter_raw()` with `no-cache, no-transform` + `X-Accel-Buffering: no`, closes upstream in `finally`, forwards `Last-Event-ID`. | Verified incrementally in **P7.9** for both layers. |
| 8. Static assets & binary media (`/api/media`, `/api/thumb`, `/api/download`) | Preserves binary bytes (`000180ff`), `Cache-Control`, `Content-Disposition`, and raw percent-encoded queries; standalone `prod-server.ts` serves `dist/`. | Preserves binary bytes (`000180ff`), `cache-control`, `content-disposition`, raw query strings, and serves `FIZGIG_WEBUI_DIST` (`immutable` on `/assets/*`). | Production stays Python-only; **P7.9** tests exact bytes, Unicode queries, and multi-`Set-Cookie`. |
| 9. Owned routes (`/api/v1/captioning/*`, `/api/dataset-captioner/*`, `/api/v1/datasets/inspect`, `/api/plan`) | Proxies upstream (`404` on captioning & dataset inspect); skips `normalize_plan_response()` on `/api/plan`. | Owns `CaptionJobs` (`503` unconfigured, never leaks `404` upstream), `/api/v1/datasets/inspect` (`200`), and normalized `/api/plan` + `/api/v1/training/plan` (omitting `ok` when upstream omits it on valid empty lists). | **Gap fixed in P7.8:** all `/api/*` and `/ui-api/*` flow through Python. |

**Intentional local development conveniences retained:** Vite HMR/module serving (`@vite/client`, CSS/Vue transforms) and an explicit opt-in, loopback-only `PODLING_DEV_AUTOLOGIN=1` helper that logs an unauthenticated loopback browser into the gateway on initial HTML navigation without sharing cookies across clients or bundling secrets.
- [x] **P7.8** Route Vite development API calls to the Python gateway. Preserve hot reload and asset handling. Plan how the Vite-served HTML gets the correct CSRF token before application startup. Keep browser sessions independent. If local auto-login is retained, isolate it behind an explicit loopback-only development setting. Never send secrets to the built JavaScript bundle.
- [x] **P7.9** Verify `/api/log` streams incrementally, reconnects with the right cursor, and closes on navigation. Check binary media and download byte identity, content types, cache and disposition. Check URL-encoded Unicode paths and multiple Set-Cookie headers. Test authenticated and anonymous sessions concurrently.
- [x] **P7.10** Remove duplicate Node telemetry, catalog, preference and auth behavior only after parity passes. Inventory `bun run start`, `bun run preview`, scripts and external consumers before retiring or replacing the standalone server. Preserve a documented local fallback during rollout. The container must continue to serve the production bundle through Python.

**`prod-server.ts`, `bun run start`, and `bun run preview` caller inventory (P7.10):**

| Entry / caller | Uses `prod-server.ts`? | Role after P7.10 |
| --- | --- | --- |
| `Dockerfile` & `compose.yaml` | No | Serves `FIZGIG_WEBUI_DIST=/opt/podling-webui` exclusively via Python (`podling.api.app` under `podling.runtime.supervisor`); zero Node runtime in production image. |
| `frontend/playwright.config.ts` & `tests/browser/workspace.e2e.ts` | No | Intercepts `http://workspace.invalid` directly from `frontend/dist/`. |
| `frontend/package.json` (`"start": "bun server/prod-server.ts"`, `"preview": "vp preview"`) | `start` only | Local developer preview entry points forwarding `/api/*`, `/ui-api/*`, and HTML CSRF `<meta name="fizgig-token">` bootstrap statelessly to the Python gateway (`FIZGIG_API_URL`). |
| `README.md`, `frontend/README.md`, `frontend/AGENTS.md`, `docs/development/local-setup.md` | Documented | Updated to recommend `just dev` and production-identical Python serving (`FIZGIG_WEBUI_DIST=../frontend/dist`), with `bun run preview` / `bun run start` as local fallback. |
- [ ] **P7.11** Enforce import direction with focused CI checks. Domain logic must not import HTTP or MCP transport objects. Shared UI must not import feature stores. Ensure contract checks, linting, type checks, unit suites and browser tests gate the image build. Keep publishing conditions unchanged.
- [ ] **P7.exit** Verify fresh setup, dev login, hot reload, production image, all compatibility routes, generated artifacts, tests and documented smoke procedures. Record the remaining legacy surface, owner and retirement criteria. Do not delete compatibility paths solely because the current WebUI stopped calling them.

**Rollback** — restore the prior proxy configuration and old consumer path. Leave compatibility routes active. Avoid schema changes and proxy removal in the same commit.

## Validation playbook

Run commands from the repository root unless the block changes directory. These commands describe the **current** tree. The directory selection below also works immediately after P2. Update native commands, test locations and extras when later phases change them. Use a clean copy for broad formatting, mutation testing and packaging if the operator has uncommitted work.

### A. Inventory and isolated verification

```sh
git status -sb
git log -5 --oneline
git diff --stat
git diff --cached --stat
git ls-files '*AGENTS.md' '*spec.ts' '*.e2e.ts' '*/test_*.py'
```

For a clean copy of the staged result, inspect the index first. This exports tracked index content, including previously staged edits. It excludes ignored dependencies, unstaged files and untracked files. Use an isolated worktree instead when the index contains unrelated work or when tests need Git history.

```sh
check_dir=$(mktemp -d)
git checkout-index --all --prefix="$check_dir/"
printf '%s\n' "$check_dir"
```

Run the remaining checks inside the chosen checkout. Avoid broad cleanup commands in a shared workspace. Keep temporary credentials, models, SQLite files, test artifacts and private images out of source control.

### B. WebUI gate

```sh
(
  set -e
  cd frontend
  bun install --frozen-lockfile
  bun run format
  bun run check
  bun run typecheck
  bun test --coverage
  bun run test
  bun run build
  bunx playwright install --only-shell chromium
  bun run test:browser
)
```

Use `bunx playwright install --with-deps --only-shell chromium` in a clean CI environment that needs the system libraries. On subsequent local runs reuse installed dependencies and browser binaries. For timing-sensitive changes repeat `bun run test:browser --repeat-each=3 --workers=2` after building. Recheck the diff after formatting.

| Change | Focused checks before the full gate |
| --- | --- |
| HTTP, session, encoding | `bun run test src/api server/fizgig-proxy.spec.ts` |
| Composer and validation | `bun run test src/stores/dispatch.spec.ts src/stores/recipes.spec.ts src/stores/composer.spec.ts` |
| Cockpit and logs | `bun run test src/stores/monitor.spec.ts src/stores/run.spec.ts` |
| Captions and image viewer | `bun run test src/composables/dataset-captions.spec.ts src/utils/dataset-grid.spec.ts src/utils/image-viewport.spec.ts` |
| Block editing | `bun run test src/composables/block-weights.spec.ts src/utils/block-layout.spec.ts` |
| Browser workflows | `bun run build` then `bun run test:browser`. Playwright opens the production bundle against intercepted synthetic services. |

### C. Python gate

```sh
(
  set -e
  cd backend
  uv sync --locked --extra mcp
  uv run --locked --extra mcp ruff format --check src tests tools
  uv run --locked --extra mcp ruff check src tests tools
  uv run --locked --extra mcp basedpyright
  uv run --locked --extra mcp python -m unittest discover -s tests -v
)
```

Use `uv run --locked --extra mcp python -m unittest discover -s tests -p 'test_caption*.py' -v` for focused caption checks (nested discovery scans `tests/unit/`, `tests/integration/`, and `tests/contracts/`). The equivalent patterns `test_mcp.py`, `test_gateway_contracts.py`, `test_webui.py`, `test_catalog.py` and `test_runtime.py` cover other areas. Repeat with Python 3.12 in a temporary environment for packaging changes. To compare the baseline coverage methodology, run from the Python workspace with a disposable coverage file.

```sh
(
  set -e
  export COVERAGE_FILE="$(mktemp -d)/.coverage"
  uv run --extra mcp --with coverage coverage run --branch --source=src -m unittest discover -s tests
  uv run --extra mcp --with coverage coverage report -m
)
```

### D. Browser acceptance matrix

Use synthetic data and the scoped WebUI guide. Rebuild after code changes. Capture before/after evidence for layout work. Confirm outcomes and attempted writes. A screenshot alone cannot establish correctness.

| Area | Exercise | Pass condition |
| --- | --- | --- |
| Appearance | Light/dark, normal/large/xlarge text, both densities, sign-in, modal and initial load | No wrong-theme flash, clipped controls or unreadable chart labels. Theme and size survive reload. |
| Geometry | 1280×800, 1440×900, 1920×1080, narrow 390×844, 799/800/801px, 1279/1280/1281px | Aligned panels and toolbars, no unwanted page scroll, no unreachable footer, expected tabs or filmstrip, working keyboard focus. |
| Cockpit | Idle, active, paused, finished, archived, dismissed, overlapping history reads, log reconnect | Data belongs to the selected run. Stale responses do not overwrite it. Queue state survives resize and history deep links. |
| Composer | Incomplete dataset, changed preset, nested edit or device switch during planning, stale confirmation, invalid JSON, timeout | Correctly blocked submissions, exact accepted payload once, no implicit changes to live sampling. |
| Review | 10,000 synthetic rows, first/middle/end/back, resize, filtered next/previous, original failure, wheel, pinch, pan, fit, 100%, Escape | Current 1440×900 fixture mounts fewer than 100 grid images at sampled positions. Scrolling alone requests no additional originals. Correct selection, bounds, fallback label and focus return. |
| Caption Studio | Scroll edited rows out and back, clear a caption, batch failures, edit during save, switch folders and return | Fewer than 40 editors at the fixture’s end. Failed and later drafts survive. Writes target only the intended files. |
| Image Prep and Auto-Caption | Toggle overwrite after confirming, fail a job, cancel, retry, inspect/apply a variant | Options invalidate confirmation, failures remain visible, controls recover, generation alone creates no caption sidecars. |
| Workbench | Switch checkpoints mid-load, change weights, reset, export, inspect metadata | Server IDs and target are correct. No invalid weights, inherited overwrite or hidden export. |
| System and auth | Missing GPU, rejected preferences, expired session, failed login, fresh anonymous client | Correct device, no session leakage, no protected media before auth, clear recovery. |

The existing nine Chromium cases cover a subset of this matrix. Add tests for missing cases as each relevant module moves. An earlier continuous-scroll check at 1440×900 requested all 10,000 synthetic JPEG thumbnails, peaked at 54 mounted grid thumbnails and observed 16.4–16.7 MiB of post-GC JavaScript heap after warm-up. These figures describe one local run. The automated browser test samples positions using synthetic SVG images, so it cannot reproduce the JPEG memory measurement. The current grid loads metadata for the whole dataset and virtualizes mounted rows. It does not implement server-side metadata pagination. When profiling, record viewport, fixture, browser, cold/warm state, mounted elements, original and thumbnail requests, frame intervals and post-GC heap. Track decoded image memory and GPU memory separately when available. Avoid timing gates tied to one developer machine.

### E. Packaging and smoke

```sh
docker build --tag podling:migration-check .
docker image inspect podling:migration-check --format '{{json .Config.Cmd}} {{json .Config.ExposedPorts}}'
```

Check that the configured dist directory contains `index.html` and assets. Test a disposable instance with a fake upstream, synthetic state, isolated credentials and non-conflicting loopback ports. Exercise startup, health, SPA deep links, API forwarding, signal shutdown and child cleanup. Check that production requires no Node process at runtime. Keep real volumes, GPU devices and operator credentials out of this instance.

For an authorized, already running target, use the following read-only probes from the Python workspace. Supply the correct URL and credential-file paths through your environment. Verify deployment-specific assumptions in `tools/smoke.py`, including expected output directory and password mode, before running it. Do not print secret contents.

```sh
uv run --locked --extra mcp python -m fizgig_mcp.smoke_test --url "$MCP_URL" --token-file "$MCP_TOKEN_FILE"
uv run --locked --extra mcp python tools/smoke.py --url "$WEBUI_URL" --password-file "$WEBUI_PASSWORD_FILE"
```

A running deployment may still contain the previous build. Record the tested image revision. Do not claim new-code coverage from an older live service. If an external dependency is unavailable, record the missing evidence, run unaffected checks and leave the dependent exit item open.

### F. Phase close and handoff

- Compare suite counts, check for skipped or undiscovered tests and review every changed contract. Run `git diff --check`, `git diff --cached --check` and `git status -sb`. Inspect the staged diff for unrelated files, generated output and sensitive data.
- Include the test that would fail if the key guarantee were removed. For especially risky work, demonstrate that failure in an isolated copy and restore it there. Never inject faults into a real worker, real data or the shared worktree.
- Record versions, commands, pass/fail counts, evidence locations, known limitations and rollback steps. Keep screenshots and logs sanitized. Do not check a phase exit on a partial pass.

| Task | Revision or change | Evidence | Remaining work |
| --- | --- | --- | --- |
| P0.1–P0.2 | `d04f39d` and baseline commits above | Inventory, 96 WebUI specs, 47 Python tests, 9 Chromium scenarios, read-only MCP smoke and six negative controls | Re-establish current baseline when implementation starts. |
| P0.3–P0.4 | Planning documents on top of `d04f39d` | Clean index export passed B and C, including 96 TypeScript tests, 9 Chromium scenarios and 47 Python tests. Checked 33 local links, tracker IDs, shell syntax and diff whitespace. | Begin P1.1. All architecture changes remain open. Packaging and live smoke were outside this documentation change. |
| P1.1 | Expanded root `README.md` (baseline `3df0876`; pre-existing unstaged edits kept intact in `KpiMetricsStrip.vue`, `DatasetCaptionJobs.vue`, `DatasetCaptionStudio.vue`). | Local link checker (`LINK_CHECK_OK`) and `git diff --check` passed. | Proceed to P1.2. |
| P1.2 | Added root `AGENTS.md` and linked it from `README.md` (after `132e116`). | Link checker confirmed zero new broken links (only pre-existing `docs/05` and `docs/07` links scheduled for P1.5); `git diff --cached --check` passed. | Proceed to P1.3. |
| P1.3 | Audited and rewrote `mcp/AGENTS.md` and `mcp/README.md` to match actual source (after `6fefbbd`). | Verified 28 discovered MCP tools match documented names; removed stale tool names, `stdio`, `test_upstream.py`, `tools/upstream/check.py`, SHA256/symlink claims, and upstream supervision claim. | Proceed to P1.4. |
| P1.4 | Created `docs/architecture/overview.md` and `docs/decisions/0001-modular-monorepo.md` (after `f66a87c`). | Link checker confirmed zero new broken links; `git diff --cached --check` passed. | Proceed to P1.5. |
| P1.5 | Moved `docs/01`–`07` and `docs/review/` to `docs/archive/` with historical banners and repaired links; added `docs/archive/README.md`, `docs/development/local-setup.md`, `docs/deployment/container.md`, `docs/features/workspaces-and-api.md`; rewrote `docs/README.md` (after `e3bb8d8`). | Link checker reported `LINK_CHECK_OK` with zero broken links across all tracked Markdown/HTML docs; `git diff --cached --check` passed. | Proceed to P1.6. |
| P1.6 | Added root `justfile` with all 12 recipes (`setup`, `dev`, `dev-frontend`, `dev-backend`, `check`, `test`, `test-frontend`, `test-backend`, `test-browser`, `coverage`, `build`, `smoke`) and updated `README.md`, `AGENTS.md`, and `docs/development/local-setup.md` (after `15a2ccc`). | `just --list`, explicit-target `just smoke` exit-2 guard, and clean-export `just check && just test && just test-browser` passed (96 TS, 47 Python, 9 Chromium). | Proceed to P1.7. |
| P1.7 | Added `compose.yaml` (`name: podling-local`, loopback bindings, runtime secret, required mounts, optional `captioning` profile) and documented it in `docs/deployment/container.md` and `README.md` (after `ba5e122`). | `docker compose --env-file /dev/null -p podling-cfg-test -f compose.yaml config --quiet` passed both default and `--profile captioning` with synthetic temp secret/dirs (Docker Compose 5.8.1 requires `--env-file /dev/null` when `.env` is absent); link check and `git diff --cached --check` passed. | Proceed to P1.8. |
| P1.8 | Relocated `examples/*` to `config/captioning/`, added `config/examples/models.json` and `config/README.md` with migration notes, updated `compose.yaml` and active links, and added `test_shipped_config_fixtures_parse_without_daemon_launch` in `mcp/tests/test_caption_jobs.py` (after `811b547`). | Python suite passed **48 tests** (up from 47; 153 total distinct tests), Ruff/Basedpyright clean, Compose `--env-file /dev/null` config valid (default + `captioning`), link checker reported `LINK_CHECK_OK`. | Proceed to P1.exit. |
| P1.exit | Verified clean index export (`git checkout-index --all`) after `0e36e91` (`Bun 1.5.0`, `uv 0.14.0`, `just 1.60.0`, `Docker 29.10.2`, `Docker Compose 5.8.1`). | Clean export passed `just --list`, `just setup`, `just check`, `just test` (**96 TS [Bun + Vitest]**, **48 Python**), `just test-browser` (**9 Chromium**; **153 distinct tests** total), `docker compose --env-file /dev/null -p podling-p1-exit -f compose.yaml config --quiet` (default + `--profile captioning`), and `LINK_CHECK_OK (201 tracked files)`. Live `podling` and `fizgig` containers untouched; no real work started. | Begin P2.1. |
| P2.1 | Audited all references matching `webui/|mcp/|working-directory:|fizgig_mcp|fizgig_local` and added the classification table to `plan.md` (after `1de7087`). | `git grep` inventory complete; link checker and `git diff --cached --check` passed. | Proceed to P2.2. |
| P2.2 | Moved `webui/` to `frontend/` via `git mv` and updated `Dockerfile`, `.github/workflows/ci.yml`, `justfile`, `frontend/{AGENTS,README}.md`, root docs, `docs/`, and active `plan.md` link (after `e507f3c`). Kept `FIZGIG_WEBUI_DIST=/opt/podling-webui` and Vite `@`/`@shared` aliases unchanged. | Confirmed `R100` staged renames on all 3 pre-existing dirty `.vue` files (unstaged edits kept intact under `frontend/src/components/`). Clean staged export passed `bun install --frozen-lockfile`, `bun run check`, `bun run typecheck`, `bun test`, `bun run test` (**96 TS**), `bun run build`, `bun run test:browser` (**9 Chromium**); link checker passed. | Proceed to P2.3. |
| P2.3 | Moved `mcp/` to `backend/` via `git mv`, rebuilt `backend/.venv` via `uv sync --locked --extra mcp`, and updated `Dockerfile`, `.github/workflows/ci.yml`, `justfile`, `backend/{AGENTS,README}.md`, root docs, `docs/`, and active `plan.md` link (after `d688deb`). Retained `fizgig_mcp`, `fizgig_local`, `--extra mcp`, `/mcp`, and supervisor CMD unchanged. | `ruff format --check`, `ruff check`, `basedpyright`, and `unittest discover` passed (**48 Python tests**, 0 errors/warnings); link checker reported `LINK_CHECK_OK`. | Proceed to P2.4. |
| P2.4 | Added `.dockerignore` excluding `.git`, `.github`, virtualenvs, `node_modules`, `dist`, caches, `.env*`, `*.local`, `*.sqlite3*`, and `docs` (after `f15e121`). | Completely isolated clean export (no symlinks, unset credentials, nonexistent `FIZGIG_MODEL_CATALOG`, no `webui/` or `mcp/`) passed `just setup`, `just check`, `just test` (**96 TS**, **48 Python**), and `just test-browser` (**9 Chromium**). | Proceed to P2.5. |
| P2.5 | Audited post-rename references and rename detection across `d688deb` and `f15e121` (after `ea0a0e6`). | Zero stale active `webui/` or `mcp/` directory paths; `136` renames in P2.2 (`R100` on 3 dirty `.vue` files) and `24` renames in P2.3; link check and `git diff --cached --check` passed. | Proceed to P2.exit. |
| P2.exit | Updated Validation Playbook Sections B and C to `cd frontend` / `cd backend`; built `podling:migration-check` from clean staged index export (`docker build` 950.8 kB context) and ran disposable fake-upstream container smoke test (after `ef44c16`). | Image CMD `["python","-m","fizgig_mcp.supervise"]`, ports `8081/tcp` & `8083/tcp`, `ASSETS_AND_NO_NODE_OK`, `fizgig_local --help` OK, `/health` `{"status":"ok"}`, anon `/mcp` `401`, `/composer` CSRF meta OK, `tools/smoke.py` PASS, `docker stop` exit code `0`, cleaned up temp containers/network/image; live `podling` and `fizgig` untouched. Combined with clean lockfile suites from P2.4 (**96 TS + 48 Python + 9 Chromium = 153 tests**). | Hand back for Phase P3 detailed planning. |
| P3.1 | Inventoried `frontend/src` local imports, cross-workspace store consumers, and boundary overlaps; captured 12 synthetic 1440×900 baseline screenshots and `requests.json` into scratch `p3-baseline/` (after `a1b4f71`). | Reusable `capture-p3-screenshots.mjs` ran cleanly against staged production `dist/` with zero page errors; link check and `git diff --cached --check` passed. | Proceed to P3.2. |
| P3.2 | Moved `main.ts`, `App.vue`, `AppHeader.vue`, `TopTelemetryBar.vue`, and `LoginGateScreen.vue` to `src/app/`, extracted `src/app/router.ts`, and updated `frontend/index.html` (after `e5f9428`). | Clean staged export passed `bun run check`, `bun run typecheck`, `bun test`, `bun run test` (**96 TS / 19 files**), `bun run build`, and `bun run test:browser` (**9 Chromium**). Pre-existing 3 dirty `.vue` files untouched. | Proceed to P3.3. |
| P3.3 | Moved `Base*`, `PlanOverlayPopup.vue` (decoupled from Pinia via props/emits), `WorkspaceLayout.vue`, and `use-workspace-tab.ts` under `src/shared/{ui,layout,navigation}/`, moved `overlay.{ts,spec.ts}` to `src/app/`, updated 45 clean consumers, and kept a 2-line compatibility shim at `src/components/common/index.ts` for the dirty caption components (after `4332a7c`). | `git grep -n 'stores/' -- frontend/src/shared/` returned empty; clean staged export passed `bun run check`, `bun run typecheck`, `bun test`, `bun run test` (**96 TS / 19 files**), `bun run build`, and `bun run test:browser` (**9 Chromium**). | Proceed to P3.4. |
| P3.4 | Moved `client.{ts,spec.ts}` to `src/shared/api/`, `shared/types.ts` to `src/shared/types/index.ts`, split `schemas.{ts,spec.ts}` into `src/shared/api/datasets.{ts,spec.ts}` and `src/stores/run-schemas.{ts,spec.ts}`, moved Workbench URLs to `workbench-urls.ts` and Composer request types to `src/stores/composer-types.ts`, updated 49 clean consumers, and kept 1-line compatibility shims at `src/api/client.ts` and `shared/types.ts` for the 3 dirty `.vue` files (after `9a02491`). | Clean staged export passed `bun run check`, `bun run typecheck`, `bun test`, `bun run test` (**96 TS / 20 files**), `bun run build`, and `bun run test:browser` (**9 Chromium**). | Proceed to P3.5. |
| P3.5 | Moved `format.{ts,spec.ts}` (including `formatBytes`), `hardware.{ts,spec.ts}`, and `http.ts` under `src/shared/{utils,testing}/`; colocated `dataset-grid`, `image-viewport`, `block-layout`, and `run-history` (with specs) in their feature directories; moved `browser/` to `tests/browser/` and updated `playwright.config.ts`, `tsconfig.node.json`, `package.json`, and `frontend/AGENTS.md`; kept 2-line shim at `src/utils/index.ts` for dirty `KpiMetricsStrip.vue` (after `53deb70`). | Clean staged export passed `bun run check`, `bun run lint`, `bun run typecheck`, `bun test`, `bun run test` (**96 TS / 20 files**), `bun run build`, `bun run test:browser` (**9 Chromium**), and `LINK_CHECK_OK`. | Proceed to P3.6. |
| P3.6 | Moved `src/app.css` to `src/styles/index.css`, updated `main.ts` and `WorkspaceLayout.vue` `@reference`, removed fragile `.batch-editor` global descendant selectors in favor of explicit `flex-wrap` and `text-white` classes (staged via index blob on `DatasetCaptionStudio.vue` so unstaged Auto-Caption edits stay untouched), and added computed-style regression assertions in `tests/browser/workspace.e2e.ts` (after `d5cb0b9`). | Clean staged export passed full WebUI gate (**96 TS / 20 files**, **9 Chromium**), `LINK_CHECK_OK`, and 12-screenshot + `requests.json` diff against `p3-baseline/`. | Hand back for Phase P3B planning. |
| P3.7 | Moved `DatasetsPage.vue`, Review (`DatasetReview`, `DatasetImage`, `DatasetLightbox`, `use-image-viewport`, `image-viewport{,.spec}`), Image Prep (`DatasetImagePrep`, `use-image-prep`), and shared grid/session (`VirtualDatasetGrid`, `dataset-grid{,.spec}`, `use-dataset-captions`, `dataset-captions.spec`) to `src/features/datasets/`; updated `router.ts`, internal imports, and only line 8 of `DatasetCaptionStudio.vue` via index blob (keeping unstaged Auto-Caption edits intact) (after `cabc6ab`). | Clean staged export passed `bun run check`, `bun run typecheck`, `bun test`, `bun run test` (**96 TS / 20 files**), `bun run build`, and `bun run test:browser` (**9 Chromium**, including 10,000-entry virtualization and full-res selection). | Proceed to P3.8. |
| P3.8 | Split Caption Studio (`caption-editor/{caption-filter,use-bulk-caption-tools,CaptionUtilityDrawer,CaptionEditorRow,DatasetCaptionStudio}`) and Auto-Caption (`auto-caption/{use-caption-job,AutoCaptionConfigBar,AutoCaptionProgressCard,AutoCaptionPreviewGrid,AutoCaptionPanel}`), deliberately reconciling the pre-existing local Auto-Caption utility-drawer and compact job card edits into the new modules. Removed superseded monoliths and temporary `src/components/common/index.ts` and `src/api/client.ts` shims; added 3 unit specs and 1 Playwright Auto-Caption workflow test (after `69d65e7`). | Clean staged export passed `bun run check`, `bun run typecheck`, `bun test`, `bun run test` (**102 TS / 23 files**), `bun run build`, and `bun run test:browser` (**10 Chromium**). | Proceed to P3.9. |
| P3.9 | Moved Workbench page, header/URLs/status helpers (`shared/`), Block Studio (`block-studio/`), Profiler (`profiler/`), LoRA Royale (`royale/`), and Metadata (`metadata/`) under `src/features/workbench/`; updated `router.ts`, internal imports, and expanded Playwright test for overwrite consent reset on source change plus Profiler/Metadata tool switching preserving checkpoint selection (after `ddaa49d`). | Clean staged export passed `bun run check`, `bun run typecheck`, `bun test`, `bun run test` (**102 TS / 23 files**), `bun run build`, and `bun run test:browser` (**10 Chromium**). | Proceed to P3.10. |
| P3.10 | Moved Composer, Essential cards, Expert tuning, Schema controls, submission composables, and Composer/Schema stores under `src/features/composer/` with narrow `index.ts` exports. Extracted `schema-field-meta.{ts,spec.ts}` and `SchemaSplitControl.vue` from `SchemaField.vue`. Added acyclic app-provided workspace bridges (`src/shared/navigation/workspace-bridges.ts`, provided in `App.vue`) so Cockpit and System do not import Composer/Schema stores directly (after `f773d70`). | Clean staged export passed `bun run check`, `bun run typecheck`, `bun test`, `bun run test` (**105 TS / 24 files**), `bun run build`, and `bun run test:browser` (**10 Chromium**). | Proceed to P3.11. |
| P3.11 | Moved Cockpit page, monitor/queue/history/telemetry components, session composable, and run store under `src/features/cockpit/` with narrow `index.ts` exports. Preserved pre-existing unstaged `wrap-break-word` edit on `monitor/KpiMetricsStrip.vue` while updating its legacy imports via index blob. Split `LossChartCanvas.vue` (`loss-series.ts`, `loss-geometry.ts`, `loss-series.spec.ts`) and `SampleMatrixGrid.vue` (`sample-matrix.ts`, `sample-matrix.spec.ts`, `SampleMatrixTable.vue`, `SampleCarouselView.vue`, `SampleCompareModal.vue`) (after `7136b26`). | Clean staged export passed `bun run check`, `bun run typecheck`, `bun test`, `bun run test` (**109 TS / 26 files**), `bun run build`, and `bun run test:browser` (**10 Chromium**). | Proceed to P3.12. |
| P3.12 | Moved System page, 4 settings/telemetry/catalog cards, and `system` store under `src/features/system/` with narrow `index.ts` exports; updated app and composer imports; expanded `system.spec.ts` to cover compact density, font scaling, rejected `/api/prefs` writes, and missing-GPU fallback (after `aa55dd7`). | Clean staged export passed `bun run check`, `bun run typecheck`, `bun test`, `bun run test` (**111 TS / 26 files**), `bun run build`, and `bun run test:browser` (**10 Chromium**). | Proceed to P3.13. |
| P3.13 | Removed legacy `src/utils/index.ts` and `frontend/shared/types.ts` shims, empty legacy directories, and unused `@shared` alias/include entries in `vite.config.ts`, `tsconfig.json`, `tsconfig.node.json`, and `package.json`. Added `tests/architecture-boundaries.spec.ts` enforcing shared isolation, acyclic feature DAG, and empty obsolete dirs (after `5653640`). | Clean staged export passed `bun run check`, `bun run lint`, `bun run typecheck`, `bun test`, `bun run test` (**114 TS / 27 files**), `bun run build`, and `bun run test:browser` (**10 Chromium**); negative-control injection into `BaseButton.vue` in a throwaway copy failed `bun test` with exit code 1 as expected. | Proceed to P3.exit. |
| P3.exit | Updated `frontend/AGENTS.md`, `frontend/README.md`, and 11 historical source links in `docs/archive/07-webui-design-review.md` to match `frontend/src/{app,features,shared,styles}/` and `frontend/tests/` (after `a65d764`). | Clean staged export passed `just check`, `just test` (**114 TS / 27 files [Bun & Vitest] + 48 Python = 172 total tests**), `just test-browser` (**10 Chromium**), and `LINK_CHECK_OK (25 tracked files)`. Production visual & request diff vs `p3-baseline/`: **10/12 screenshots pixel-identical** with identical requests; **2 intentional diffs** (`datasets-captions-dark.png`, `datasets-captions-light.png`) from the deliberate `P3.8` Auto-Caption reconciliation moving the eager top `"Generate captions"` `<details>` bar into the collapsible `"Auto-Caption"` utility button/drawer — deferring `GET /api/dataset-captioner/{options,latest}` until opened and raising visible virtualized thumbnails (`GET /api/thumb`) from 18 to 21. Pre-existing unstaged `wrap-break-word` edit preserved in `frontend/src/features/cockpit/monitor/KpiMetricsStrip.vue`. | Hand back for Phase P4 planning. |
| P4.1 | Captured Python baseline snapshots (`mcp-tools-28.json`, `routes.json`, `cli-help.json`, `wheel-files.json`) into scratch `p4-baseline/` and recorded entry points, route order, wheel files, and `FIZGIG_*` env inventory in `plan.md` (after `b1c6945`). Also resynced `backend/.venv` editable `.pth` back to `/srv/project/github/podling/backend` after the earlier symlinked `/tmp` `just check` run. | Confirmed 28 MCP tools (SHA-256 `9a2f16b235d1eefececf077a731064a47d36087f96298ac5ff45241012b37ea0`), 5 gateway routes, 2 MCP routes, 3 CLI `--help` outputs, and 15 wheel entries; `git diff --cached --check` passed. | Proceed to P4.2. |
| P4.2 | Added `backend/src/podling/__init__.py`, declared direct runtime dependencies (`httpx2`, `pillow`, `pydantic`, `pyyaml`, `starlette`, `uvicorn`) in `backend/pyproject.toml` while retaining `--extra mcp`, updated `uv.lock` via `uv lock --offline`, and moved `caption_jobs.py` intact to `podling/caption_jobs.py` behind a thin `fizgig_mcp/caption_jobs.py` compatibility shim (after `3e1e80f`). | Verified `uv.lock` changed only `podling` metadata; Ruff format/check, Basedpyright, and `unittest discover` (**48 Python tests**) passed; clean-export wheel installed outside repo on Python 3.12 passed both gateway-only (`podling`, `podling.caption_jobs`, `fizgig_mcp.webui`, `fizgig_mcp.caption_jobs`, `fizgig_local.catalog`) and `[mcp]` (`fizgig_mcp.server`, `fizgig_mcp.adapter`) imports. | Proceed to P4.3. |
| P4.3 | Added `podling/core/{errors,redaction,paths,config}.py` with frozen `CaptionRuntimeConfig`, `GatewayConfig`, `McpConfig`, and `DataRootsConfig` resolved exclusively via `from_env()` (no secret reads on import; distinct upstream vs loopback URL validation; distinct `FIZGIG_DATASET_ROOT` vs `FIZGIG_DATASETS_ROOT`), plus `backend/tests/test_core_config.py` (after `6d3b743`). | Ruff format/check, Basedpyright, and `unittest discover` (**53 Python tests**) passed. | Proceed to P4.4. |
| P4.4 | Extracted Starlette ASGI composition, lifespan, session helpers, and route handlers into `podling/api/{app,dependencies,__main__,_telemetry,middleware/session,routes/{catalog,captioning,proxy,spa}}.py`; converted `fizgig_mcp/webui.py` into a thin compatibility shim (after `f863ab9`). | Ruff format/check, Basedpyright, `unittest discover` (**53 Python tests**), and exact route-table comparison against `p4-baseline/routes.json` passed (`catalog` and `caption` ahead of generic `/api/{rest:path}`, SPA fallback last). | Proceed to P4.5. |
| P4.5 | Split hardware probes (`podling/integrations/hardware/{nvidia_smi,linux_cpu}.py`) from telemetry cache and physical GPU index selection (`podling/domains/telemetry/collector.py`), removed `podling/api/_telemetry.py`, wired `podling/api/` and `fizgig_mcp/webui.py`, and added `backend/tests/test_telemetry.py` (after `7454fbb`). | Ruff format/check, Basedpyright, and `unittest discover` (**59 Python tests**) passed. | Proceed to P4.6. |
| P4.6 | Extracted MCP bearer middleware/host checks (`podling/mcp/auth.py`), server lifecycle (`podling/mcp/{server,__main__}.py`), temporary `_client.py`, and grouped 28 named tools (`podling/mcp/tools/{monitoring,training,datasets,catalog}.py`). Converted `fizgig_mcp/{server,adapter}.py` into thin compatibility shims (retaining `os` attribute in `adapter.py` for existing test patch) (after `de51b8e`). | Ruff format/check, Basedpyright, `unittest discover` (**59 Python tests**), exact 28-tool discovery SHA-256 (`9a2f16b235d1eefececf077a731064a47d36087f96298ac5ff45241012b37ea0`), and MCP route-table comparison vs `p4-baseline/` passed identically. | Proceed to P4.7. |
| P4.7 | Extracted Fizgig integration (`podling/integrations/fizgig/{schemas,authentication,client}.py`), separating stateless browser session forwarding from loopback `FizgigServiceAuth`; added `podling/mcp/api_bridge.py` (`FizgigClientError` -> `ToolError`); removed `podling/mcp/_client.py`; wired `podling/api/` and `podling/mcp/`; added `backend/tests/test_fizgig_client.py` (8 MiB limit, single 401 refresh, zero replay on `ReadTimeout`/`ConnectError`/`RemoteProtocolError`) (after `d3eedf2`). | Ruff format/check, Basedpyright, and `unittest discover` (**61 Python tests**) passed. | Proceed to P4.8. |
| P4.8 | Moved `catalog.py` to `podling/domains/catalog/catalog.py` (reusing `podling.core.paths.resolve_inside_root`), `offline.py` to `podling/runtime/offline.py`, and `__main__.py` to `podling/runtime/cli.py`; updated `podling/mcp/tools/catalog.py`; replaced `fizgig_local/{catalog,offline,__main__}.py` with thin compatibility shims (after `36b6738`). | Ruff format/check, Basedpyright, `unittest discover` (**61 Python tests**), and `python -m fizgig_local --help` / `python -m podling.runtime.cli --help` parity vs `p4-baseline/cli-help.json` passed. | Proceed to P4.9. |
| P4.9 | Moved supervisor to `podling/runtime/supervisor.py` (spawning `podling.api.app` and `podling.mcp.server`), converted `fizgig_mcp/supervise.py` to a compatibility shim, updated `Dockerfile` `CMD`, `justfile`, `AGENTS.md`, `README.md`, `docs/architecture/overview.md`, and `docs/deployment/container.md` together, and added import-purity test in `backend/tests/test_runtime.py` (after `ef06284`). | Ruff format/check, Basedpyright, and `unittest discover` (**62 Python tests**, confirming zero `Popen`/hardware/audit-hook side effects on importing every module under `podling`, `fizgig_mcp`, and `fizgig_local`) passed. | Proceed to P4.10. |
| P4.10 | Organized `backend/tests/` into `unit/`, `integration/`, and `contracts/` with `__init__.py` markers; extracted read-only smoke logic into `podling/runtime/smoke.py` (lazy `mcp` imports) behind `fizgig_mcp/smoke_test.py`, `tools/smoke.py`, and `scripts/smoke/{mcp_smoke,webui_smoke}.py`; added `tests/contracts/test_compatibility_surfaces.py` (28-tool SHA-256, route tables, shim identity, CLI help); updated `pyproject.toml`, `.github/workflows/ci.yml`, `backend/{AGENTS,README}.md`, and `plan.md` Section C (after `51749ab`). | Ruff format/check, Basedpyright (`0 errors`), Python 3.15 & 3.12 nested `unittest discover` (**66 Python tests** across 11 files), and `LINK_CHECK_OK` passed. | Proceed to P4.exit. |
| P4.exit | Verified clean index export (`4ab73eb`) across full language gates, outside-repo Python 3.12 wheel installs, `p4-baseline` parity, Docker build, and isolated fake-upstream container smoke tests. | Clean export passed `just check`, `just test` (**114 TS / 27 files [Bun & Vitest] + 66 Python / 11 files**), `just test-browser` (**10 Chromium**; **190 total distinct tests**), and Python 3.12 nested `unittest discover` (**66 tests**). Outside-repo Python 3.12 wheel checks passed both gateway-only (`mcp`/`ruff`/`basedpyright` absent) and `[mcp]` (dev deps absent), matching `p4-baseline` **28-tool JSON byte-for-byte** (SHA-256 `9a2f16b235d1eefececf077a731064a47d36087f96298ac5ff45241012b37ea0`) and both ordered route tables. Note: `argparse` default `prog` in `podling/runtime/{cli,smoke}.py` renders `usage: __main__.py` (`fizgig_local`) and `usage: smoke_test.py` (`fizgig_mcp.smoke_test`) instead of `python -m ...`; all flags and descriptions are unchanged, and `tools/smoke.py` matches byte-for-byte. Isolated `podling:p4-check` image passed: `CMD ["python","-m","podling.runtime.supervisor"]`, ports `8081/tcp` & `8083/tcp`, `/opt/podling-webui` assets, no `node`, CLI `--help`, supervisor child-failure exit (`rc=1`), unreachable `/health` (`503 {"status":"unavailable"}`), fake-upstream `/health` (`200 {"status":"ok"}`), anon `/mcp` (`401`), `/composer` CSRF meta + immutable `/assets/` cache header, **all 4 smoke invocations** (`fizgig_mcp.smoke_test`, `scripts/smoke/mcp_smoke.py`, `tools/smoke.py`, `scripts/smoke/webui_smoke.py` — 28 tools + 10 read-only calls + UI auth PASS), and `docker stop` exit `0`. Temp containers/network/image/dir cleaned; `LINK_CHECK_OK (25 files)`; live `podling` and `fizgig` containers untouched; pre-existing unstaged `wrap-break-word` edit preserved in `KpiMetricsStrip.vue`. | Hand back for Phase P5 planning. |
| P5.1 | Froze synthetic captioning baseline (`dataset/`, `presets.yaml`, `daemon.yaml`, immutable `pre-move-jobs.sqlite3`, `api-baseline.json`) in scratch `p5-baseline/` against `a907298` and documented the contract in `plan.md`. | Verified 12-row preview cap (`total=15, generated=14, failed=1`), `variants` lists, SQLite table schema, 16 error responses (`400/401/403/404/409/413/415/422/502/503`), `"short"` apply (`14` files, SHA-256 `17033c0039a9869bbe99e17778a521262e09b0384e7234adfbd75c3328e68a61`), re-apply skip (`14`), and `LINK_CHECK_OK`. | Proceed to P5.2. |
| P5.2 | Extracted strict captioning models and config validation to `podling/domains/captioning/models.py` and SQLite persistence to `podling/domains/captioning/repository.py`; wired `podling/caption_jobs.py` façade (preserving `jobs.sqlite3` schema and `fizgig_mcp.caption_jobs` shim); added `backend/tests/unit/test_captioning_models_repo.py` (after `37a6d93`). | Ruff format/check (`80 files`), Basedpyright (`0 errors`), and `unittest discover` (**70 Python tests**) passed. | Proceed to P5.3. |
| P5.3 | Extracted folder resolution, image eligibility, source stamps, and EXIF JPEG encoding to `podling/domains/captioning/images.py`; wired `podling/caption_jobs.py` façade; added `backend/tests/unit/test_captioning_images.py` (Unicode, escapes, symlinks, hidden files, broken sidecars, duplicate case-folded stems, post-filter `limit`, EXIF transpose, malformed bytes, stamp invalidation) (after `ce66d13`). | Ruff format/check (`82 files`), Basedpyright (`0 errors`), and `unittest discover` (**73 Python tests**) passed. | Proceed to P5.4. |
| P5.4 | Extracted llama HTTP client (`podling/integrations/llama/client.py`) and owned local daemon lifecycle (`podling/integrations/llama/daemon.py`) without importing `podling.domains.*`; wired `CaptionJobs.daemon()`/`generate()` façades; added `backend/tests/unit/test_llama_integration.py` (remote health, HTTP/JSON/length/empty/timeout errors, port-in-use refusal without spawn, early exit, startup timeout, cancel, and `SIGTERM`->`SIGKILL` escalation) (after `e9ec2d2`). | Ruff format/check (`86 files`), Basedpyright (`0 errors`), and `unittest discover` (**78 Python tests**, including existing close-before-first-step & cancel tests) passed. | Hand back for Phase P5 Part B (`P5.5`–`P5.8`, `P5.exit`) planning. |
| P5.5 | Extracted ordered pipeline stages and per-image error isolation into `podling/domains/captioning/pipeline.py`; wired `CaptionJobs.run()`/`process_image()`; added `backend/tests/unit/test_captioning_pipeline.py` (witness independence, image attachment, draft presence/absence, formatter validation, isolated source/formatter failures) (after `1a73458`). | Ruff format/check (`88 files`), Basedpyright (`0 errors`), and `unittest discover` (**81 Python tests**) passed. | Proceed to P5.6. |
| P5.6 | Extracted explicit no-clobber sidecar publishing (`os.link`) and trigger prefix deduplication into `podling/domains/captioning/publishing.py`; wired `CaptionJobs.apply()`; added `backend/tests/unit/test_captioning_publishing.py` (409 on non-complete states, missing variant, trigger dedup, modified/deleted/symlinked/collided/manual rechecks, idempotency, zero leftover temps) (after `01930b0`). | Ruff format/check (`90 files`), Basedpyright (`0 errors`), and `unittest discover` (**84 Python tests**) passed. | Proceed to P5.7. |
| P5.7 | Kept manual MCP `get_caption`/`set_caption` separate in `podling/mcp/tools/datasets.py` with explicit UTF-8 encoding; added `backend/tests/unit/test_manual_caption_separation.py` (exact 65,536-byte ASCII & UTF-8 boundaries, over-limit rejection, read size cap, secret redaction, valid & broken symlink refusal, temp cleanup, and atomic overwrite vs batch no-clobber contrast) (after `de0b5d3`). | Ruff format/check (`91 files`), Basedpyright (`0 errors`), and `unittest discover` (**86 Python tests**) passed. | Proceed to P5.8. |
| P5.8 | Extracted `CaptionJobs` orchestration service to `podling/domains/captioning/service.py`; converted `podling/caption_jobs.py` to a compatibility shim; wired `podling/api/{app,dependencies,routes/captioning}.py` directly to `podling.domains.captioning`; added domain transport-isolation & shim-identity assertions in `test_compatibility_surfaces.py`, `test_captioning_service.py`, and `test_captioning_gateway.py` (ASGI options/latest/start/status/cancel/apply, 401/403/415/exact 8,192-byte 202 vs 8,193-byte 413/422); updated `backend/{AGENTS,README}.md` (after `4dfcb74`). | Ruff format/check (`94 files`), Basedpyright (`0 errors`), `unittest discover` (**91 Python tests**), and `LINK_CHECK_OK` passed. | Proceed to P5.exit. |
| P5.exit | Verified clean index export (`dda1d43`) across full language/browser gates, Python 3.12 discovery, pre-move SQLite reopen & byte-for-byte apply parity, and no-clobber negative control. | Clean export passed `just check`, `just test` (**114 TS / 27 files [Bun & Vitest] + 91 Python**), `just test-browser` (**10 Chromium**; **215 total distinct tests**), and Python 3.12 `unittest discover` (**91 tests**). Negative control swapping `os.link` -> `os.replace` in isolated export failed `test_caption*.py` (`4 failures`, `rc=1`) catching overwritten manual sidecars. Reopening a copy of immutable `scratch/p5-baseline/pre-move-jobs.sqlite3` (`sha=0b8c1a0184d5`, unchanged before/after) under `podling.domains.captioning.service.CaptionJobs` matched `api-baseline.json` 100% (`options`, `latest` with `running_fixture` -> `interrupted`, `complete`/`failed`/`cancelled` statuses), left zero generated sidecars before `apply`, matched all **14** applied `"short"` `.txt` files byte-for-byte (SHA-256 `17033c0039a9869bbe99e17778a521262e09b0384e7234adfbd75c3328e68a61`), skipped all 14 on re-apply (`"taggy"`), left zero temp files or `active_job`, and passed `LINK_CHECK_OK (25 files)`. Pre-existing unstaged `wrap-break-word` edit preserved in `KpiMetricsStrip.vue`. | Hand back for Phase P6 planning. |
| P6.1 | Documented the full HTTP vs. MCP operation, credential, ownership, retry, and transport-only-field matrix under Phase P6 in `plan.md` (after `37a6f67`). | Verified against `client.py`, `proxy.py`, `mcp/tools/*`, `use-training-actions.ts`, `use-dataset-captions.ts`, and `LINK_CHECK_OK (25 files)`. | Proceed to P6.2. |
| P6.2 | Added transport-independent training models (`podling/domains/training/models.py`) and single plan normalization (`podling/domains/training/validation.py`), delegated `integrations/fizgig/schemas.py` to it, removed module-reloading identity drift in `test_runtime.py`, and added `backend/tests/unit/test_training_plan_normalization.py` (after `0852b33`). | Ruff format/check (`98 files`), Basedpyright (`0 errors`), and `unittest discover` (**94 Python tests**) passed. | Proceed to P6.3. |
| P6.3 | Expanded `podling/domains/training/validation.py` and added `service.py` (`TrainingDomainService`); wired `FizgigAPI.plan()` and gateway `POST /api/plan` normalization (zero extra upstream HTTP calls); broadened `test_compatibility_surfaces.py` to check all `podling.domains.*` packages for zero `starlette`/`mcp` imports; added `stripInternalControlKeys` to `frontend/src/features/composer/store/composer.ts`; added `backend/tests/unit/test_training_validation.py` exercising normal/rejected/warned/malformed plans on both ASGI and MCP (after `70cd6f9`). | Frontend format/lint/typecheck/tests (**114 TS / 27 files** in Bun & Vitest), Ruff format/check (`100 files`), Basedpyright (`0 errors`), and `unittest discover` (**96 Python tests**) passed. | Proceed to P6.4. |
| P6.4–P6.5 | Expanded `frontend/src/features/composer/store/dispatch.spec.ts` (cross-action & read-only plan isolation, `__*` stripping); added `backend/tests/unit/test_training_consent_and_queue.py` (MCP no-override policy, hard-problem block, schema non-exposure of override flags, unheld pre-plan abort, post-plan release recheck, and concurrent `queue_training` serialization via `mutation_lock`); documented the residual cross-client TOCTOU race in `training/service.py`, `backend/AGENTS.md`, and `plan.md` (after `1e7889d`). | Frontend `dispatch.spec.ts` (**16 tests** in Bun & Vitest, **115 total TS**), Ruff format/check (`101 files`), Basedpyright (`0 errors`), `unittest discover` (**100 Python tests**), and `LINK_CHECK_OK` passed. | Hand back for Phase P6 Part B (`P6.6`–`P6.8`, `P6.exit`) planning. |
| P6.6 | Added `MutationOutcomeKind`, `MutationOutcome`, `MUTATING_TRAINING_ROUTES`, `UNCERTAIN_MUTATION_MESSAGE`, and `classify_mutation_response()` in `podling/domains/training/{models,validation}.py`; wired gateway `proxy.py`, `FizgigAPI.request()`, and frontend `composer.ts` (`dispatch`) to classify `success`/`rejection`/`uncertain` and surface actionable read-status guidance on timeout, disconnect, `502`/`504`, or malformed `200` JSON with zero replay; added `test_mutation_outcomes.py` and expanded `dispatch.spec.ts` (after `4d50370`). | Frontend format/lint/typecheck + `dispatch.spec.ts` (**17 tests** in Bun & Vitest, **116 total TS**), Ruff format/check (`102 files`), Basedpyright (`0 errors`), and `unittest discover` (**103 Python tests**) passed. | Proceed to P6.7. |
| P6.7 | Extracted shared dataset path confinement, inspection, and UTF-8 caption read/write rules into `podling/domains/datasets/{models,paths,captions}.py`; delegated MCP `get_dataset_info`/`get_caption`/`set_caption` in `podling/mcp/tools/datasets.py` (preserving `os.replace` and password redaction); exported `CAPTION_SAVE_BATCH_SIZE = 8` in `use-dataset-captions.ts`; added `test_datasets_domain.py` and expanded `datasets.spec.ts` + `dataset-captions.spec.ts` (absent vs empty, blank save, UTF-8, corrupt bytes/envelopes, missing-file `404`, 10,000-image cap) (after `99d8a1e`). | Frontend format/lint/typecheck + dataset specs (**11 tests** in Bun & Vitest, **118 total TS**), Ruff format/check (`107 files`), Basedpyright (`0 errors`), and `unittest discover` (**105 Python tests**) passed. | Proceed to P6.8. |
| P6.8 | Completed wiring `FizgigAPI`, `McpApiBridge`, and `podling/mcp/tools/training.py` (`list_queue`, `start_training`, `queue_training`) through `TrainingDomainService`; mapped gateway `502`/`504` on mutating training routes to `UNCERTAIN_MUTATION_MESSAGE` inside `FizgigAPI.request()`; updated `backend/{AGENTS,README}.md`; added `backend/tests/integration/test_cross_interface_parity.py` running both browser `TestClient` and real MCP `Client` through the same ASGI gateway against a spy fake upstream (after `43cf2c8`). | Ruff format/check (`108 files`), Basedpyright (`0 errors`), `unittest discover` (**106 Python tests**, verifying 28-tool SHA-256 unchanged, auth isolation, exact spy counts with zero double validation, 0 writes on bad/warned plans, 1 write + uncertain guidance on timeout), and `LINK_CHECK_OK` passed. | Proceed to P6.exit. |
| P6.exit | Verified clean index export (`d9e3afe`) across full unit, integration, parity, Python 3.12, and Playwright browser gates plus negative-control failure check. | Clean export passed `just check`, `just test` (**118 TS / 27 files [Bun & Vitest] + 106 Python**), `just test-browser` (**10 Chromium**; **234 total distinct tests**), and Python 3.12 nested `unittest discover` (**106 tests**). Negative control removing the `ok=False` empty-problems guard in isolated export failed `test_mcp*.py` (`2 failures`, `rc=1`) and `test_training*.py` (`1 failure, 1 error`, `rc=1`). Spy parity confirms 0 dispatches on malformed/rejected/warned inputs, exactly 1 dispatch on accepted submissions, and 0 automatic replays after timeouts (with uncertain-outcome guidance on both gateway and MCP). Remaining cross-process limits: HTTP gateway and MCP server run as separate OS processes (no shared in-memory locks or caches), `CaptionJobs` keeps a single SQLite writer in the gateway, and closing the final queue-read-to-`queue/add` TOCTOU window across browser/external clients requires an atomic conditional add protocol in upstream Fizgig. `LINK_CHECK_OK (25 files)`; pre-existing unstaged `wrap-break-word` edit preserved in `KpiMetricsStrip.vue`. | Hand back for Phase P7 planning. |
| P7.1 | Inventoried all 9 Podling-owned/normalized operations (`/api/v1/*` with `operationId`s and legacy paths) separately from unowned Fizgig proxy routes in `plan.md`; chose `GET /api/v1/captioning/options` as the first versioned read (after `1d5632d`). | Verified against frontend grep, `api/routes/*`, and `LINK_CHECK_OK (25 files)`. | Proceed to P7.2. |
| P7.2 | Added Pydantic v2 owned-API models (`podling/api/contracts/schemas.py`, reusing captioning `Variant`/`JobState`/`StartJob`/`ApplyJob`) and deterministic OpenAPI 3.1.0 builder (`podling/api/contracts/openapi.py` using already-locked `pydantic.json_schema.models_json_schema` + `yaml.safe_dump(..., sort_keys=False)`, zero new deps/lockfile edits); added `test_openapi_export.py` (after `135f362`). | Ruff format/check (`112 files`), Basedpyright (`0 errors`), and `unittest discover` (**107 Python tests**, verifying deterministic double render, 9 stable `operationId`s, security schemes, `8192`-byte limit, `409/413/415/422`, enums, and nullability) passed. | Proceed to P7.3. |
| P7.3 | Added OpenAPI->TypeScript codegen (`podling/api/contracts/ts_codegen.py`) and export CLI (`podling/api/contracts/export.py` with `--check` and `--repo-root`); exported `contracts/openapi.yaml` and `frontend/src/contracts/generated/openapi.ts`; added `just contracts` / `just check-contracts` and `.dockerignore` entry for `contracts`; added Zod runtime parsers (`frontend/src/contracts/runtime.ts` + `runtime.spec.ts`); replaced duplicate types in `use-caption-job.ts` and `shared/types/index.ts` (after `b815bda`). | Frontend Oxfmt/Oxlint/`vue-tsc`/`tsc`, Bun & Vitest (**120 TS / 28 files**), `architecture-boundaries.spec.ts`, Ruff format/check (`114 files`), Basedpyright (`0 errors`), and `unittest discover` (**108 Python tests**, verifying `export --check` and missing/drift detection) passed. | Proceed to P7.4. |
| P7.4 | Added 22 anonymized deterministic contract fixtures + classifying `manifest.json` under `contracts/fixtures/{captioning,training,datasets}/` (valid, warning, rejected, zero/null, legacy aliases, and classified invalid type/missing-field/truncated fixtures); added `backend/tests/contracts/test_shared_fixtures.py` (Pydantic + ASGI round-trip checks) and `frontend/tests/contract-fixtures.spec.ts` (with `tsconfig.node.json` `@/*` path) (after `62ccf72`). | Frontend Oxfmt/Oxlint/`vue-tsc`/`tsc` + `contract-fixtures.spec.ts` (**121 total TS / 29 files** in Bun & Vitest), Ruff format/check (`115 files`), Basedpyright (`0 errors`), and `unittest discover` (**109 Python tests**) passed. | Proceed to P7.5. |
| P7.5 | Added all 9 `/api/v1/*` owned route aliases (`podling/api/app.py`, `dependencies.py`, `routes/{datasets,proxy}.py`) ahead of `/api/{rest:path}` while keeping every legacy route active; added `test_v1_alias_parity.py` and updated `test_compatibility_surfaces.py`; added transition aliases in `frontend/server/fizgig-proxy.ts`; migrated `use-caption-job.ts` -> `/api/v1/captioning/*` and `system.ts` -> `/api/v1/system/bundles`; updated `caption-job.spec.ts`, `system.spec.ts`, `architecture-boundaries.spec.ts`, and `workspace.e2e.ts` (after `d84fa94`). | Frontend Oxfmt/Oxlint/`vue-tsc`/`tsc`/Bun/Vitest (**122 TS / 29 files**), production build + Playwright (**10 Chromium**), Ruff format/check (`117 files`), Basedpyright (`0 errors`), and `unittest discover` (**110 Python tests**) passed. | Proceed to P7.6. |
| P7.6 | Added CI contract drift + delete/regenerate + `git status --porcelain` checks in `.github/workflows/ci.yml`, wired `check: check-contracts` in `justfile`, and updated route/dev docs (`README.md`, `AGENTS.md`, `backend/AGENTS.md`, `backend/README.md`, `frontend/AGENTS.md`, `frontend/README.md`, `docs/features/workspaces-and-api.md`, `docs/architecture/overview.md`, `docs/development/local-setup.md`) (after `e88290b`). | Double clean regeneration in isolated export matched committed SHA-256 hashes identically (`openapi.yaml`: `f0111574...`, `openapi.ts`: `799cf6a0...`). Negative control adding required `schemaVersion: int` to `CaptionOptionsResponse` failed `export --check` (`rc=1`), `test_shared_fixtures.py` (`rc=1`), and `bun run typecheck` (`rc=2`). `just check` (0 warnings/errors), `just test` (**122 TS / 29 files + 110 Python**), and `LINK_CHECK_OK (25 files)` passed. Pre-existing unstaged `wrap-break-word` edit preserved in `KpiMetricsStrip.vue`. | Proceed to P7.7. |
| P7.7 | Ran side-by-side comparison of legacy `frontend/server/fizgig-proxy.ts` and `podling.api.app` against the same synthetic loopback Fizgig upstream and recorded the 9-dimension parity matrix in `plan.md` (after `0d53c95`). | Documented exact divergences: Node cookie bleed (`anon=200`), unauthenticated catalog read (`anon=200`), missing HTML CSRF meta / root `Set-Cookie`, missing owned `/api/v1/captioning/*` & `/api/v1/datasets/inspect` (`404`), and duplicate telemetry/auth code vs. Python stateless isolation (`auth=200`, `anon=401`), `503` owned captioning, `200` dataset inspect, and `plan` normalization. Pre-existing unstaged `wrap-break-word` edit preserved in `KpiMetricsStrip.vue`. | Proceed to P7.8. |
| P7.8 | Replaced legacy shared-session/telemetry/catalog Node proxy in `frontend/server/fizgig-proxy.ts` with a stateless per-request HTTP & SSE forwarder targeting the Python HTTP gateway (`FIZGIG_API_URL`), per-request `AsyncLocalStorage` + `transformIndexHtml` CSRF `<meta name="fizgig-token">` bootstrap (no-op during `vite build`), multiple `Set-Cookie` forwarding, `res.on("close")` abort handling (avoiding premature `req` `"close"` aborts on POST bodies), and opt-in loopback-only `PODLING_DEV_AUTOLOGIN=1` (`403` on non-loopback host/address). Updated `frontend/server/fizgig-proxy.spec.ts` (after `8c6c3c5`). | Oxfmt/Oxlint (`0 warnings, 0 errors`), `vue-tsc`/`tsc`, Bun & Vitest (`server/fizgig-proxy.spec.ts`: **6/6 tests**, including real Vite `middlewareMode` verifying per-browser CSRF meta + `/@vite/client` HMR + `Set-Cookie` arrays), `bun run build`, and `DIST_HTML_AND_SECRETS_CLEAN` (no token in `dist/index.html`, zero `PODLING_DEV_AUTOLOGIN`/`FIZGIG_PASSWORD`/secret paths in `dist/`). | Proceed to P7.9. |
| P7.9 | Added `backend/tests/integration/test_gateway_streaming_and_sessions.py` (driving Starlette ASGI directly via `asyncio.Queue`s to avoid `httpx.ASGITransport` full-body buffering) and expanded `frontend/server/fizgig-proxy.spec.ts` with incremental gated SSE streaming, `?since=42` + `Last-Event-ID: evt-42` cursor forwarding, early-disconnect `aclose()` / abort cleanup, binary `/api/{media,thumb,download}` byte & header fidelity, URL-encoded Unicode/reserved query paths, multiple `Set-Cookie` headers, and concurrent authenticated/anonymous session isolation (after `ddd30e0`). | `just check` (0 warnings/errors) and `just test` (**123 TS / 29 files [Bun & Vitest] + 114 Python** = 247 distinct automated tests including 10 Chromium) passed. | Proceed to P7.10. |
| P7.10 | Confirmed zero duplicate `nvidia-smi`/`/proc/stat`/`hwmon`/`models.json`/`activeCudaDeviceIndex`/shared-session code remains under `frontend/server/`. Recorded `prod-server.ts`/`bun run start`/`bun run preview` caller inventory in `plan.md`. Converged `frontend/server/prod-server.ts` onto `bootstrapHtmlFromGateway` + `injectCsrfMeta` + stateless `createFizgigRequestHandler` (exporting `createProdPreviewServer` with `import.meta.main` guard), added `frontend/server/prod-server.spec.ts`, and updated `README.md`, `frontend/README.md`, `frontend/AGENTS.md`, and `docs/development/local-setup.md` (after `0829385`). | `ZERO_DUPLICATE_NODE_LOGIC_OK`, `just check` (0 warnings/errors), `just test` (**125 TS / 30 files [Bun & Vitest] + 114 Python**), `just test-browser` (**10 Chromium**; **249 total distinct tests**), and `LINK_CHECK_OK (25 files)` passed. Pre-existing unstaged `wrap-break-word` edit preserved in `KpiMetricsStrip.vue`. | Proceed to P7.11. |

Copy this block for each implementation handoff.

```text
Task ID and status
Starting revision and pre-existing edits
Files moved or changed
Behavior preserved and intentional differences
Checks run, counts, failures and evidence
Outstanding risk or blocked dependency
Rollback procedure
Commit reference and next task ID
```
