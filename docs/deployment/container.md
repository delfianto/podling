# Container Build & Deployment

Podling builds into a single Python 3.12 runtime image with compiled Vue static assets and **no Node.js process at runtime**.

## Build and inspect

```sh
docker build --tag podling:local .
docker image inspect podling:local --format '{{json .Config.Cmd}} {{json .Config.ExposedPorts}}'
```

Expected image invariants:

- Runtime command: `["python", "-m", "fizgig_mcp.supervise"]`
- Exposed ports: `8081/tcp` (HTTP gateway), `8083/tcp` (MCP `/mcp` and `/health`)
- Static bundle location: `FIZGIG_WEBUI_DIST=/opt/podling-webui`
- Python application root: `/opt/podling`

## Runtime supervision

`python -m fizgig_mcp.supervise` launches and reaps two child process groups:

1. `python -m fizgig_mcp.webui` — Starlette HTTP gateway on `0.0.0.0:8081`
2. `python -m fizgig_mcp.server` — StreamableHTTP MCP server on `0.0.0.0:8083`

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
| `FIZGIG_CAPTION_CONFIG` | unset | Captioning | Absolute path to `presets.yaml` (see [../../examples/README.md](../../examples/README.md)). |
| `FIZGIG_CAPTION_STATE` | `/workspace/user_data/caption-jobs` | Captioning | Writable directory holding `jobs.sqlite3` and daemon logs. |
| `FIZGIG_CAPTION_RUNNER` | `llama` | Captioning | Local `llama.rs` executable when spawning a private loopback daemon. |
| `FIZGIG_CAPTION_URL` | unset | Captioning | Optional external `llama.rs` HTTP endpoint instead of spawning a local daemon. |

## Read-only smoke checks (authorized targets only)

Only run smoke probes against an explicitly authorized deployment URL and secret file. Never print secret values.

```sh
cd mcp
uv run --locked --extra mcp python -m fizgig_mcp.smoke_test --url "$MCP_URL" --token-file "$MCP_TOKEN_FILE"
uv run --locked --extra mcp python tools/smoke.py --url "$WEBUI_URL" --password-file "$WEBUI_PASSWORD_FILE"
```

`tools/smoke.py` verifies CSRF meta injection, 401 rejection before login, login, and `/api/{schema,prefs,state}`. It assumes `password_on is True` and `output_default == "/workspace/output_loras"` in `/api/prefs`.

See [../architecture/overview.md](../architecture/overview.md) and [../../mcp/AGENTS.md](../../mcp/AGENTS.md) for authentication and process-isolation details.
