# Fizgig Web UI

A desktop-first web interface for [Fizgig](https://github.com/delfianto/container-builds/tree/main/images/fizgig) LoRA/fine-tuning trainer built with Vue 3.5, VoidZero Vite+ (`vp`), TypeScript, Tailwind CSS 4, DaisyUI 5, and Pinia 4.

## Display and layout

The first visit uses the browser color preference. Switch themes with the sun or moon in the header, or choose **System → Display** to adjust appearance, type size, spacing and field explanations. Preferences stay in the current browser. IBM Plex Sans and IBM Plex Mono ship with the app. The hardware button opens live GPU, CPU, memory and storage details.

Datasets opens in **Review** with an image grid and a full-frame inspector. Use **Caption Studio** for batch tools and **Image prep** for resizing and cropping. On small screens the grid becomes a horizontal strip. For run configuration, batch editing and block tuning, use a laptop or desktop.

## Key Enhancements over Upstream

1. **Separation of Concerns (Cockpit vs. Composer)**:
   - Upstream Fizgig mixed active training controls, a 4,300px-tall hyperparameter form, and live telemetry inside a single `ttk.Notebook` tab (`5. Training`).
   - The new UI splits these into dedicated workspaces:
     - **Live Cockpit (`/cockpit`)**: Real-time KPI strip, smoothed EMA loss curve with outlier clipping, multi-epoch sample preview comparison matrix, live safetensors checkpoint browser with direct downloads, and streaming server logs.
     - **Run Composer (`/composer`)**: Progressive disclosure architecture offering an **Essentials** mode (clean 80/20 workflow with dataset picker, wand auto-naming, trigger tokenizer check, recipe math pills, quick epoch buttons, and preflight launch station) and an **Expert** mode (7 organized bays for granular control over all 35+ hyperparameters with live search).
     - **Dataset Studio (`/datasets`)**: Master-detail browser, image inspector and caption editor with explicit saving, trigger word tokenizer inspector, bulk find/replace with dry-run preview, and aspect-ratio bucketing tool.
     - **Workbench (`/workbench`)**: Parametric 38-block transformer weight equalizer with 5 category master sliders (Composition, Identity, Structure, Lighting, Texture), epoch tournament arena, and safetensors header metadata viewer.
     - **System & Catalog (`/system`)**: First-class integration with `fizgig-docker` declarative model bundles (`models.json`), GPU/VRAM telemetry, and UI density toggle.

2. **Accidental Override Prevention**:
   - Upstream checked `__SAMPLE_LIVE` by default, which silently overwrote active training sample prompts with `"A high quality photo"` whenever a preset was clicked.
   - The new UI keeps Composer draft values completely isolated from active runs. Live sample prompts can only be changed via an explicit slide-out drawer (`Live Prompts…`).

3. **Strict Tailwind CSS v4 Canonical Classes (`suggestCanonicalClasses`)**:
   - Zero arbitrary variable brackets (`border-[var(--color-hairline)]`, `text-[var(--color-muted)]`, `bg-[var(--color-canvas)]`).
   - All design tokens are registered as first-class theme utilities in `@theme` (`border-hairline`, `border-hairline-strong`, `text-muted`, `text-subtle`, `bg-canvas`, `bg-hairline`, `divide-hairline`, `hover:bg-surface-hover`).

4. **High-Performance Build & DX**:
   - Powered by VoidZero Vite+ (`vp`) with Oxlint and Oxfmt for sub-second build times and zero-lint-error standard.

## Running Locally

### Development Mode

```bash
cd frontend
# Uses VoidZero Vite+ launcher
vp dev --host 0.0.0.0 --port 8084
```

Access the UI at `http://127.0.0.1:8084/`. The integrated BFF proxy automatically handles session authentication against the running Fizgig container (`http://127.0.0.1:8082`), reading the password from `/srv/appdata/secret/fizgig_password`.

### Production Build & Preview

```bash
cd frontend
# Typecheck, check/fix code style, and build
bun run typecheck
bun run check:fix
bun run build

# Preview production build
vp preview --host 0.0.0.0 --port 8084
```

## Workspaces & Keyboard Shortcuts

- `Alt + 1`: **Cockpit** (`/cockpit`) — Live training telemetry, loss curve, sample matrix, checkpoint downloads.
- `Alt + 2`: **Composer** (`/composer`) — Model family, preset selection, hyperparameters, preflight validation.
- `Alt + 3`: **Datasets** (`/datasets`) — Caption studio, tokenizer inspector, bulk replace, image prep.
- `Alt + 4`: **Workbench** (`/workbench`) — Parametric block equalizer, LoRA Royale, metadata inspector.
- `Alt + 5`: **System** (`/system`) — Model catalog, mount roots, hardware metrics, density toggle.

## Project Structure

```
frontend/
├── package.json
├── tsconfig.json
├── tsconfig.node.json
├── vite.config.ts
├── .oxlintrc.json
├── .oxfmtrc.json
├── server/
│   └── fizgig-proxy.ts     # Loopback-only Vite dev proxy & local catalog resolver
├── tests/
│   ├── architecture-boundaries.spec.ts
│   ├── contract-fixtures.spec.ts
│   └── browser/
│       └── workspace.e2e.ts
└── src/
    ├── contracts/
    │   ├── generated/
    │   │   └── openapi.ts  # Generated from contracts/openapi.yaml (do not hand-edit)
    │   ├── runtime.ts      # Zod runtime validators for owned /api/v1/* responses
    │   └── runtime.spec.ts
    ├── app/
    │   ├── main.ts         # Vue 3 + Pinia + Vue Router bootstrap
    │   ├── router.ts       # Lazy-loaded route definitions
    │   ├── App.vue         # Shell layout, workspace bridges, auth gate & polling
    │   ├── AppHeader.vue   # Navigation and appearance switch
    │   ├── TopTelemetryBar.vue
    │   ├── LoginGateScreen.vue
    │   └── overlay.ts      # Global plan/warning overlay state
    ├── styles/
    │   └── index.css       # Tailwind v4 + DaisyUI 5 theme & local IBM Plex fonts
    ├── shared/
    │   ├── api/            # Typed fetch wrapper, media URLs & shared dataset parsers
    │   ├── layout/         # WorkspaceLayout
    │   ├── navigation/     # useWorkspaceTab & typed workspace injection bridges
    │   ├── testing/        # Hermetic HTTP intercept & deferred-response helpers
    │   ├── types/          # Shared TypeScript contracts
    │   ├── ui/             # Store-independent Base* primitives & PlanOverlayPopup
    │   └── utils/          # Formatting and hardware helpers
    └── features/
        ├── cockpit/        # Monitor, queue, history, telemetry splits & run store
        ├── composer/       # Essentials, expert, schema controls, submission & draft/schema stores
        ├── datasets/       # Review, caption-editor, auto-caption, image-prep & shared grid
        ├── workbench/      # Block Studio, Profiler, LoRA Royale & Metadata inspector
        └── system/         # Display ergonomics, model catalog, telemetry & system store
```

## Correctness tests

Run `bun run test` for the Vitest suite used by CI. `bun test --coverage` reports coverage of the modules loaded by Bun. This number excludes Vue templates and code reached only in the browser. Owned Podling API routes (`/api/v1/{captioning,system,datasets,training}/*`) consume generated types and Zod parsers under `src/contracts/`, kept in sync with `contracts/openapi.yaml` via `just contracts` / `just check-contracts`, alongside proxied upstream `/api/*` endpoints.

The Chromium suite uses the production bundle. Playwright intercepts requests and supplies synthetic datasets, job responses and media. No running development server, training service, model weights or credentials are required.

```sh
bun install --frozen-lockfile
bunx playwright install --only-shell chromium
bun run build
bun run test:browser
```

Rebuild after changing the application. Browser assertions cover job confirmation, login, image preparation, navigation across 10,000 items, caption persistence, history layout and weighted exports. The grid checks bound mounted elements and requests at a fixed viewport. Measure browser memory separately for large real-world datasets.
