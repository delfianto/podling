# Local Dataset Preparation Toolkit (`tools/`)

Standalone host-side Python package (`dataset_prep`) for preparing local image datasets before handing them to Podling Image Prep, Auto-Caption, and Fizgig. Intentionally separate from `backend/` so host binaries (`ffmpeg`, `ffprobe`, `7z`, `unrar`) and raw staging directories never enter the container image or alter the locked 58-tool server MCP on `:8083`.

## Setup

```sh
cd tools
uv sync --locked --extra mcp
```

## CLI (`podling-prep`)

Every mutating command defaults to dry-run JSON output and only writes when `--apply` is passed:

```sh
uv run --locked --extra mcp podling-prep audit /path/to/dataset --fail-on-issues
uv run --locked --extra mcp podling-prep copy /path/to/raw /path/to/dataset --apply
uv run --locked --extra mcp podling-prep flatten /path/to/dataset --apply
uv run --locked --extra mcp podling-prep convert-avif /path/to/dataset --apply
uv run --locked --extra mcp podling-prep extract-video /path/to/clip.mp4 /path/to/dataset --mode scene --apply
uv run --locked --extra mcp podling-prep extract-archive /path/to/book.cbz /path/to/dataset --apply
```

## Local stdio MCP (`podling-prep-mcp`)

Exposes 7 tools (`audit_dataset`, `probe_video`, `copy_to_dataset`, `flatten_dataset`, `convert_avif_to_png`, `extract_video_frames`, `extract_comic_archive`) over `stdio`. Set `PODLING_PREP_ALLOWED_ROOTS` (colon-separated paths) to restrict accessible host roots.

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
