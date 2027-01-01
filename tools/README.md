# Local Dataset Tools (`tools/`)

Standalone host-side Python packages for preparing and crawling image/video datasets before handing them to Podling Image Prep, Auto-Caption, and Fizgig. Intentionally separate from `backend/` so host binaries (`ffmpeg`, `ffprobe`, `7z`, `unrar`), crawl staging directories, and host-side packs never enter the container image or alter the locked backend MCP on `:8083`.

## Package Layout (`src/`)

- **`dataset_core/`** — shared `PrepConfig`/`CrawlConfig` TOML loader, Pydantic models, and path-safety helpers (`DatasetPrepError`, allowed roots, hashing, unique naming).
- **`dataset_prep/`** — dataset preparation toolkit:
  - `dataset/` — `audit`, `copy`, `flatten`, `dedupe`, `convert` (default target: WebP), `rename`
  - `face/` — ONNX SCRFD face detection and `filter_faces`
  - `media/` — video frame extraction and comic/image archive extraction
  - `cli.py` (`podling-prep`), `mcp_server.py` (`podling-prep-mcp`)
- **`dataset_crawl/`** — public web crawling harness (`podling-crawl`):
  - `hosts/` — all discovery hosts: Reddit (`reddit.py`), Pinterest (`pinterest.py`), Instagram profiles/posts/reels (`instagram.py`; authenticated cookie support), plus gallery/image hoster adapters ported from [`clanker-media-dl`](https://github.com/delfianto/clanker-media-dl): ImageBam, ImgBox, ImgBB, JPG6, EroMe, Bunkr, GirlsReleased, Civitai, leaf resolvers (`imx`, `imagevenue`, `imagetwist`), and a direct-media fallback
  - `http.py` — polite rate-limited HTTP client (retries, cookie jar, bounded downloads, POST forms, HLS via ffmpeg)
  - `staging.py` / `collector.py` — `<intake_root>/<slug>/{stills,video_raw,lowres_or_noisy,_crawl_meta}/` staging and `manifest.jsonl` provenance
  - `cli.py` (`podling-crawl`)

## Setup

```sh
cd tools
# CPU face detection (default / CI):
uv sync --locked --extra mcp --extra face
# CUDA GPU face detection (set providers = ["CUDAExecutionProvider", "CPUExecutionProvider"] and cuda_device_id in config.toml):
uv sync --locked --extra mcp --extra face-gpu
```

## Preparation CLI (`podling-prep`)

Every mutating command defaults to dry-run JSON output and only writes when `--apply` is passed:

```sh
uv run --locked --extra mcp --extra face podling-prep audit /path/to/dataset --check-faces --fail-on-issues
uv run --locked --extra mcp --extra face podling-prep copy /path/to/raw /path/to/dataset --apply
uv run --locked --extra mcp --extra face podling-prep flatten /path/to/dataset --apply
uv run --locked --extra mcp --extra face podling-prep dedupe /path/to/dataset --apply
uv run --locked --extra mcp --extra face podling-prep convert /path/to/dataset --from jpg,jpeg,avif --apply
uv run --locked --extra mcp --extra face podling-prep convert-avif /path/to/dataset --apply
uv run --locked --extra mcp --extra face podling-prep filter-faces /path/to/dataset --apply
uv run --locked --extra mcp --extra face podling-prep rename /path/to/dataset --apply
uv run --locked --extra mcp --extra face podling-prep extract-video /path/to/clip.mp4 /path/to/dataset --mode scene --apply
uv run --locked --extra mcp --extra face podling-prep extract-archive /path/to/book.cbz /path/to/dataset --apply
```

## Crawl Harness CLI (`podling-crawl`)

Also dry-run JSON by default; add `--apply` to download and write manifests. Public NSFW/adult content is collected without moral filtering (see `.agents/skills/dataset-crawl/SKILL.md`).

```sh
# Reddit search / subreddit / user (auto-falls back to the PullPush archive API when Reddit JSON is blocked)
uv run --locked --extra mcp --extra face podling-crawl reddit \
  --intake-root /path/to/intake --slug subject_name \
  --query "portrait" --subreddit photography --sort top --timeframe all --limit 100 --apply

# Subject-focused search: keep only posts whose title contains the exact phrase
uv run --locked --extra mcp --extra face podling-crawl reddit \
  --intake-root /path/to/intake --slug subject_name \
  --query "Nicola Cavanis" --title-contains "Nicola Cavanis" --apply

# Pinterest search or public board
uv run --locked --extra mcp --extra face podling-crawl pinterest \
  --intake-root /path/to/intake --slug subject_name --query "portrait" --limit 100 --apply
uv run --locked --extra mcp --extra face podling-crawl pinterest \
  --intake-root /path/to/intake --slug subject_name \
  --board "https://www.pinterest.com/user/board/" --apply

# Instagram profile or post/reel (requires authenticated cookies, see [crawl] below)
uv run --locked --extra mcp --extra face podling-crawl instagram \
  --intake-root /path/to/intake --slug subject_name \
  --url "https://www.instagram.com/NiCola/" --limit 200 --apply

# Gallery/album/viewer hoster URL
uv run --locked --extra mcp --extra face podling-crawl gallery \
  --intake-root /path/to/intake --slug subject_name \
  --url "https://www.imagebam.com/view/GALLERY" --limit 200 --apply
```

`podling-crawl show-config` prints the resolved configuration. Staged output layout:

```
<intake_root>/<slug>/
  stills/            # crisp image downloads (short side >= lowres_short_side)
  video_raw/         # video clips (and animated GIFs) for frame extraction
  lowres_or_noisy/   # small/questionable images for Fibo2 + SeedVR2 triage
  _crawl_meta/
    manifest.jsonl   # provenance: local_path, source_url, page_url, platform, post_id, title, author, date, original_size, sha256, bucket, kind, query, downloaded_at
    queries.jsonl
    skipped.jsonl
    summary.md
```

Programmatic API:

```python
from dataset_crawl import crawl_gallery, crawl_instagram, crawl_pinterest, crawl_reddit

result = crawl_reddit(
    "/path/to/intake",
    "subject_name",
    query="portrait",
    subreddit="photography",
    dry_run=True,  # pass config=... or transport=... for hermetic runs
)
```

Instagram uses the public web profile/feed API and usually needs browser session
cookies. Set `[crawl] instagram_sessionid`, `instagram_csrftoken`,
`instagram_ds_user_id`, or `instagram_cookie_file` (Netscape `cookies.txt` or JSON
export), or the corresponding `PODLING_INSTAGRAM_*` environment variables.
Default cookie file: `tools/auth/instagram.json` — auto-detected when
`instagram_cookie_file` is empty. Any cookie-authenticated host looks up its
service name in `tools/auth/<service>.json`; the whole `tools/auth/` directory is
gitignored. Relative `instagram_cookie_file` paths resolve under `tools/` or
`tools/auth/`.

Supported gallery hosters: ImageBam, ImgBox, ImgBB, JPG6, EroMe (Referer-aware), Bunkr (albumFiles/jsCDN extraction + CDN URL signing), GirlsReleased (site/set API pagination + leaf resolvers), Civitai (public model/image API with original-media URL rewrite), `imx.to` / `imagevenue.com` / `imagetwist.com` viewers, and direct media URLs.

## Configuration (`config.toml`)

Copy [config.example.toml](config.example.toml) to `~/.config/podling-prep/config.toml` (or pass `--config` / `PODLING_PREP_CONFIG`). Precedence:

1. Explicit CLI flags / MCP tool parameters
2. Environment overrides (`PODLING_PREP_ALLOWED_ROOTS`, `PODLING_FACE_MODEL`)
3. TOML config (`./config.toml`, then `~/.config/podling-prep/config.toml`, then `tools/config.toml`)
4. Built-in defaults

`[convert]` selects the image conversion target (`target_format` defaults to `webp` at quality `95`; `png` and `jpg` are also supported; `png` remains the lossless option). `[crawl]` configures the crawl harness (`user_agent`, `request_delay_seconds`, `timeout_seconds`, `max_retries`, `max_download_bytes`, `lowres_short_side`, `max_items`, `reddit_backend`, base URLs, `girlsreleased_token`, and Instagram `instagram_*` auth/cookie settings). `[dedupe]` configures exact/near-duplicate detection (`dhash_max_distance`, `max_mae`, `max_aspect_delta`, `quarantine_dir`, `skip_prefixes`). Inspect the resolved config with `podling-prep show-config`, `podling-crawl show-config`, or the `get_config` MCP tool.

## Local stdio MCP (`podling-prep-mcp`)

Exposes 12 preparation tools (`get_config`, `audit_dataset`, `probe_video`, `copy_to_dataset`, `flatten_dataset`, `dedupe_dataset`, `convert_images`, `convert_avif_to_png`, `filter_faces`, `rename_dataset`, `extract_video_frames`, `extract_comic_archive`) over `stdio`. Configure roots and model paths in `tools/config.toml` or `~/.config/podling-prep/config.toml` (env vars override when set).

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
