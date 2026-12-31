# Podling Documentation

Active architecture, development, deployment, and feature documentation lives in the structured guides below.

## Active guides

| Area | Document | Purpose |
| --- | --- | --- |
| Architecture | [architecture/overview.md](architecture/overview.md) | Process boundaries, data flow, authentication isolation, shared mounts, and target layout. |
| Decision record | [decisions/0001-modular-monorepo.md](decisions/0001-modular-monorepo.md) | Why Podling keeps two workspaces and one deployable image, and when to reconsider. |
| Development | [development/local-setup.md](development/local-setup.md) | Prerequisites, frozen installs, non-disruptive local dev, isolated checks, and quality gates. |
| Deployment | [deployment/container.md](deployment/container.md) | Docker build invariants, process supervision, environment variables, and read-only smoke probes. |
| Features & APIs | [features/workspaces-and-api.md](features/workspaces-and-api.md) | Five workspaces, draft-vs-live isolation, Podling-owned vs. proxied APIs, and captioning rules. |

## Scoped engineering guides

- [Repository guide](../AGENTS.md)
- [WebUI engineering guide](../frontend/AGENTS.md) and [WebUI README](../frontend/README.md)
- [Python & MCP engineering guide](../backend/AGENTS.md) and [Python README](../backend/README.md)
- [Migration plan](../plan.md)
- [Captioning and catalog configuration](../config/README.md)

## Historical archive

- [archive/README.md](archive/README.md) — Numbered audits (`01`–`07`), earlier design specs, the standalone `contact-sheet.html` prototype, and `94391e2` review screenshots. These are preserved as historical context and superseded by the active guides above.
