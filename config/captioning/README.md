# Dataset captioning

Podling's gateway can run caption jobs through `llama.rs`. Set
`FIZGIG_CAPTION_CONFIG` to the absolute path of
`config/captioning/presets.yaml` (relocated from `examples/presets.yaml`). The
gateway starts a private `llama daemon --config daemon.yaml` for each job, keeps
it for all passes, then releases it. The registry port must be free and the
gateway must be able to run `llama` and its engine with access to the configured
weights and GPU.

Keep `presets.yaml`, `daemon.yaml`, `gemma-e2b.yaml`, and `gemma-e4b.yaml`
together in the same directory because `presets.yaml` references `daemon.yaml`
and `daemon.yaml` references the sibling profile files relatively.

| Environment variable | Purpose |
| --- | --- |
| `FIZGIG_CAPTION_RUNNER` | llama.rs executable, defaults to `llama` on PATH |
| `FIZGIG_DATASET_ROOT` | Local root corresponding to the UI's `/datasets`, defaults to `/datasets` |
| `FIZGIG_CAPTION_STATE` | Writable job and daemon log directory, defaults to `/workspace/user_data/caption-jobs` |

The sample profiles use the host's second visible CUDA device and Gemma 4 GGUFs
under `/srv/models`. Edit these profiles for your hardware and installed models.
To enable this in a container, make a compatible llama.rs/NVIDIA engine and the
registry, profiles and model files available inside that container. For local
web development, start the Python gateway on its own loopback port, set
`FIZGIG_UPSTREAM_URL` to the running Fizgig service, and point Vite at the local
gateway with `FIZGIG_API_URL`.

In Caption Studio, select a dataset and open **Generate captions**. A run
processes uncaptioned images directly inside that dataset folder. Review the
first 12 results and use **Apply captions** to publish the selected variant.
Existing sidecars, duplicate image stems, and images changed during a run are
preserved. Completed results are stored in SQLite. An interrupted run can be
retried by starting a new job.
