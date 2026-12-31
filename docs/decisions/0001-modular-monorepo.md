# ADR 0001: Keep a two-workspace modular monorepo and single deployable image

- **Status:** Accepted
- **Date:** 2026-12-31
- **Context:** Podling migration plan ([plan.md](../../plan.md))

## Context

Podling combines a Vue 3 operator interface, a Starlette HTTP gateway, a StreamableHTTP MCP server, an offline model catalog CLI (`fizgig_local`), and an optional SQLite-backed dataset captioning engine (`CaptionJobs`). The upstream training engine (**Fizgig**) already runs as a separate external container/service, and optional vision/text inference runs via `llama.rs`.

During repository restructuring, we considered whether to split Podling into separate repositories, add a separate backend microservice and message broker for caption jobs, or replace SQLite with an external database server.

## Decision

Keep **one repository**, **two language workspaces** (Vue/Bun frontend and one Python/`uv` backend project), and **one deployable container image** running two supervised Python processes (`fizgig_mcp.webui` and `fizgig_mcp.server`):

- Organize internal boundaries with explicit directories and strict import direction (`frontend/src/{app,features,shared,styles}/` and `backend/src/podling/{api,mcp,core,domains,integrations,runtime}/`) rather than network hops.
- Keep `CaptionJobs` single-writer inside the HTTP gateway backed by local SQLite (`jobs.sqlite3`).
- Keep **Fizgig** as the external training authority and avoid introducing an orchestration platform, broker, or extra database server.
- Share Python business rules across the HTTP gateway and MCP server through library modules, while respecting that both remain separate OS processes with no shared in-memory locks.

## Consequences

**Benefits**

- One pull request and CI run validates frontend, backend, contracts, and container packaging together.
- Zero operational overhead from extra containers, brokers, schema migrations across services, or distributed transactions.
- Operators continue deploying a single Podling image alongside Fizgig with existing volume mounts, ports (`8081`/`8083`), and `jobs.sqlite3`.
- Internal modules remain cleanly separated so an extraction later stays mechanical instead of requiring a rewrite.

**Trade-offs**

- The Python environment bundles dependencies for the gateway, MCP SDK, Pillow, and PyYAML together (`--extra mcp` today).
- In-process locks (`auth_lock`, `mutation_lock`, `gpu_lock`) cannot coordinate between the gateway and MCP processes.
- `CaptionJobs` is intentionally single-instance / single-writer on local SQLite.

## Evidence that would justify a separate worker or repository

Revisit this decision only when concrete operational evidence demonstrates at least one of the following:

1. **Multi-host or independent scaling:** Caption jobs or telemetry must scale horizontally across separate hosts or GPU nodes independently of the HTTP gateway and MCP server.
2. **Conflicting runtime dependencies:** Local caption inference requires heavy OS/CUDA/engine binaries inside the container image that meaningfully bloat or destabilize the lightweight gateway/MCP image (beyond pointing `FIZGIG_CAPTION_URL` at an external `llama.rs` service).
3. **Sustained write contention:** Real workloads exceed single-owner SQLite + single background `asyncio.Task` throughput and require concurrent distributed workers with leases and retries.
4. **Independent release lifecycles:** Separate teams need decoupled deployment cadences or access controls that outweigh monorepo verification benefits.
