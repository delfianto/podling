# Dataset captioning

Podling's gateway integrates with **`llama.rs 0.4.x`** on-demand daemon mode (multi-pass VLMs running concurrently with `0 MiB` VRAM idle) and **native ONNX Runtime Danbooru taggers** (`wd-eva02-v3` and `camie-v2` on CPU).

## Recommended setup: unified `llama.service` (`FIZGIG_CAPTION_URL`)

Set `FIZGIG_CAPTION_CONFIG` to the absolute path of `config/captioning/presets.yaml` and `FIZGIG_CAPTION_URL` to the running `llama.rs` daemon (default host user service: `http://127.0.0.1:8090`).

| Environment variable | Default | Purpose |
| --- | --- | --- |
| `FIZGIG_CAPTION_CONFIG` | *(disabled)* | Absolute path to `presets.yaml`. |
| `FIZGIG_CAPTION_URL` | *(unset -> spawn local)* | Persistent `llama.rs` daemon URL (e.g. `http://127.0.0.1:8090`). Bypasses per-job subprocess spawning. |
| `FIZGIG_CAPTION_UNLOAD_ON_FINISH` | `1` | Best-effort `POST /api/unload` for used `llama.rs` workers and clears cached ONNX tagger sessions when a job finishes, fails, or cancels (`409` busy workers are left alone). |
| `FIZGIG_TAGGER_MODELS_ROOT` | `/srv/models/captioner` | Root directory for relative `taggers.<name>.model` and `tags` paths (`wd-eva02-large-tagger-v3/`, `camie-tagger-v2.*`). |
| `FIZGIG_CAPTION_RUNNER` | `llama` | Executable used only when `FIZGIG_CAPTION_URL` is unset. |
| `FIZGIG_DATASET_ROOT` | `/datasets` | Local root corresponding to the UI's `/datasets`. |
| `FIZGIG_CAPTION_STATE` | `/workspace/user_data/caption-jobs` | Writable job SQLite and daemon log directory. |

When connected to a `llama.rs 0.4.x` daemon, Podling:
1. Validates every preset profile and required `"vision"` capability against `GET /api/profiles`.
2. Checks `max_loaded_models` via `GET /api/runtime` and executes distinct-model witness stages in parallel when `max_loaded_models >= 2` (reusing each image's encoded JPEG across shared-size witnesses).
3. For hybrid VLM + ONNX presets (such as `character_lora_anime`), runs the ONNX tagger first, supplies `booru_tags` into `distill` and `validate_image`, and preserves canonical ONNX Danbooru tags in the `taggy` variant alongside LLM-generated `long` and `short` prose.
4. For pure ONNX presets (`wd_eva02_tags`, `camie_v2_tags`), skips `llama.rs` entirely and emits `taggy` directly.
5. Calls `POST /api/unload` and clears cached ONNX sessions on job finish/cancel/failure when `FIZGIG_CAPTION_UNLOAD_ON_FINISH=1`.

## Included profiles, taggers & presets

- **GPU0 (RTX 4080):** `joycaption-beta-one`, `gemma4-12b-heretic`
- **GPU1 (RTX 3060):** `caprl-qwen3vl-4b`, `toriigate-0.5`, `opencaption-4b`, `qwen3-vl-8b-instruct`
- **Dual-GPU (GPU0 + GPU1, `tensor_split: 14,9`, `min_free_mib: 0`):** `gemma4-26b-a4b-fa` (stock `UD-Q4_K_XL` + `F16` `mmproj` + MTP + 90-site FlashAlign `profile.gguf` at scale `1.2`, `reasoning: "off"`), `gemma4-31b-fa` (stock `UD-Q4_K_XL` + `F16` `mmproj` + MTP + 58-site FlashAlign `profile.gguf` at scale `1.0`, `reasoning: "off"`)
- **ONNX CPU taggers (`FIZGIG_TAGGER_MODELS_ROOT`):** `wd-eva02-v3` (`selected_tags.csv`, probabilities), `camie-v2` (`camie-tagger-v2-metadata.json`, `refined_predictions` logits with sigmoid). Rating/meta/year/artist/copyright tags and pre-existing Danbooru character names are stripped by default so trigger tokens stay clean.

Configured presets in `presets.yaml`:

- **General:** `joycaption`, `caprl`, `opencaption`, `toriigate`, `qwen3vl_formatted`, `validated_dual`
- **Character LoRA (shot framing + angle disentanglement):** `character_lora_dual` (GPU0 + GPU1 → Gemma 4 12B), `character_lora_gemma26b_fa` (GPU0 + GPU1 → Gemma 4 26B-A4B w/ FlashAlign, recommended fast dual-GPU preset), `character_lora_gemma31b_fa` (GPU0 + GPU1 → Gemma 4 31B w/ FlashAlign), `character_lora_anime` (ToriiGate + CapRL + WD EVA02 Booru → Gemma 4 12B)
- **Fast booru tags only:** `wd_eva02_tags`, `camie_v2_tags`

## Standalone per-job fallback

If `FIZGIG_CAPTION_URL` is unset, Podling launches a private `llama daemon --config daemon.yaml` subprocess for each VLM job using `startup_timeout_seconds` and `shutdown_timeout_seconds` from `daemon.yaml`, keeps it for the job, and terminates it on exit. Keep `presets.yaml`, `daemon.yaml`, and sibling profile files in the same directory so relative references resolve.

## Recommended Character-LoRA workflow

1. **Datasets → Image prep:** Choose face detector & identity backend (`InsightFace + AdaFace` for people, `YOLO + DINOv2` for anime/drawn), test on one photo (`Test Photo`), and run `Auto Prep (Face Crops)` (or `Add crops only` on an already-captioned folder) so new crops are saved without overwriting existing `.txt` files.
2. **Datasets → Caption Studio → Auto-Caption:** Pick `character_lora_dual`, `character_lora_anime`, or an ONNX booru preset. Review the first 12 previews, pick `long` / `short` / `taggy`, and click **Apply** (exclusive no-clobber `os.link`).
3. **Datasets → Caption Studio → Shot Balance:** Audit close-up/upper-body/full-body ratios ($20\text{–}45\%$ portrait crops recommended), check angle diversity beyond front-only views, and click any bucket pill to filter and refine untagged captions.
