# Container Build & Deployment

Podling builds into a single Python 3.12 runtime image with compiled Vue static assets and **no Node.js process at runtime**.

## Build and inspect

```sh
docker build --tag podling:local .
docker image inspect podling:local --format '{{json .Config.Cmd}} {{json .Config.ExposedPorts}}'
```

Expected image invariants:

- Runtime command: `["python", "-m", "podling.runtime.supervisor"]` (`python -m fizgig_mcp.supervise` retained as compatibility shim)
- Exposed ports: `8081/tcp` (HTTP gateway), `8083/tcp` (MCP `/mcp` and `/health`)
- Static bundle location: `FIZGIG_WEBUI_DIST=/opt/podling-webui`
- Python application root: `/opt/podling`

## Runtime supervision

`python -m podling.runtime.supervisor` launches and reaps two child process groups:

1. `python -m podling.api.app` — Starlette HTTP gateway on `0.0.0.0:8081`
2. `python -m podling.mcp.server` — StreamableHTTP MCP server on `0.0.0.0:8083`

**Fizgig** runs externally at `FIZGIG_UPSTREAM_URL`. If either Podling child process exits, the supervisor terminates both process groups (`SIGTERM`, escalating to `SIGKILL` after 25s) and exits non-zero.

## Environment variables

| Variable | Default | Scope | Purpose |
| --- | --- | --- | --- |
| `FIZGIG_UPSTREAM_URL` | `http://127.0.0.1:18081` | HTTP gateway | External Fizgig service base URL. Inside Docker, use service DNS (e.g., `http://fizgig:8081`) or `host.docker.internal` — never assume container `127.0.0.1` reaches a sibling container. |
| `FIZGIG_WEBUI_HOST` / `FIZGIG_WEBUI_PORT` | `0.0.0.0` / `8081` | HTTP gateway | Bind host and port for SPA + `/api/*` + `/ui-api/local/bundles` + `/api/dataset-captioner/*`. |
| `FIZGIG_WEBUI_DIST` | `/opt/podling-webui` (image) | HTTP gateway | Compiled Vue dist directory containing `index.html` and `assets/`. |
| `FIZGIG_API_URL` | `http://127.0.0.1:8081` | MCP server | Loopback HTTP gateway URL. Enforces `127.0.0.1`, `localhost`, or `::1`. |
| `FIZGIG_MCP_PORT` | `8083` | MCP server | StreamableHTTP MCP bind port (`/mcp` and `/health`). |
| `FIZGIG_MCP_ALLOWED_HOSTS` | `localhost:*,127.0.0.1:*,fizgig:*` | MCP server | DNS-rebinding protection allowlist. |
| `FIZGIG_PASSWORD` / `FIZGIG_AUTH_FILE` | `/run/secrets/FIZGIG_PASSWORD` | MCP server | Shared bearer token and service password. Supply at runtime; never bake into images. |
| `FIZGIG_DATASET_ROOT` | `/datasets` | Captioning | Dataset root used by `CaptionJobs`. |
| `FIZGIG_DATASETS_ROOT` | `/datasets` | MCP server | Dataset root used by MCP dataset/caption tools. Keep both set identically. |
| `FIZGIG_OUTPUT_ROOT` | `/workspace/output_loras` | MCP / gateway | Allowed root for trained LoRAs, checkpoints, and previews. |
| `FIZGIG_USER_DATA` | `/workspace/user_data` | CLI / MCP | Holds `prefs.json`, `web_state.json`, `logs/`, and default caption state. |
| `FIZGIG_MODEL_CATALOG` | `/etc/fizgig/models.json` | Gateway / MCP / CLI | Local manifest bundle catalog (version 1). |
| `FIZGIG_MANIFEST_ROOT` | `/catalog` | `fizgig_local` | Read-only ComfyUI/family inventory manifests. |
| `FIZGIG_MODELS_ROOT` | `/models` | `fizgig_local` | Read-only model weights directory. |
| `FIZGIG_OFFLINE` | `1` | Python workers | Enables `fizgig_local.offline` non-loopback socket blocking and HF offline env flags. |
| `FIZGIG_CAPTION_CONFIG` | unset | Captioning | Absolute path to `presets.yaml` (see [../../config/captioning/README.md](../../config/captioning/README.md)). |
| `FIZGIG_CAPTION_STATE` | `/workspace/user_data/caption-jobs` | Captioning | Writable directory holding `jobs.sqlite3` and daemon logs. |
| `FIZGIG_CAPTION_RUNNER` | `llama` | Captioning | Local `llama.rs` executable when spawning a private loopback daemon. |
| `FIZGIG_CAPTION_URL` | unset | Captioning | Optional external `llama.rs` HTTP endpoint instead of spawning a local daemon. |

## Local Compose example

[`compose.yaml`](../../compose.yaml) defines a project-scoped (`podling-local`) stack with loopback-only host bindings (defaulting to `127.0.0.1:18082->8081` and `127.0.0.1:18083->8083` to avoid colliding with an existing host mapping on `8082`/`8083`), runtime secret mounting via `/run/secrets/fizgig_password`, required data mounts, and an optional `captioning` profile for an external `llama.rs` HTTP daemon.

Inside Docker, `127.0.0.1` inside the `podling` container is its own loopback namespace — it never reaches a sibling container. Point `FIZGIG_UPSTREAM_URL` at a sibling service name on a shared Docker network (e.g., `http://fizgig:8081`), or use `host.docker.internal` with `extra_hosts: ["host.docker.internal:host-gateway"]` for a host-bound upstream.

Validate the rendered config with synthetic paths and secret:

```sh
tmp=$(mktemp -d)
printf 'synthetic-check-only\n' > "$tmp/pw"
mkdir -p "$tmp/datasets" "$tmp/outputs" "$tmp/user_data"
FIZGIG_PASSWORD_FILE="$tmp/pw" \
PODLING_DATASETS_DIR="$tmp/datasets" \
PODLING_OUTPUT_DIR="$tmp/outputs" \
PODLING_USER_DATA_DIR="$tmp/user_data" \
docker compose --env-file /dev/null -p podling-cfg-test -f compose.yaml config --quiet
rm -rf "$tmp"
```

## Read-only smoke checks (authorized targets only)

Only run smoke probes against an explicitly authorized deployment URL and secret file. Never print secret values.

```sh
cd backend
uv run --locked --extra mcp python -m fizgig_mcp.smoke_test --url "$MCP_URL" --token-file "$MCP_TOKEN_FILE"
uv run --locked --extra mcp python tools/smoke.py --url "$WEBUI_URL" --password-file "$WEBUI_PASSWORD_FILE"
```

`tools/smoke.py` verifies CSRF meta injection, 401 rejection before login, login, and `/api/{schema,prefs,state}`. It assumes `password_on is True` and `output_default == "/workspace/output_loras"` in `/api/prefs`.

See [../architecture/overview.md](../architecture/overview.md) and [../../backend/AGENTS.md](../../backend/AGENTS.md) for authentication and process-isolation details.
