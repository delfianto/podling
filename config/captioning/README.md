# Dataset captioning

Podling's gateway integrates with **`llama.rs 0.4.x`** on-demand daemon mode so a single supervisor process can serve multiple vision-language models concurrently (`max_loaded_models >= 2`) with `0 MiB` VRAM held while idle.

## Recommended setup: unified `llama.service` (`FIZGIG_CAPTION_URL`)

Set `FIZGIG_CAPTION_CONFIG` to the absolute path of `config/captioning/presets.yaml` and `FIZGIG_CAPTION_URL` to the running `llama.rs` daemon (default host user service: `http://127.0.0.1:8090`).

| Environment variable | Default | Purpose |
| --- | --- | --- |
| `FIZGIG_CAPTION_CONFIG` | *(disabled)* | Absolute path to `presets.yaml`. |
| `FIZGIG_CAPTION_URL` | *(unset -> spawn local)* | Persistent `llama.rs` daemon URL (e.g. `http://127.0.0.1:8090`). Bypasses per-job subprocess spawning. |
| `FIZGIG_CAPTION_UNLOAD_ON_FINISH` | `1` | Best-effort `POST /api/unload` for used profiles when a job completes, fails, or cancels against a persistent daemon (`409` busy workers are left alone). |
| `FIZGIG_CAPTION_RUNNER` | `llama` | Executable used only when `FIZGIG_CAPTION_URL` is unset. |
| `FIZGIG_DATASET_ROOT` | `/datasets` | Local root corresponding to the UI's `/datasets`. |
| `FIZGIG_CAPTION_STATE` | `/workspace/user_data/caption-jobs` | Writable job SQLite and daemon log directory. |

When connected to a `llama.rs 0.4.x` daemon, Podling:
1. Validates every preset profile and required `"vision"` capability against `GET /api/profiles`.
2. Checks `max_loaded_models` via `GET /api/runtime` and executes distinct-model witness stages in parallel when `max_loaded_models >= 2` (for example, `validated_dual` runs `joycaption-beta-one` on GPU0 and `caprl-qwen3vl-4b` on GPU1 simultaneously, reusing each image's encoded JPEG across witnesses).
3. Runs `distill`, `validate_image`, and `format_caption` sequentially across completed images, preserving exact witness order.
4. Calls `POST /api/unload` on job finish/cancel/failure when `FIZGIG_CAPTION_UNLOAD_ON_FINISH=1` so VRAM is freed immediately instead of waiting for `idle_timeout_seconds`.

## Included profiles & presets

The sibling YAML profiles target the six GGUF + projector pairs under `/srv/models/captioner`:

- **GPU0 (RTX 4080):** `joycaption-beta-one`, `gemma4-12b-heretic`
- **GPU1 (RTX 3060):** `caprl-qwen3vl-4b`, `toriigate-0.5`, `opencaption-4b`, `qwen3-vl-8b-instruct`

Configured presets in `presets.yaml`: `joycaption`, `caprl`, `opencaption`, `toriigate`, `qwen3vl_formatted` (`long`/`short`/`taggy`), and `validated_dual` (parallel GPU0 + GPU1 witnesses → Gemma 4 12B distill/validate/format).

## Standalone per-job fallback

If `FIZGIG_CAPTION_URL` is unset, Podling launches a private `llama daemon --config daemon.yaml` subprocess for each job using `startup_timeout_seconds` and `shutdown_timeout_seconds` from `daemon.yaml`, keeps it for the job, and terminates it on exit. Keep `presets.yaml`, `daemon.yaml`, and sibling profile files in the same directory so relative references resolve.

## Captioning safety workflow

In **Datasets → Caption Studio → Auto-Caption**, select a dataset folder and preset. A run processes uncaptioned images directly inside that folder, stores drafts in SQLite, previews the first 12 results, and creates `.txt` sidecars only on explicit **Apply** (no-clobber, preserving existing sidecars, duplicate case-folded stems, and images modified mid-run).
