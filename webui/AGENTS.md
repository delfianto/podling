# Podling WebUI engineering guide

This guide applies to the entire `webui/` workspace, including browser tests and the development proxy. Carry it with the workspace if it moves to `frontend/`. The [repository plan](../plan.md) tracks proposed moves. Use paths that exist in the current checkout. A normal feature task does not authorize a repository migration.

[Layout](#layout-and-scroll-ownership) · [Theme](#theme-and-typography) · [Tailwind](#tailwind-and-css-correctness) · [Code](#code-ownership-clarity-and-hygiene) · [Correctness](#correctness-contracts) · [Checks](#verification-and-delivery)

## Start here

1. Read the request, inspect `git status -sb` and the relevant staged and unstaged diffs. Preserve edits already in the workspace, even in a file you need to change.
2. Follow the interaction from the page through its components, reactive state, API client and response parser. Find the nearest tests. For a bug, reproduce it before changing the implementation.
3. Reuse the closest workspace pattern. Check [WorkspaceLayout](src/components/shell/WorkspaceLayout.vue), [shared controls](src/components/common/index.ts), [theme](src/app.css) and [system store](src/stores/system.ts) before styling a page.
4. Work in small, independently testable changes. Keep file moves separate from behavior changes. Leave unrelated formatting, configuration and local work alone.
5. Run the checks below, inspect the result in the browser for UI changes, and report what you actually verified.

The code and the user’s current design direction take precedence over historical screenshots and proposals in `docs/`. Earlier indigo palettes, rail navigation, Inter and JetBrains Mono are obsolete here.

## Product and design language

Podling is a desktop-first workspace for reviewing datasets, preparing and monitoring training, and evaluating checkpoints. An operator should see the current target, state, useful data and next safe action together. Favor clear labels, legible numbers, aligned edges and room for the actual image, curve, table or editor.

- **Density** — Keep frequent actions close to their data. Put advanced or infrequent controls in an existing tab, drawer or disclosure. Fill spare space with more useful rows, previews or chart area. Avoid huge headings, empty hero sections, repeated explanations and panels nested purely for decoration.
- **Hierarchy** — Use the global navigation, workspace toolbar, section title, then field labels. Prefer a single clear primary action in a group. Keep validation, target and consequences visible near expensive actions. Give stop, overwrite and destructive actions unmistakable labels.
- **Surfaces** — Use neutral surfaces, thin borders, small radii and restrained hover feedback. Avoid gradients, glow, decorative blur, heavy shadows and a different backdrop for every card. Reserve pills for segmented choices or compact status.
- **Color** — Teal is the interaction accent. Do not introduce purple, violet or indigo branding, selection states, charts or gradients. Preserve colors within user media. Reserve semantic colors for status and use a label, shape or icon alongside color.
- **Copy** — Use sentence case and concrete terms such as “Save caption”, “Add to queue” and “Overwrite originals”. Name the affected job, dataset, device or file when ambiguity could cause damage. Distinguish loading, empty, filtered-empty, stale, unauthorized, failed and complete states.
- **Icons** — Use `@lucide/vue`. Match neighboring stroke and size, commonly `size-4` for controls and `size-3.5` for dense rows. Pair unfamiliar actions with visible text. Give icon-only buttons an accessible name. A tooltip is supplementary.

### Layout and scroll ownership

`src/App.vue` owns the viewport and global header. `src/components/shell/AppHeader.vue` owns horizontal navigation, telemetry access, appearance and account actions. Keep the main viewport bounded to `h-dvh`. Avoid an extra viewport-height element inside it.

| Area                  | Existing convention                                                                                                                                                                                   |
| --------------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Outer alignment       | `.workspace-inset` applies `px-3 sm:px-4 lg:px-6` to the header, toolbar, content and footer. Apply once per outer edge.                                                                              |
| Standard workspace    | Use `WorkspaceLayout` with `#toolbar`, default content and optional `#footer`. Main has `py-3 lg:py-4`. Bars wrap with `gap-2 py-2.5`.                                                                |
| Panel layout          | Start with `gap-4` between major regions, `p-4` for panels, `gap-2` or `gap-3` inside groups and `gap-1.5` for icon/label pairs. Match adjacent components first.                                     |
| Surfaces and headings | Reuse `.panel`, `.panel-title`, `.workspace-heading` and `BaseCard`. Keep a single border at shared edges.                                                                                            |
| Height and overflow   | Use `flex min-h-0 flex-1 flex-col` through constrained ancestors. Apply `overflow-y-auto` to the pane intended to scroll. Keep action bars reachable.                                                 |
| Width and long data   | Use `min-w-0` on flexible children and `minmax(0,1fr)` for shrinking tracks. Preserve copy access to truncated paths. Wrap prose and errors. Scope horizontal scrolling to wide tables or filmstrips. |

Keep a clear scroll owner per pane. A list and adjacent inspector can scroll independently. Avoid nested scroll areas in the same direction, body scrolling under dialogs and hidden overflow that clips actions or focus rings. Reserve image and chart space while loading.

| Workspace | Preserve these interactions                                                                                                                                                                                                                     |
| --------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Cockpit   | Prioritize loss, progress, samples, logs and queue state. At `1280px` and wider, queue and history share space. Below that they have individual tabs. A history deep link must still show history after resize.                                 |
| Composer  | Essentials uses two weighted columns at `lg` and stacks on narrow screens. Keep the model and recipe accessible in the toolbar and submission controls in the footer. Give spare height to editors and lists. Expert mode keeps the same draft. |
| Datasets  | Review pairs a virtual grid and inspector. At `800px` and below it uses a horizontal strip. Caption Studio fills the available height. Opening a utility drawer must leave its content and the grid reachable.                                  |
| Workbench | Keep the selected source, editing controls, export destination and overwrite state clear. Give the block editor flexible width. Keep side controls usable when stacked.                                                                         |
| System    | The current bounded settings column is intentional. Preserve readable line lengths, theme controls, model paths and hardware details.                                                                                                           |

Desktop and laptop authoring take priority. At phone widths preserve navigation, status, review, zoom, essential actions and error recovery. Stack or move secondary controls into an accessible disclosure. Avoid fitting a desktop grid by shrinking text or hiding functionality.

## Theme and typography

- The first paint is set in `index.html` via `fizgig.ui.theme`, with the OS preference as fallback. `src/stores/system.ts` maintains appearance, density, font scale and explanation preference. Preserve stored keys and tolerate unavailable storage. Check sign-in, loading, dialogs, menus, toasts and teleported content in both themes.
- `src/app.css` loads Tailwind v4, local IBM Plex fonts and DaisyUI 5. Its dark theme and `@theme` tokens are paired with `:root[data-theme="light"]` overrides. Add new semantic tokens for both appearances, with foreground/content colors where needed. Keep the theme on the document root.
- Primary teal currently resolves to `#5ad9bd` in dark and `#006f60` in light. These are reference values. Use the tokens in components. Avoid new hardcoded application colors or duplicated `dark:` palettes. A fixed neutral image matte or legible overlay on user media is a valid local exception.
- Use IBM Plex Sans Variable for UI text. Use IBM Plex Mono with `tabular-nums` or `.font-mono-num` for changing numbers, IDs, filenames, paths and code. Avoid monospacing ordinary prose.
- `text-xs` is customized to `0.78rem`, `text-caption` to `0.69rem`. Use caption size sparingly for secondary data. Use readable body text for captions, prompts and validation messages. Preserve text scaling. Avoid ad hoc pixel-sized text.
- `data-font-size` controls typography independently of `data-density`. Normal, large and xlarge correspond to 16, 18 and 20 CSS pixels on the root. Large is the default. Spacing uses `--spacing: 4px` at default density and `3.3px` in compact mode. Do not scale the entire application with zoom or transform.

| Intent                           | Tokens and utility examples                                                                                                       |
| -------------------------------- | --------------------------------------------------------------------------------------------------------------------------------- |
| Workspace, panels, input wells   | `bg-canvas`, `bg-base-200`, `bg-base-100`, `bg-base-300`                                                                          |
| Body, secondary, supporting text | `text-base-content`, `text-subtle`, `text-muted`                                                                                  |
| Dividers, field outlines, hover  | `border-hairline`, `border-hairline-strong`, `hover:bg-surface-hover`                                                             |
| Primary action, active state     | `bg-primary text-primary-content`, `text-primary`, `bg-primary/12`                                                                |
| Feedback                         | `info`, `success`, `warning`, `error` and the corresponding `*-content` on solid fills                                            |
| Charts                           | `--color-chart-raw`, `--color-chart-smooth`, `--color-chart-epoch`, `--color-chart-lr`, `--color-chart-best`                      |
| Workbench                        | `--color-block-style-comp`, `--color-block-style-id`, `--color-block-identity`, `--color-block-id-detail`, `--color-block-detail` |

For canvas rendering, resolve semantic colors from the active document with `getComputedStyle`. Redraw on theme and geometry changes, account for device pixel ratio and dispose of observers. A chart must remain understandable when a series is hidden, flat, empty or contains a single point.

## Tailwind and CSS correctness

Use canonical Tailwind v4 utilities. Check the installed Tailwind version, theme and generated CSS before applying a suggested rewrite. Preserve the intended behavior at both densities. The following conversions apply to dimensions intended to follow spacing.

| Avoid                                         | Prefer                   | Why                                                     |
| --------------------------------------------- | ------------------------ | ------------------------------------------------------- |
| `h-[34px]`, `h-[30px]`                        | `h-8.5`, `h-7.5`         | Existing control heights                                |
| `min-h-[52px]`, `min-h-[360px]`               | `min-h-13`, `min-h-90`   | Numeric spacing scale                                   |
| `min-h-[272px]`, `max-h-[680px]`              | `min-h-68`, `max-h-170`  | Numeric utilities when those bounds are actually needed |
| `w-4 h-4`, `w-[24px] h-[24px]`                | `size-4`, `size-6`       | Equal dimensions                                        |
| `gap-[6px]`, `px-[12px]`                      | `gap-1.5`, `px-3`        | Shared rhythm                                           |
| `flex-shrink-0`, `flex-grow`                  | `shrink-0`, `grow`       | Current utility names                                   |
| `bg-[var(--color-canvas)]`                    | `bg-canvas`              | Named theme color                                       |
| `text-[var(--color-muted)]`                   | `text-muted`             | Semantic text color                                     |
| `border-[1px] border-[var(--color-hairline)]` | `border border-hairline` | Standard hairline                                       |
| `bg-primary bg-opacity-10`                    | `bg-primary/10`          | Color alpha without fading children                     |

- Prefer a built-in utility, then a named project token or a shared component. `suggestCanonicalClasses` in Tailwind CSS IntelliSense is useful. `bun run check` checks formatting and linting. It does not prove that every class exists or is canonical.
- Arbitrary values are appropriate for real layout math such as `grid-cols-[minmax(0,1fr)_clamp(310px,23vw,460px)]` or a deliberate viewport limit such as `max-h-[45dvh]`. Keep a recurring pattern in one named place. Document a non-obvious constraint near the rule.
- Fixed quantities used by a virtualizer, pointer coordinates, canvas pixels, image dimensions and device-pixel hairlines need precise geometry. Never replace a fixed measurement with a density-scaled class without checking the matching JavaScript calculations.
- Keep utility names statically discoverable. Use a typed lookup of complete strings such as `{ ready: "text-success", failed: "text-error" }`. Avoid interpolated utility fragments. Use style bindings or CSS custom properties for measured dimensions, chart positions and other continuously changing values.
- Keep global tokens and reusable primitives in the shared stylesheet. Scope component-specific rules. With Tailwind v4 `@apply` in an SFC, use `@reference` to the current app stylesheet as in `WorkspaceLayout.vue`. Adjust relative references when moving files.
- Avoid broad descendant selectors, fragile `nth-child` rules, page-specific overrides in global CSS, deep selectors into another component and new `!important` overrides. Introduce explicit component variants or local classes instead. Avoid competing utilities for the same property and breakpoint. Class attribute order cannot resolve CSS cascade conflicts reliably.
- For a changed style inspect computed size, color, contrast, focus ring and overflow in a production build. Check whether DaisyUI, the theme or a scoped rule wins. An accepted class in a template is insufficient evidence.

## Components, accessibility and interaction

Use primitives from `@/components/common`. Extend the smallest suitable primitive when a state or variant is missing. Keep disabled, focus, loading and error behavior consistent.

| Primitive                       | Use                                                                                                                                                                                                                                                                                              |
| ------------------------------- | ------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------ |
| `BaseButton`                    | Actions. Variants `primary`, `secondary`, `neutral`, `outline`, `ghost`, `bare`, `warning`, `error`. Sizes `default`, `compact`, `pill`, `square-default`, `square-compact`, `icon-xs`, `xs`. Use the icon slots or an accessible icon-only label. Set `type="submit"` only for form submission. |
| `BaseInput`, `BaseSelect`       | Text, numeric and choice inputs. Supply a real associated label or accessible name. Parse string input deliberately. Preserve an empty draft until validation.                                                                                                                                   |
| `BasePillGroup`, `BaseToggle`   | Exclusive choices and binary state. Reflect selection to assistive technology. Retain keyboard operation.                                                                                                                                                                                        |
| `BaseCard`, `BaseBadge`         | Sections and semantic status. Avoid duplicating the card border on an outer wrapper.                                                                                                                                                                                                             |
| `BaseModal`, `PlanOverlayPopup` | Standard confirmations and plan feedback. The dataset image viewer uses a native dialog for its specialized viewport.                                                                                                                                                                            |

- Use semantic links for navigation. Native textarea, range, canvas and specialized media elements are appropriate where no base control exists. Preserve the same labeling and focus treatment. Avoid clickable divs, nested buttons and unlabeled controls.
- Preserve a logical tab order, visible focus, Escape dismissal, focus restoration, keyboard activation and reduced motion. Trap focus in modal dialogs. Verify dropdowns and tooltips are not clipped by scroll containers.
- Keep shortcuts scoped. Do not hijack text editing, IME composition or browser shortcuts. Preserve global Alt+1 through Alt+5 navigation outside editing contexts. Explain non-obvious shortcuts near their controls.
- Provide keyboard or button alternatives for drag, hover, wheel and pinch interactions. Keep controls usable with touch. Preserve visible selected, disabled, busy and error states. Prevent double submission at the handler as well as the button.
- Target WCAG AA contrast, including 4.5:1 for ordinary text, 3:1 for large text and 3:1 for essential control boundaries and focus indicators. Check both themes. Use visible error text and restrained live announcements. Avoid announcing every telemetry update.

## Code ownership, clarity and hygiene

The workspace uses Vue 3 Composition API, strict TypeScript, Pinia, Vue Router, VueUse, Zod, Vite Plus, Bun, Oxlint, Oxfmt and Playwright. Read `package.json` and `bun.lock` for versions. The current map below remains valid until the corresponding move in `plan.md`.

| Location                                                     | Owns                                                                                                                                         |
| ------------------------------------------------------------ | -------------------------------------------------------------------------------------------------------------------------------------------- |
| `src/main.ts`, `src/App.vue`, `src/components/shell/`        | Router, bootstrap, authentication gate, visibility-aware polling, shared navigation and layout                                               |
| `src/pages/`                                                 | Route-level composition, query state and coordination between regions                                                                        |
| `src/components/<workspace>/`                                | Rendering, props, typed events and local interactions                                                                                        |
| `src/composables/`                                           | Reactive behavior, request lifecycle, selection, input gestures and workspace actions                                                        |
| `src/stores/`                                                | Cross-component or persistent session state. Composer drafts, live runs, schema, system preferences and plan overlays have different owners. |
| `src/api/client.ts`, `src/api/schemas.ts`, `shared/types.ts` | HTTP behavior, runtime validation, normalization and TypeScript contracts                                                                    |
| `src/utils/`                                                 | Pure calculations, layout, formatting and data transformations                                                                               |
| `src/testing/`, colocated `*.spec.ts`, `browser/`            | Network test helpers, unit and integration tests, isolated production-browser workflows                                                      |
| `server/`                                                    | Vite proxy and optional standalone HTTP server. The Docker image serves built assets through the Python gateway.                             |

- Use `<script setup lang="ts">`, typed props, emits and models. Prefer derived `computed` state. Use watchers for effects and explicit resets. Keep one owner per piece of state. Avoid redundant watchers copying props to stores and back.
- Give each module one reason to change. Separate file/network I/O, reactive orchestration, pure math and rendering. Extract a component for an independently meaningful region, a composable for lifecycle-bound behavior and a plain function for deterministic logic. Keep related code near the feature. Avoid oversized stores, catch-all utilities and one-line wrappers with no purpose.
- Shared controls stay independent of feature stores and endpoints. Use narrow public interfaces across features. Avoid circular imports, shared mutable singletons and direct access to another component’s DOM internals.
- Use PascalCase for Vue component files, kebab-case for TypeScript modules, `use-*.ts` for composables, and inline type imports such as `import { type CaptionEntry } from "@shared/types"`. Prefer `@/` and `@shared/` for non-local imports. Keep import aliases aligned across Vite, TypeScript and tests.
- Treat external data as `unknown` until checked. A generic HTTP type argument cannot validate a response. Normalize legacy variants near the boundary. Preserve valid zeroes, false and empty captions. Reject non-finite numerical edits. Avoid `any`, unchecked assertions and blanket lint suppressions.
- Use `formatDecimal`, `formatLearnRate` and `formatLoss` from `src/utils/format.ts` for displayed values. Preserve the original precision and types in API payloads. Do not feed rounded labels back into training values.
- Prefer descriptive names, short control flow, early returns and comments explaining a constraint or failure mode. Remove dead code and debug output. Keep runtime dependencies justified. Do not edit generated output or hand-edit lockfiles.
- Use `useWorkspaceTab` for workspace query switches. Preserve unrelated query keys and hashes. Maintain `/cockpit?tab=history`, `/composer?mode=expert`, `/datasets?tab=captions`, `/datasets?tab=prep` and `/workbench?tool=metadata`, including reload and back navigation.

## Correctness contracts

1. **Authentication and transport.** Use `apiGet`, `apiPost` and the URL helpers for media, thumbnails, downloads and logs. Preserve same-origin cookies, CSRF headers, encoded query values, cancellation and unauthorized handling. Keep secrets, tokens, private filenames and payloads out of logs, fixtures, screenshots and commits. Keep the auto-authenticating development server bound to loopback.
2. **Training.** Keep Composer drafts isolated from active training and live sample overrides. Check dataset readiness, active runs and pending submission. Validate an immutable snapshot. Refuse malformed plans, hard problems, changes during validation and stale warning confirmation. Bind confirmation to the exact action, device, values, folder and warnings. Do not retry a mutation after an uncertain outcome. Reconcile status first.
3. **Concurrent work.** Cancel superseded reads and guard late results even if transport ignores abort. Check identity after each asynchronous boundary, including selection changes away and back. A stale callback must not clear a newer loading state. Dispose timers, observers, streams, global listeners, pointer captures and object URLs on scope exit.
4. **Cockpit.** Keep live and historical run identities distinct. Retain last good data only for the same selection. Clear unrelated charts, samples and checkpoints when switching context. Close old log streams, validate resume cursors, bound log memory and stop polling when inappropriate. Avoid reactive work on hidden views.
5. **Dataset scale.** Reuse `VirtualDatasetGrid` and `src/utils/dataset-grid.ts`. Keep rows stable, overscan bounded and item identity tied to paths. Keep caption drafts outside recycled DOM. Lazy-load thumbnails and load an original only for the selected preview or viewer. Label thumbnail fallback. Preserve filtered navigation, bounds, zoom anchors, panning, fit, actual size, resize and keyboard focus. Check Left/Right, +/−, 0 for fit, 1 for actual size and Escape to close.
6. **Editing and jobs.** Acknowledge only the caption version actually saved. Keep later edits, undo, blank captions and failed rows dirty as appropriate. Bound bulk writes. Stop old batches on folder change. Distinguish an unsuccessful job from temporary polling failure. Reconfirm when a destructive target or option changes. Keep caption generation, preview and explicit apply separate.
7. **Workbench and hardware.** Keep source and destination distinct, reset overwrite consent on source change, preserve server block IDs and reject invalid weights. Respect real GPU indexes, acknowledge preference failures and distinguish VRAM estimates from measured usage. Do not infer training readiness from a single metric.

## Verification and delivery

Run from the WebUI workspace. Use the pinned package manager and the existing scripts. The formatter writes across the workspace, so inspect its diff. Use a clean temporary export to check isolated changes when other work is present.

```sh
bun install --frozen-lockfile
bun run format
bun run check
bun run typecheck
bun test
bun run test
bun run build
bunx playwright install --only-shell chromium
bun run test:browser
```

- The install steps are needed on setup or dependency changes. CI installs browser OS dependencies with `--with-deps`. `bun test` and `bun run test` exercise the same specs under Bun and Vitest respectively. Run both for code changes. `bun test --coverage` only measures modules loaded by Bun.
- Rebuild before Playwright. It serves `dist/` with intercepted synthetic services and requires no GPU, credentials or running backend. Never let a test reach the operator’s worker or real datasets. Keep tests discoverable in both runners. For a new browser file use `browser/*.e2e.ts` and check `playwright.config.ts`.
- Use `bun run dev --host 127.0.0.1 --port 8084 --strictPort` for manual local development when that port is available. Check existing sessions first. The dev proxy may reach real services. Use mocks for mutations and never start, stop, queue, overwrite or publish real work during verification.
- For a regression, show the failing behavior before the fix and the passing assertion afterward. Prefer outcomes, payloads, absence of unwanted writes, cleanup and race conditions over implementation snapshots. Cover realistic success, empty, malformed, failure and late-response paths. Use deferred requests or observed state in place of arbitrary sleeps.
- For visual changes, inspect affected screens at 1280×800 and 1440×900 in light and dark. Check a wide display, compact density with xlarge text, keyboard focus and a narrow viewport. For breakpoint-sensitive changes test both sides of 800px and 1280px. Check long names, loading, errors, empty data, disabled actions, dialog scroll and layout after resize.
- For virtualized views, exercise the 10,000-entry fixture at the start, middle, end and back. Check mounted elements, original requests, selection and draft recovery. For memory claims, distinguish JS heap from decoded images, browser cache and GPU allocations.
- Run `git diff --check`, inspect `git diff --cached` and `git status -sb`. Follow the repository’s local conventional commit workflow on `main`. Stage only the intended changes. Never push without explicit user instruction. Report failures, skipped checks, implementation assumptions and remaining risks honestly.
