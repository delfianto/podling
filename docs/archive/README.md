# Historical Design Audits & Review Archive

These documents and screenshots preserve the original upstream audit, early design proposals, and the `94391e2` WebUI design review.

> [!NOTE]
> These files are **historical records**, not active engineering guidance. Earlier `#5e6ad2` indigo/carbon palettes, 64/72 px left icon rails, Inter / JetBrains Mono font choices, `/srv/project/github/fizgig-docker` paths, and unshipped prototype concepts (for example, SAM 3.1 masking or LAN helper tabs) were superseded by the active teal + IBM Plex implementation documented in [frontend/AGENTS.md](../../frontend/AGENTS.md) and the [documentation hub](../README.md).

## Archived specifications

- [01-current-state-audit.md](01-current-state-audit.md) — Quantitative DOM/CSS audit of upstream Fizgig's legacy web UI.
- [02-design-system-and-colorway.md](02-design-system-and-colorway.md) — Early carbon-dark / indigo palette proposal (superseded by teal + IBM Plex in `frontend/src/styles/index.css`).
- [03-layout-and-workspaces.md](03-layout-and-workspaces.md) — Early 64/72 px left icon rail layout proposal (superseded by horizontal header navigation).
- [04-tech-stack-and-toolchain.md](04-tech-stack-and-toolchain.md) — Early VoidZero / Vue stack draft using pre-migration `fizgig-docker/ui` paths.
- [05-backend-shim-and-api-contract.md](05-backend-shim-and-api-contract.md) — Upstream `/api/*` endpoint catalog and early `ui_routes.py` proposal.
- [06-component-and-schema-mapping.md](06-component-and-schema-mapping.md) — Schema section/row mapping reference and `__SAMPLE_LIVE` rationale.
- [07-webui-design-review.md](07-webui-design-review.md) — Interaction and visual review of the Vue working tree based on `94391e2`.

## Review prototype and screenshots

- [review/contact-sheet.html](review/contact-sheet.html) — Standalone interactive contact-sheet prototype (uses local fixtures).
- Before/after captures under `review/`: `current.png`, `proposed.png`, `ai1280.png`, `locked.png`, `cockpit.png`, `active.png`, `desktop-light.png`, `desktop-dark.png`, `live-dark.png`, and `live-phone.png`.
