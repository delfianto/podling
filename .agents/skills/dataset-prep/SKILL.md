---
name: dataset-prep
description: Prepare raw local image, video, comic-archive, and AVIF folders into clean Fizgig-ready datasets using the host-side `tools/` toolkit (`podling-prep` CLI or `podling-prep-mcp` stdio MCP). Use before handing datasets to Podling Image Prep, Auto-Caption, or training.
---

# Local Dataset Preparation Runbook

Use Podling's standalone host-side toolkit under `tools/` (`podling-prep` CLI or `podling-prep-mcp` stdio MCP) for all raw filesystem intake and hygiene before Image Prep or Auto-Caption.

## Tooling Invocation

- **CLI:** `uv --directory tools run --locked --extra mcp podling-prep <command> ...`
- **MCP (stdio):** `uv --directory tools run --locked --extra mcp podling-prep-mcp`
  - Optional containment: set `PODLING_PREP_ALLOWED_ROOTS` (colon-separated roots, e.g., `/mnt/exos1/fizgig`).
- **Safety default:** Every mutating command/tool defaults to **dry-run** (`--apply` in CLI, `dry_run=False` in MCP). Always run and inspect the dry-run JSON plan first.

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
   - Move extracted source videos/archives out of the dataset folder once verified — never leave them inside the training folder.
4. **Flatten nested folders**
   - Run `flatten_dataset` / `podling-prep flatten <dir>` (dry-run, then `--apply`).
   - Uses `<subdir>__<filename>` naming, keeps paired `.txt` sidecars aligned, skips `_reject`/`_originals`/`originals`, and prunes empty subdirectories while leaving duplicates in place for review.
5. **Convert image format (default: lossless PNG)**
   - Run `convert_images` / `podling-prep convert <dir> --from jpg,jpeg,avif` (or `convert_avif_to_png` / `convert-avif`), dry-run first then `--apply`.
   - Target format and quality default from `[convert]` in `config.toml` (`target_format = "png"`, `quality = 95`; supports `"png"`, `"jpg"`, `"webp"`). Moves originals into `_originals/` by default; only pass `--delete-originals` / `delete_originals=True` when explicitly asked.
6. **Filter images without a proper face**
   - Run `filter_faces` / `podling-prep filter-faces <dir>` (dry-run, then `--apply`) using the SCRFD-10GF ONNX detector configured in `tools/config.toml` (gitignored, copied from `tools/config.example.toml`) or `PODLING_FACE_MODEL`. Install `--extra face` (CPU) or `--extra face-gpu` (CUDA, configure `providers` and `cuda_device_id` in `config.toml`).
   - Defaults: `min_score=0.5`, `min_face_size=48` px, `min_face_area_ratio=0.005` (0.5% of image area).
   - Moves rejected images (and paired `.txt` sidecars) safely into `_reject/` with exact reasons (`no_face_detected`, `low_score`, `face_too_small`, `face_area_too_small`).
7. **Normalize filenames (optional)**
   - Run `rename_dataset` / `podling-prep rename <dir>` (dry-run, then `--apply`).
   - Uses `[naming]` defaults from `config.toml` (`pattern = "{dataset}_{index:04d}"`, `start = 1`, `sort_by = "name"`, `skip_prefixes = ["FaceCrop_"]`). Two-phase staging prevents collisions, preserves `FaceCrop_*` markers required by Image Prep/training, and keeps paired `.txt` sidecars synchronized.
8. **Quarantine & re-audit**
   - Review `corrupt_files` (especially `.tmp_*` truncated dotfiles), `low_res`, `warn_low_res`, `weird_aspect`, and `duplicates`.
   - Move rejected images into `_reject/` (never silently delete unverified files) and re-run `audit_dataset` (with `check_faces=True` / `--check-faces` when verifying face presence) until `ready: true`.
9. **Hand off to Podling**
   - Run Image Prep (face crops/resizing), then Auto-Caption (`Zero-swap`, `Auto-save .txt`), then verify `caption_ready: true` with `audit_dataset` before submitting to training.

## Hard Invariants

- Never edit or delete original datasets outside the explicitly authorized target folder.
- Never silently overwrite existing images or `.txt` captions (rely on collision-safe naming and explicit quarantine).
- Always leave `_reject/` and `_originals/` intact until the user explicitly asks to purge them.
