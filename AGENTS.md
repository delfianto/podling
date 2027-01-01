# Podling repository guide

This guide sets cross-workspace rules, ownership boundaries, compatibility invariants, and safety requirements for the entire repository.

## Scoped guides (single source of truth)

- **WebUI (`frontend/`):** Read [frontend/AGENTS.md](frontend/AGENTS.md) for all layout, Tailwind CSS v4, DaisyUI 5 theme, accessibility, reactive state, and frontend verification rules. Do not duplicate UI styling rules here.
- **Python & MCP (`backend/`):** Read [backend/AGENTS.md](backend/AGENTS.md) for the HTTP gateway, 57-tool stateful SSE MCP companion, process supervisor, caption jobs, offline catalog, and Python verification rules.
- **Migration plan:** Track phased work, dependencies, compatibility constraints, and handoff evidence in [plan.md](plan.md).

## Cross-workspace ownership

- **Podling** owns user workflows, the Vue WebUI (`frontend/`), the Starlette HTTP gateway (`fizgig_mcp.webui`), MCP tool policy (`fizgig_mcp.server` and `fizgig_mcp.adapter`), declarative local catalog preflight (`fizgig_local`), and batch caption jobs (`fizgig_mcp.caption_jobs`).
- **Fizgig** is an external service owning active GPU training processes, model workers, and shared queue execution.
- The HTTP gateway and MCP companion run as **separate OS processes** under `python -m podling.runtime.supervisor` (`python -m fizgig_mcp.supervise` retained as compatibility shim). Never assume an in-memory Python object, cache, or `asyncio.Lock` coordinates across both processes.
- Keep **one writer** (`CaptionJobs` in the HTTP gateway) for `jobs.sqlite3`.
- Preserve explicit separation between browser session forwarding (per-request cookies and `<meta name="fizgig-token">`) and MCP service authentication (Bearer token plus separate loopback login). Never turn a browser route into a privileged service credential proxy.

## Command locations

Run root [`justfile`](justfile) recipes (`just setup`, `just check`, `just test`, `just test-browser`, `just build`, `just coverage`, `just smoke <mcp|webui> <url> <secret-file>`) or native workspace commands from each workspace root:

- **Frontend (`frontend/`):** `bun install --frozen-lockfile`, `bun run check`, `bun run typecheck`, `bun test`, `bun run test`, `bun run build`, `bun run test:browser`.
- **Backend (`backend/`):** `uv sync --locked --extra mcp`, `uv run --locked --extra mcp ruff format --check src tests tools`, `uv run --locked --extra mcp ruff check src tests tools`, `uv run --locked --extra mcp basedpyright`, `uv run --locked --extra mcp python -m unittest discover -s tests -v`.
- **Local dataset tools (`tools/`):** `uv sync --locked --extra mcp`, `uv run --locked --extra mcp ruff format --check src tests`, `uv run --locked --extra mcp ruff check src tests`, `uv run --locked --extra mcp basedpyright`, `uv run --locked --extra mcp python -m unittest discover -s tests -v`. Packages: `dataset_core` (shared config/models/paths), `dataset_prep` (prep CLI `podling-prep` + stdio MCP `podling-prep-mcp`), `dataset_crawl` (public crawl harness CLI `podling-crawl`; automated tests must use fake transports). Never bundled into the container image or `:8083` MCP.

## Host scratch paths

- Use `tmp`, not `temp`, for host-side scratch/temporary files on the exos pool: `/mnt/exos1/fizgig/tmp` is mounted into Fizgig containers as `/tmp` (compiler/torch scratch). Put task scratch under a dedicated subdirectory there (or another explicit `tmp` path), never create or rely on `/mnt/exos1/fizgig/temp`, and do not purge Fizgig's existing `tmp` contents.

## Deployment and compatibility invariants

Preserve these contracts across refactors unless a migration step explicitly changes them with full test coverage:

- **Container layout and entry point:** Vue assets copied to `FIZGIG_WEBUI_DIST=/opt/podling-webui`, Python app under `/opt/podling`, `CMD ["python", "-m", "podling.runtime.supervisor"]`, no Node process required at runtime.
- **Ports:** Gateway container port `8081` (commonly host `127.0.0.1:8082`); MCP container port `8083` (`/mcp`, `/health`).
- **Distinct upstream variables:** Gateway `FIZGIG_UPSTREAM_URL` (default `http://127.0.0.1:18081`), MCP `FIZGIG_API_URL` (default `http://127.0.0.1:8081`, loopback enforced), Vite dev proxy `FIZGIG_API_URL` (default `http://127.0.0.1:8082`).
- **Data roots:** Preserve both `FIZGIG_DATASET_ROOT` (captioning) and `FIZGIG_DATASETS_ROOT` (MCP), plus `FIZGIG_OUTPUT_ROOT`, `FIZGIG_USER_DATA`, `FIZGIG_MANIFEST_ROOT`, `FIZGIG_MODELS_ROOT`, `FIZGIG_MODEL_CATALOG`, `FIZGIG_CAPTION_CONFIG`, `FIZGIG_CAPTION_STATE` (default `/workspace/user_data/caption-jobs/jobs.sqlite3`), `FIZGIG_CAPTION_RUNNER`, and `FIZGIG_CAPTION_URL`.
- **HTTP and MCP surfaces:** Keep `/api/*`, `/ui-api/local/bundles`, `/api/dataset-captioner/*`, `/api/v1/{captioning,datasets,training,system}/*` (including `/api/v1/captioning/jobs/{job}/events` SSE, exported to `contracts/openapi.yaml` and `frontend/src/contracts/generated/openapi.ts`), `/mcp`, `/health`, SPA deep links, static asset caching, CSRF meta injection, SSE streaming, all 57 MCP tools (preserving the original 28 tool names and read/write classifications), `python -m fizgig_local`, and the read-only smoke scripts.
- **Browser storage:** Preserve `fizgig.ui.*` keys, dismissed-session identity, preview-pane choices, routes, queries, hashes, shortcuts, and light/dark theming.

## Handling dirty work and Git policy

- Keep **local Conventional Commits on `main` only**. Never push without explicit user instruction.
- Before starting any task, inspect `git status -sb`, `git log -5 --oneline`, `git diff`, and `git diff --cached`.
- Preserve pre-existing unstaged edits. Never run `git reset`, `git restore`, `git checkout --`, `git stash`, `git clean`, `git add -A`, or `git commit -a`. Stage only explicit files belonging to the current task.
- Never sweep unrelated dirty files into moves, reformatting, or validation runs. When checking WebUI formatting or running full staged gates while the working tree has unrelated edits, export the staged index with `git checkout-index --all --prefix="$tmp/"` and run checks inside `$tmp`.
- Keep changes small, cohesive, and easy to revert. Use `git mv` for tracked renames and keep required import, build, CI, and test-discovery updates in the same commit.

## Rules for tests and live services

- All automated unit, integration, and Playwright browser tests must be **100% hermetic** against temporary directories, fake workers, or intercepted synthetic services. Never let automated tests touch real `/datasets`, GPU devices, operator secrets, running containers, or real `llama` daemons.
- Never start, stop, queue, overwrite, or publish real training or captioning work during development verification.
- Read-only live smoke scripts (`python -m fizgig_mcp.smoke_test` and `python tools/smoke.py`) may only run against an **explicitly authorized** target URL and credential file. Never print, log, or commit secret values, tokens, private paths, or query tokens.
