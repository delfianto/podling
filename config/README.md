# Podling Configuration & Examples

This directory holds captioning preset/daemon configurations and synthetic local model catalog examples.

## Inventory

### `config/captioning/`

Relocated from `examples/` in P1.8. All four YAML files stay in the same directory so relative lookup paths remain valid:

| File | Role | Relative path dependency |
| --- | --- | --- |
| [`captioning/presets.yaml`](captioning/presets.yaml) | `FIZGIG_CAPTION_CONFIG` entry point defining `direct` and `validated` captioning presets. | `registry: daemon.yaml` is resolved relative to `presets.yaml`'s parent directory via `(config.parent / settings.registry).resolve()`. |
| [`captioning/daemon.yaml`](captioning/daemon.yaml) | `llama daemon` listen address (`127.0.0.1:8094`), timeouts, and named `profiles`. | Each `profiles.<name>.config` resolves relative to `daemon.yaml`'s directory (`gemma-e2b.yaml`, `gemma-e4b.yaml`). |
| [`captioning/gemma-e2b.yaml`](captioning/gemma-e2b.yaml) | Example Gemma 4 E2B profile referencing `/srv/models` and `CUDA_VISIBLE_DEVICES: "1"`. | Referenced by `daemon.yaml` (`profiles.gemma-e2b.config`). |
| [`captioning/gemma-e4b.yaml`](captioning/gemma-e4b.yaml) | Example Gemma 4 E4B profile referencing `/srv/models` and `CUDA_VISIBLE_DEVICES: "1"`. | Referenced by `daemon.yaml` (`profiles.gemma-e4b.config`). |

When `FIZGIG_CAPTION_URL` is configured, `CaptionJobs` connects to that remote HTTP endpoint instead of launching `llama daemon`; if a sibling `registry` file exists it still validates that every stage's `model` is defined in `profiles`.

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
