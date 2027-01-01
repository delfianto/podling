---
name: dataset-prep
description: Prepare raw local image, video, comic-archive, and AVIF folders into clean Fizgig-ready datasets using the host-side `tools/` toolkit (`podling-prep` CLI or `podling-prep-mcp` stdio MCP). Covers auditing, dedupe copy, extraction, letterbox trimming, format conversion, Fibo2 restoration and SeedVR2 upscaling triage, face filtering, and renaming before handing datasets to Podling Image Prep, Auto-Caption, or training.
---

# Local Dataset Preparation Runbook

Use Podling's standalone host-side toolkit under `tools/` (`podling-prep` CLI or `podling-prep-mcp` stdio MCP) for all raw filesystem intake and hygiene before Image Prep or Auto-Caption.

## Tooling Invocation

- **CLI:** `uv --directory tools run --locked --extra mcp podling-prep <command> ...`
- **MCP (stdio):** `uv --directory tools run --locked --extra mcp podling-prep-mcp`
  - Optional containment: set `PODLING_PREP_ALLOWED_ROOTS` (colon-separated roots, e.g., `/mnt/exos1/fizgig`).
- **Safety default:** Every mutating command/tool defaults to **dry-run** (`--apply` in CLI, `dry_run=False` in MCP). Always run and inspect the dry-run JSON plan first.
- **External steps:** `podling-prep` does **not** currently bundle automated letterbox trimming, **Fibo2** restoration, or **SeedVR2** upscaling. Treat those steps as explicit external/manual passes backed up to `_originals/` (or `_pre_restore/`) before replacing dataset images.

## Standard Pipeline

1. **Audit first (read-only)**
   - Run `audit_dataset` / `podling-prep audit <dir>` with defaults (`min_short_side=512`, `warn_short_side=768`, `max_aspect_ratio=2.5`).
   - Check `hidden_files`, `corrupt_files`, `unsupported_formats`, `unextracted_videos`, `unextracted_archives`, `low_res`, `weird_aspect`, `duplicates`, and caption counts.
2. **Copy raw intake (optional)**
   - Run `copy_to_dataset` / `podling-prep copy <src> <dst>` (dry-run, then `--apply`).
   - SHA-256 deduplicates against existing files in `<dst>`, skips symlinks, and preserves paired `.txt` captions.
3. **Extract media archives & videos (if present)**
   - Comic archives (`.cbz`/`.zip`, `.cbr`/`.rar`, `.cb7`/`.7z`, `.cbt`/`.tar*`): `extract_comic_archive` / `podling-prep extract-archive <archive> <dst>` (images only, traversal-checked, size-capped).
   - Videos: `probe_video` first, then `extract_video_frames` / `podling-prep extract-video <video> <dst> --mode scene` (or `--mode interval --interval-seconds 1.0`). Black/blank frames are skipped automatically.
   - If a video has baked-in black bars (letterbox/pillarbox), detect the content rectangle once (e.g., `ffmpeg -i <video> -vf cropdetect -f null -`) and verify the crop box on bright frames before extracting or batch-trimming — never blindly apply a dark-scene crop box that clips subjects.
   - Move extracted source videos/archives out of the dataset folder once verified — never leave them inside the training folder.
4. **Flatten nested folders**
   - Run `flatten_dataset` / `podling-prep flatten <dir>` (dry-run, then `--apply`).
   - Uses `<subdir>__<filename>` naming, keeps paired `.txt` sidecars aligned, skips `_reject`/`_originals`/`originals`, and prunes empty subdirectories while leaving duplicates in place for review.
5. **Deduplicate exact and near-duplicate images**
   - Run `dedupe_dataset` / `podling-prep dedupe <dir>` (dry-run, then `--apply`).
   - Combines SHA-256 exact matching with perceptual near-duplicate detection (64-bit dHash Hamming distance + 64×64 RGB mean-absolute-error + aspect-ratio guard; tunables in `[dedupe]`).
   - Quarantines extra copies (and paired `.txt` captions) into `_duplicates/` (skipped by default); keeps one deterministic canonical image per cluster without deleting files.
6. **Trim / crop letterbox & pillarbox black bars (external pass when present)**
   - Run **before** resolution checks, restoration/upscaling, and face filtering. Black borders inflate short-side pixel counts, skew aspect-ratio flags (`weird_aspect`), shrink `face_area_ratio`, and make restoration/upscaling models waste capacity or hallucinate edges along black bands.
   - Detect contiguous near-black border rows/columns conservatively (e.g., mean luma `<= 16` across nearly the entire row/column, plus a 1–2 px inward safety margin to avoid gray compression halos).
   - Guard against false crops on dark, low-key, or black-backdrop studio shots: skip any image where cropping would remove an implausibly large fraction of the frame or drop either side below sane bounds, and spot-check edge cases visually before applying.
   - Preserve untouched pre-crop copies in `_originals/` and keep paired `.txt` sidecars aligned. Re-check image sizes afterward — trimmed frames that drop below `768` px (or `512` px) short side move into the restoration/upscale triage below.
7. **Convert image format (default: WebP)**
   - Run `convert_images` / `podling-prep convert <dir> --from jpg,jpeg,avif` (or `convert_avif_to_png` / `convert-avif`), dry-run first then `--apply`.
   - Target format and quality default from `[convert]` in `config.toml` (`target_format = "webp"`, `quality = 95`; supports `"png"`, `"jpg"`, `"webp"`). Moves originals into `_originals/` by default; only pass `--delete-originals` / `delete_originals=True` when explicitly asked.
   - WebP is Fizgig-compatible for training, face detection, ONNX taggers, and VLM captioning (Podling re-encodes to JPEG for VLMs). Use `--format png` for lossless masters before heavy restoration/upscaling if re-compression loss matters.
8. **Restore blurry/blocky images & upscale low-res frames (dataset-selective, external GPU pass)**
   - Apply **only** to datasets or subsets that need it (especially low-res video-captured frames, screen grabs, and heavily re-compressed gallery downloads). Do **not** blindly run restoration/upscaling over crisp native DSLR/studio photos — unnecessary generative restoration can subtly drift facial identity and skin texture.
   - **Pre-filter tip for large raw video dumps:** Run a preliminary `filter_faces` pass (step 8) *before* spending GPU time restoring/upscaling frames that lack a usable face, then re-verify with `audit_dataset --check-faces` afterward.
   - **Triage each subset:**
     - **Sharp, short side >= 768 px:** Keep original pixels untouched.
     - **Sharp, low-res (short side < 768 px, or 512–768 px when training higher-res):** Upscale only with **SeedVR2** (target ~1024–1536 px short side / >= 1.0 MP, preserving aspect ratio, light/natural detail settings).
     - **Blurry, soft, noisy, or blocky/artifacted (typical of low-res video captures):** Run a two-stage pass:
       1. **Fibo2 restoration:** Deblock, denoise, and recover facial/texture clarity at native or modest scale. Keep strength/guidance conservative to preserve identity (eye shape, jawline, nose, moles/scars, expression).
       2. **SeedVR2 upscale:** Upscale the cleaned Fibo2 output cleanly to target training resolution (~1024–1536 px short side / >= 1.0 MP).
     - **Unsalvageable (severe motion smear, tiny occluded face, double-exposed/ghosted frames, or heavy hallucination after Fibo2):** Move to `_reject/` rather than forcing into the dataset.
   - **Pilot check & safety:**
     - Back up pre-restoration images into `_originals/` (or a sibling `_pre_restore/`) before replacing dataset PNGs. Keep stems identical so paired `.txt` captions remain aligned.
     - Pilot 5–10 representative frames first (close-up, half-body, dim/low-light, profile) and inspect side-by-side for **identity drift, waxy/plastic skin, distorted teeth/hands, or hallucinated text/logos** before batch-running the whole dataset.
     - Save restored outputs as lossless PNG (zero re-compression loss).
9. **Filter images without a proper face**
   - Run `filter_faces` / `podling-prep filter-faces <dir>` (dry-run, then `--apply`) using the SCRFD-10GF ONNX detector configured in `tools/config.toml` (gitignored, copied from `tools/config.example.toml`) or `PODLING_FACE_MODEL`. Install `--extra face` (CPU) or `--extra face-gpu` (CUDA, configure `providers` and `cuda_device_id` in `config.toml`).
   - Defaults: `min_score=0.5`, `min_face_size=48` px, `min_face_area_ratio=0.005` (0.5% of image area).
   - Moves rejected images (and paired `.txt` sidecars) safely into `_reject/` with exact reasons (`no_face_detected`, `low_score`, `face_too_small`, `face_area_too_small`).
10. **Normalize filenames (optional)**
   - Run `rename_dataset` / `podling-prep rename <dir>` (dry-run, then `--apply`).
   - Uses `[naming]` defaults from `config.toml` (`pattern = "{dataset}_{index:04d}"`, `start = 1`, `sort_by = "name"`, `skip_prefixes = ["FaceCrop_"]`). Two-phase staging prevents collisions, preserves `FaceCrop_*` markers required by Image Prep/training, and keeps paired `.txt` sidecars synchronized.
11. **Quarantine & re-audit**
    - Review `corrupt_files` (especially `.tmp_*` truncated dotfiles), `low_res`, `warn_low_res`, `weird_aspect`, and `duplicates`.
    - Spot-check any letterbox-trimmed or Fibo2+SeedVR2 restored images for clipped subjects or identity drift.
    - Move rejected images into `_reject/` (never silently delete unverified files) and re-run `audit_dataset` (with `check_faces=True` / `--check-faces` when verifying face presence) until `ready: true`.
12. **Hand off to Podling**
    - Run Image Prep (face crops/resizing), then Auto-Caption (`Zero-swap`, `Auto-save .txt`), then verify `caption_ready: true` with `audit_dataset` before submitting to training.

## Hard Invariants

- Never edit or delete original datasets outside the explicitly authorized target folder.
- Never silently overwrite existing images or `.txt` captions (rely on collision-safe naming, `_originals/` / `_pre_restore/` backups, and explicit quarantine).
- Never run Fibo2/SeedVR2 blindly across crisp native datasets without checking a small pilot sample for identity drift first.
- Always leave `_reject/` and `_originals/` intact until the user explicitly asks to purge them.
