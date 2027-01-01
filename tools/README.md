# Local Dataset Preparation Toolkit (`tools/`)

Standalone host-side Python package (`dataset_prep`) for preparing local image datasets before handing them to Podling Image Prep, Auto-Caption, and Fizgig. Intentionally separate from `backend/` so host binaries (`ffmpeg`, `ffprobe`, `7z`, `unrar`) and raw staging directories never enter the container image or alter the locked 58-tool server MCP on `:8083`.

## Setup

```sh
cd tools
# CPU face detection (default / CI):
uv sync --locked --extra mcp --extra face
# CUDA GPU face detection (set providers = ["CUDAExecutionProvider", "CPUExecutionProvider"] and cuda_device_id in config.toml):
uv sync --locked --extra mcp --extra face-gpu
```

## CLI (`podling-prep`)

Every mutating command defaults to dry-run JSON output and only writes when `--apply` is passed:

```sh
uv run --locked --extra mcp --extra face podling-prep audit /path/to/dataset --check-faces --fail-on-issues
uv run --locked --extra mcp --extra face podling-prep copy /path/to/raw /path/to/dataset --apply
uv run --locked --extra mcp --extra face podling-prep flatten /path/to/dataset --apply
uv run --locked --extra mcp --extra face podling-prep convert /path/to/dataset --from jpg,jpeg,avif --apply
uv run --locked --extra mcp --extra face podling-prep convert-avif /path/to/dataset --apply
uv run --locked --extra mcp --extra face podling-prep filter-faces /path/to/dataset --apply
uv run --locked --extra mcp --extra face podling-prep rename /path/to/dataset --apply
uv run --locked --extra mcp --extra face podling-prep extract-video /path/to/clip.mp4 /path/to/dataset --mode scene --apply
uv run --locked --extra mcp --extra face podling-prep extract-archive /path/to/book.cbz /path/to/dataset --apply
```

## Configuration (`config.toml`)

Copy [config.example.toml](config.example.toml) to `~/.config/podling-prep/config.toml` (or pass `--config` / `PODLING_PREP_CONFIG`). Precedence:

1. Explicit CLI flags / MCP tool parameters
2. Environment overrides (`PODLING_PREP_ALLOWED_ROOTS`, `PODLING_FACE_MODEL`)
3. TOML config (`./config.toml`, then `~/.config/podling-prep/config.toml`)
4. Built-in defaults

Inspect the resolved config with `podling-prep show-config` or the `get_config` MCP tool.

## Local stdio MCP (`podling-prep-mcp`)

Exposes 11 tools (`get_config`, `audit_dataset`, `probe_video`, `copy_to_dataset`, `flatten_dataset`, `convert_images`, `convert_avif_to_png`, `filter_faces`, `rename_dataset`, `extract_video_frames`, `extract_comic_archive`) over `stdio`. Configure roots and model paths in `tools/config.toml` or `~/.config/podling-prep/config.toml` (env vars override when set).

```json
{
  "command": "uv",
  "args": ["--directory", "/srv/project/github/podling/tools", "run", "--locked", "--extra", "mcp", "podling-prep-mcp"],
  "env": {
    "PODLING_PREP_ALLOWED_ROOTS": "/mnt/exos1/fizgig"
  }
}
```

## Quality Gates

```sh
uv run --locked --extra mcp ruff format --check src tests
uv run --locked --extra mcp ruff check src tests
uv run --locked --extra mcp basedpyright
uv run --locked --extra mcp python -m unittest discover -s tests -v
```
