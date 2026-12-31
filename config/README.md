# Podling Configuration & Examples

This directory holds captioning preset/daemon configurations and synthetic local model catalog examples.

## Inventory

### `config/captioning/`

Relocated from `examples/` in P1.8 and updated to the six `/srv/models/captioner` profiles for unified `llama.rs 0.4.x` multi-worker serving:

| File | Role | Relative path dependency |
| --- | --- | --- |
| [`captioning/presets.yaml`](captioning/presets.yaml) | `FIZGIG_CAPTION_CONFIG` entry point defining 10 presets (`joycaption`, `caprl`, `opencaption`, `toriigate`, `qwen3vl_formatted`, `validated_dual`, `character_lora_dual`, `character_lora_anime`, `wd_eva02_tags`, `camie_v2_tags`) and ONNX `taggers` (`wd-eva02-v3`, `camie-v2`). | `registry: daemon.yaml` resolves relative to `presets.yaml`'s parent directory; `taggers` resolve relative to `FIZGIG_TAGGER_MODELS_ROOT` (default `/srv/models/captioner`). |
| [`captioning/daemon.yaml`](captioning/daemon.yaml) | `llama daemon` listen address (`127.0.0.1:8090`), `max_loaded_models: 2`, timeouts (`180s` startup / `10s` shutdown), and 6 named `profiles`. | Each `profiles.<name>.config` resolves relative to `daemon.yaml`'s directory. |
| [`captioning/joycaption-beta-one.yaml`](captioning/joycaption-beta-one.yaml), [`captioning/gemma4-12b-heretic.yaml`](captioning/gemma4-12b-heretic.yaml) | GPU0 (RTX 4080) GGUF + projector profiles under `/srv/models/captioner`. | Referenced by `daemon.yaml`. |
| [`captioning/caprl-qwen3vl-4b.yaml`](captioning/caprl-qwen3vl-4b.yaml), [`captioning/toriigate-0.5.yaml`](captioning/toriigate-0.5.yaml), [`captioning/opencaption-4b.yaml`](captioning/opencaption-4b.yaml), [`captioning/qwen3-vl-8b-instruct.yaml`](captioning/qwen3-vl-8b-instruct.yaml) | GPU1 (RTX 3060) GGUF + projector profiles under `/srv/models/captioner`. | Referenced by `daemon.yaml`. |

When `FIZGIG_CAPTION_URL` is configured (e.g. `http://127.0.0.1:8090`), `CaptionJobs` connects to that persistent `llama.rs 0.4.x` daemon instead of launching a subprocess, validates profiles/vision capabilities against `/api/profiles`, runs distinct-model witnesses in parallel when `max_loaded_models >= 2`, and best-effort unloads used workers on completion/cancellation (`FIZGIG_CAPTION_UNLOAD_ON_FINISH=1`).

See [`captioning/README.md`](captioning/README.md) for environment variables and workflow details.

### `config/examples/`

| File | Role |
| --- | --- |
| [`examples/models.json`](examples/models.json) | Synthetic `version: 1` `FIZGIG_MODEL_CATALOG` fixture illustrating `active`, `external_roots`, and `bundles` keys consumed by `fizgig_local.catalog.Catalog`. |

## Migration note (`examples/` -> `config/captioning/`)

If an existing deployment or local shell sets:

```sh
FIZGIG_CAPTION_CONFIG=/path/to/podling/examples/presets.yaml
```

update it to:

```sh
FIZGIG_CAPTION_CONFIG=/path/to/podling/config/captioning/presets.yaml
```

`examples/` was removed after moving all tracked files to `config/captioning/`.
