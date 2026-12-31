> [!NOTE]
> Historical document — design review of the Vue working tree at `94391e2` preserved for context. Earlier indigo/rail remarks are superseded by the active implementation in [frontend/AGENTS.md](../../frontend/AGENTS.md). See [docs/README.md](../README.md).

# Fizgig WebUI design review

**Make the image the unit of work. Make the run the unit of accountability.** The current interface gives its best space to controls. A dataset of 357 empty captions becomes a page of 48 text boxes. A trainer with nothing running becomes six empty metric cards and a blank chart. When there is real work to do, the most important information can be hard to trust, including which folder is open and whether an edit was saved.

The dark palette and dense controls are reasonable choices for long training sessions. The problem is that browsing, editing, configuring, monitoring and waiting all get nearly the same visual treatment. The strongest part of the product is the live sample matrix. Its rows and columns encode an actual question about the model. Apply that standard to each workspace.

[Try the standalone contact sheet](review/contact-sheet.html) · [Editing failures](#fix-these-before-restyling) · [Training workflow](#from-dataset-to-run) · [Design system](#visual-direction) · [Test scope](#evidence-and-limits)

## Same dataset, same laptop

Both frames show the same 24 synthetic images and captions, six missing, at 1280 × 800. Open the screenshots at native size to inspect text and focus hierarchy.

**Current Caption Studio** shows six complete thumbnail boxes, each cropped to a square. To check whether a caption describes the edges of the original, the reviewer needs a larger, uncropped view. These thumbnails have no open action. The dataset identity is split between a sidebar card and a filesystem path. The most prominent button indicates which view is already open.

![Current view with a sidebar, two toolbars and repeated caption editors](review/current.png)

**Proposed review view** shows twelve complete, uncropped thumbnails plus the selected frame at a larger scale. The eye can scan the collection in one direction, then move to a fixed editing position. Missing captions have a label. Saved items recede. An edit turns the primary action on without moving the grid. Counts reflect saved coverage and drafts separately.

![Concept with a contact sheet and full-frame inspector beside one editor](review/proposed.png)

**Try it locally.** Open [contact-sheet.html](review/contact-sheet.html) in a browser. Choose **Review 6 missing**, type a caption, switch frames and come back. Use **Ctrl/⌘ + Enter** to save and advance. Click the large preview to inspect it. Insert a sample suggestion on the next frame and edit it before saving. After all six, **Review run** opens a draft summary. Reloading resets the demo.

This is a focused interaction study. It leaves global navigation, the dataset switcher, batch tools and telemetry out of the comparison. In production, put the switcher in the dataset title, keep a compact run indicator in the header and place less frequent tools in a menu. Retest density with those included. Keep a list view for comparing many captions as text. The contact sheet favors visual curation, while the list favors copy editing.

## Fix these before restyling

The following are browser reproductions with controlled data. P0 means a risk to work or target identity. P1 means an important task fails or communicates the wrong state. Source paths below are relative to [webui/src](../../frontend/src/).

| Priority | What happened | Change and acceptance test |
| --- | --- | --- |
| P0 | Edit a caption, select a different dataset, then return. The draft is gone without a prompt. [DatasetsPage](../../frontend/src/features/datasets/DatasetsPage.vue) replaces both the edit map and dirty set on load. | Keep drafts by folder and image. Guard navigation, reloads and bulk writes with Save, Discard or Cancel where drafts cannot be retained. Switch folders and routes, then verify exact text survives. |
| P0 | Delay the 82-image folder response. Select the 117-image folder. Release the older response. The title still names the 117-image folder while the editor shows 82 items. | Cancel stale loads and verify request identity before any update, including errors and loading flags. Disable writes while the loaded folder differs from the selection. Test slow, failed and out-of-order loads. [Caption jobs](../../frontend/src/features/datasets/auto-caption/use-caption-job.ts) already demonstrate cancellation. |
| P0 | Hold a save of “first”, type “second”, then acknowledge “first”. The editor says “second” and **Unsaved (0)**. [saveCaption](../../frontend/src/features/datasets/shared/use-dataset-captions.ts) clears the dirty flag unconditionally. | Capture folder, path, text and revision at dispatch. Serialize saves per image, acknowledge only the submitted revision and keep newer edits dirty. Repeat under Save All and a failed retry. |
| P0 | Click **Run Image Prep**, switch datasets and the **Confirm & Start** step stays armed. [The handler](../../frontend/src/features/datasets/image-prep/DatasetImagePrep.vue) uses the current settings. Overwriting originals without backup is a selectable option. | Invalidate confirmation when target, settings or summary change. Require a fresh matching plan. Repeat the folder, image count, output location and backup policy in the confirmation. Test changing the folder while the plan request is pending. |
| P1 | Filter to **Uncaptioned** and type “glacier”. Only “g” remains in the draft. Focus moves to the document body. [filteredEntries](../../frontend/src/features/datasets/caption-editor/DatasetCaptionStudio.vue) removes the focused row as soon as the draft has text. | Filter by saved state, pin the active image during edits and advance on save. Test paste, typing, composition events, caption search and the last item on a page. |
| P1 | Choose **Use in Run** on the second dataset, then **Caption Studio** in Composer. The first dataset opens. [Composer](../../frontend/src/features/composer/essential/ComposerDatasetCard.vue) links to the bare route and [Datasets](../../frontend/src/features/datasets/DatasetsPage.vue) initializes to the first folder. | Carry dataset identity and the missing filter through the route. Return to the same run draft. If the folder vanished, require a new selection. |
| P1 | Open **Add to Queue**. Focus stays on the trigger. Tab focuses **Start Training** behind the dialog. | Give [BaseModal](../../frontend/src/shared/ui/BaseModal.vue) a programmatic title, move and contain focus, suspend shell shortcuts, then restore focus on close. Test Tab, Shift+Tab, Escape and Alt+1. |
| P1 | After a simulated live run, return HTTP 503 from run polling. The store records an error while the monitor still displays the old training state. | Track last successful refresh separately for run and hardware. After missed polls, show the age of the data and a reconnect action. Verify recovery without erasing the chart. See [run store](../../frontend/src/features/cockpit/store/run.ts). |

**One more write risk.** With a manual edit pending, Find & Replace still enabled Apply before a dry run. Both [bulk operations](../../frontend/src/features/datasets/caption-editor/use-bulk-caption-tools.ts) send a folder, irrespective of the visible search filter, and reload captions on success. The Auto-Caption apply guard already protects dirty edits. Extend it to both tools. Name the scope, show a before/after sample, require a matching preview and invalidate it on any input or folder change. No bulk write was executed in this review.

## Dataset and caption work

### Where the screen goes

With 357 uncaptioned images and the default Large type and standard spacing, I measured the caption scroll area's client height before and after opening a completed 12-result preview. Thumbnail counts exclude partial tiles and the separate preview grid.

| Viewport | Complete thumbnails before | Editor before | Editor with job preview |
| --- | ---: | ---: | ---: |
| 1024 × 768 | 6 | 523 px | 41 px |
| 1280 × 800 | 6 | 555 px | 73 px |
| 1440 × 900 | 8 | 655 px | 219 px |
| 1920 × 1080 | 18 | 883 px | Not measured |

![Completed caption job stacked on top of the original editor at laptop size](review/ai1280.png)

At laptop size the preview takes **87% of the editor's previous height**. The second grid repeats the same images at a different scale. Generated text is clamped to three lines. Reviewing a long caption against the image is exactly when the user needs more room.

- **Browse** with one collection and a stable selection. Keep the image's native framing in the inspector. Provide fit, zoom, next missing, filter by saved text, and multi-select for operations that actually support selection. Put filename, dimensions and caption status beside the selected image. Replace every zero-word badge with a meaningful missing state.
- **Generate** in the inspector. Offer “First 12 eligible images” and “All eligible images” instead of teaching users that zero means all. Keep progress visible when the panel closes. Separate editable settings for the next job from the completed job's preset, trigger and variant.
- **Review** the proposed caption against the existing text on the same image. Show the exact text to be saved, including any trigger prefix. Surface failures and skipped results separately. Keep manual edits local until an explicit save succeeds.
- **Prepare images** with a representative before/after crop and aspect-ratio distribution when available. Today the [plan](../../frontend/src/features/datasets/image-prep/DatasetImagePrep.vue) provides counts, warnings and text lines. A real crop preview needs an accurate backend result. Until then, prioritize the target and backup consequences over green checkmarks on every line.

### The backend matters to the design

[Caption jobs](../../backend/src/fizgig_mcp/caption_jobs.py#L236) only consider eligible files with unique stems and no existing caption sidecar. A blank caption in the editor does not guarantee eligibility. The status response returns **at most 12 previews**. [Apply](../../backend/src/fizgig_mcp/caption_jobs.py#L530) considers the entire successful job, adds the trigger when necessary and skips conflicts or changed sources.

For a 300-result job, label the sample **“Previewing 12 of 300”** and the action **“Apply up to 300 captions”**. Report actual written and skipped counts afterward. Complete per-image review, accepting a subset, and retrying selected failures need API support. The prototype's suggestions are local fixtures. It makes no claim that these operations exist today.

## From dataset to run

![Composer repeating the same incomplete caption count while allocating most of a column to one prompt](review/locked.png)

**Composer.** In the blocked example, 65/82 appears in the top warning, section badge, selected row and lower warning. The useful number is **17**. Replace all four alerts with one persistent next action, **“17 captions missing · Review in Coast”**. Keep a quiet saved count on the selected row. Prefer *captioned* throughout. *Tagged* can imply a different labeling scheme.

1. Give the draft a named header. Put dataset and output together, then model and recipe, then schedule and sample prompts. Show a few selected dataset thumbnails. Collapse the picker after selection. Grow the prompt editor with content instead of stretching one line to fill half a column.
2. Use a persistent summary for dataset coverage, model, recipe changes, epochs, save cadence, GPU and estimated memory. Let suggested settings show their source. Keep the existing Expert search across sections, add a changed-only view with per-field reset, and avoid repeating the recipe in a second decorated header.
3. Separate **Coverage complete**, **Estimated memory fits**, **Plan unchecked**, **Plan passed** and **GPU busy**. I observed “Ready to Train” with a null plan result. [The banner](../../frontend/src/features/composer/ComposerHeaderBar.vue) infers readiness from local checks. [Submission](../../frontend/src/features/composer/store/composer.ts) still validates. Keep that safeguard. Bind validation to the exact draft and invalidate on changes. Keep blockers next to their fields after the timed overlay expires.
4. Make the main action reflect the next valid step. Use **Review missing**, **Check plan**, then **Start training** or **Add to queue**. Retain explicit separation of draft and live sample prompts. For a queued run, show the chosen model family alongside GPU and recipe.

**Cockpit.** The [idle landing screen](review/cockpit.png) spends most of the viewport on unavailable metrics, chart options and sample layouts. Keep the existing launch and history actions. Lead with the last run, unfinished dataset or queued job when available. Render charts only once there is data to inspect.

![Simulated training run with repeated telemetry and an epoch by prompt sample matrix](review/active.png)

During training, epoch, step, loss and speed appear in both the banner and metric cards. Keep one row with progress, ETA and freshness. Give the chart and samples the recovered height. Keep pause and stop visually separate from sample and save. Let selecting an epoch connect its chart point, fixed-prompt samples and checkpoint. Show seed and prompt changes so comparisons are meaningful. A loss minimum alone should never stand in for a visual selection.

**Workbench.** The block equalizer has the clearest visual identity in the app because the colored bands map to actual transformer blocks. Preserve it. In the observed empty state, 33 bars and numeric fields are visible while the target says “No saved checkpoints found”. Offer checkpoint selection or label the canvas as a practice configuration. Show the selected block's full name, numeric value, category and change from baseline. Keep precise numeric input as a keyboard alternative to dragging.

**System.** Group settings by what the operator is changing. Use **Display**, **Models**, **Hardware** and **Paths**. Replace “UI Density & Pedagogical Prose Mode” with “Display” and “Show field explanations”. Green outlines around every active bundle compete with the selected model. Use compact rows, status text and expandable paths. Keep the full hardware inventory here.

## Visual direction

The existing design specification emphasizes near-black elevations, thin outlines and limited accent use. In practice, [BaseButton](../../frontend/src/shared/ui/BaseButton.vue) gives even a ghost action a background and outline. [BasePillGroup](../../frontend/src/shared/ui/BasePillGroup.vue) gives persistent navigation and filters button-like weight. A colored icon, uppercase label, border, inset card and badge often repeat the same distinction. Removing the redundant signals is the fastest styling improvement.

| Element | Proposed rule |
| --- | --- |
| Surfaces | Use a neutral image bed, a slightly lighter working surface and one raised inspector. Start with #0B0C0E, #101115 and #16171B. Separate large areas with one divider. Put borders on inputs or meaningful boundaries. Leave ordinary rows flat. |
| Type | Keep Inter and JetBrains Mono. Start with 22–26 px for dataset or run identity, 15–16 px for editable text, 13–14 px for controls and 12–13 px for secondary metadata at normal scale. Use scalable units and tabular numbers. Reserve monospace for filenames, paths and comparable measurements. |
| Contrast | Indigo #5E6AD2 works as a fill under white text at about 4.70∶1. As small text on #0C0D0F it gives about 4.14∶1 before tinting the background. Use a lighter ink such as #ADB5FF for text and focus. Limit saturated fills to the most important action and use a line or neutral tint for selection. |
| Semantics | Use amber for work that needs attention, red for errors or destructive actions, and quiet text for normal operation. Always include a label or shape. Keep category color on the block graph and reserve chart colors for data. |
| Controls | Use text tabs for workspaces, underlined filters for views, checkboxes for selection and a filled button for the next action. Give the UI a stable save location. Use familiar labels such as Datasets, New run, Monitor and Tools. Keep existing keyboard shortcuts. |
| Hardware | In review, show active run state and the selected GPU only when relevant. Expand the full CPU, disk, memory and GPU strip on demand. Keep warnings visible across workspaces. |
| Scaling | A source count across Vue files found 157 fixed 9–11 px text utilities. These are occurrences, not distinct rendered elements. The 9 px resolution label stays fixed as the root font changes. Scale essential text with user preference. Compact mode should reduce spacing first. |

**Responsive behavior.** At 390 px, the 64 px rail and [fixed 280 px dataset column](../../frontend/src/features/datasets/DatasetsPage.vue) leave 46 px for the main view. No complete thumbnail was visible. At 1024 px, the hardware strip also exceeded its container. Use available pane width for layout decisions. Collapse the folder browser into a searchable switcher first. At narrow widths, show a horizontal filmstrip, full image and editor in one vertical flow. Prioritize reviewing and monitoring on phones. Test 200% zoom, long paths, compact spacing and extra-large type.

**Keyboard and assistive technology.** The folder row (`webui/src/components/datasets/DatasetSidebar.vue`, removed in the desktop-first redesign) is a clickable div with a keyboard-accessible Use in Run button. Make selection a separate native button. Give each caption field an accessible name including its filename. Expose the current route and selected filters programmatically. Announce save, failure and completion once. Avoid reading every poll aloud.

## Delivery order

| Order | Scope | Exit condition |
| --- | --- | --- |
| 1 | Stabilize folder identity, pending saves, filters, bulk changes, confirmation and dialog focus. | Automate the reproduction table with delayed and failed requests. No draft loss or writes against a stale target. |
| 2 | Ship the dataset review view, using existing common controls and keeping list editing available. | At 1280 × 800, compare at least 12 complete frames with a usable inspector. Finish ten missing captions by keyboard without losing focus. Test 357 and 5,000 images with bounded rendering. |
| 3 | Connect job review, saved coverage and Composer validation. | A non-first dataset round trip preserves selection, draft, filter and position. Show preview versus apply scope. Only a current validated plan receives a passed state. |
| 4 | Simplify the shell and idle monitor, consolidate live metrics, then refine Workbench and System. | Verify idle, active, stale, paused, failed and completed sessions. Compare two epochs for one prompt and identify the corresponding checkpoint without hunting across tabs. |

Measure completion time and mistakes on the same tasks before and after. Include a caption-heavy dataset and a visually repetitive one. More visible thumbnails are useful only if people can spot bad labels, preserve edits and launch the intended run more reliably.

## Evidence and limits

Reviewed the Vue working tree based on `94391e2`, including local changes to DatasetCaptionJobs and DatasetCaptionStudio. The older [current-state audit](01-current-state-audit.md) describes the upstream UI. This review covers the replacement. I inspected all five workspaces in Chromium, including both Composer modes, Image Prep, idle and simulated active monitoring. The dataset viewport tests used 390, 1024, 1280, 1440 and 1920 px widths. I also spot-checked the font and density controls.

Browser fixtures supplied synthetic images, caption jobs, dataset summaries, delayed responses and the active training run. Hardware readings in the simulated run are independent of that fixture. No training, caption generation, real caption write, bulk apply or image preparation was performed. This is a heuristic and interaction audit. It does not establish user productivity, model quality, cross-browser compatibility or full accessibility conformance.
