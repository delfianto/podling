# Podling task runner
#
# Prerequisites:
#   - Bun >= 1.4.5 and Node.js >= 26.15 (native frontend: cd frontend && bun ...)
#   - Python >= 3.12 and uv (native backend: cd backend && uv run --locked --extra mcp ...)
#   - Playwright Chromium for `test-browser` (bunx playwright install --only-shell chromium)
#   - Docker / Compose v2+ for container builds
#
# Safety guarantees:
#   - All installs are frozen (`--frozen-lockfile` / `--locked`).
#   - `check` is strictly non-mutating (never rewrites source files).
#   - `test-browser` always runs a fresh production build first.
#   - `smoke` requires an explicit mode, URL, and secret file.
#   - `dev` only terminates the backend child PID it launched itself.

set shell := ["bash", "-euo", "pipefail", "-c"]

frontend_dir := "frontend"
backend_dir := "backend"
tools_dir := "tools"

default:
    @just --list

# Frozen installs for all workspaces
setup:
    cd {{frontend_dir}} && bun install --frozen-lockfile
    cd {{backend_dir}} && uv sync --locked --extra mcp
    cd {{tools_dir}} && uv sync --locked --extra mcp

# Run the HTTP gateway and Vite dev server together (stops only the child PID it started)
dev:
    #!/usr/bin/env bash
    set -euo pipefail
    backend_host="${FIZGIG_WEBUI_HOST:-127.0.0.1}"
    backend_port="${FIZGIG_WEBUI_PORT:-8081}"
    frontend_host="${WEBUI_DEV_HOST:-127.0.0.1}"
    frontend_port="${WEBUI_DEV_PORT:-5173}"
    FIZGIG_WEBUI_HOST="$backend_host" FIZGIG_WEBUI_PORT="$backend_port" \
        uv --directory {{backend_dir}} run --locked --extra mcp python -m podling.api.app &
    backend_pid=$!
    cleanup() {
        kill "$backend_pid" 2>/dev/null || true
        wait "$backend_pid" 2>/dev/null || true
    }
    trap cleanup INT TERM EXIT
    FIZGIG_API_URL="http://${backend_host}:${backend_port}" \
        bun --cwd {{frontend_dir}} run dev --host "$frontend_host" --port "$frontend_port" --strictPort

# Run Vite dev server (native: cd frontend && bun run dev --host 127.0.0.1 --port 5173 --strictPort)
dev-frontend:
    cd {{frontend_dir}} && bun run dev --host "${WEBUI_DEV_HOST:-127.0.0.1}" --port "${WEBUI_DEV_PORT:-5173}" --strictPort

# Run Python HTTP gateway (native: cd backend && uv run --locked --extra mcp python -m podling.api.app)
dev-backend:
    cd {{backend_dir}} && FIZGIG_WEBUI_HOST="${FIZGIG_WEBUI_HOST:-127.0.0.1}" FIZGIG_WEBUI_PORT="${FIZGIG_WEBUI_PORT:-8081}" uv run --locked --extra mcp python -m podling.api.app

# Non-mutating formatting, lint, contract drift, and type checks across all workspaces
check: check-contracts
    cd {{frontend_dir}} && bun run check && bun run typecheck
    cd {{backend_dir}} && uv run --locked --extra mcp ruff format --check src tests tools && uv run --locked --extra mcp ruff check src tests tools && uv run --locked --extra mcp basedpyright
    cd {{tools_dir}} && uv run --locked --extra mcp ruff format --check src tests && uv run --locked --extra mcp ruff check src tests && uv run --locked --extra mcp basedpyright

# Regenerate contracts/openapi.yaml and frontend generated TypeScript types
contracts:
    cd {{backend_dir}} && uv run --locked --extra mcp python -m podling.api.contracts.export

# Check that generated OpenAPI and TypeScript contracts match Python source
check-contracts:
    cd {{backend_dir}} && uv run --locked --extra mcp python -m podling.api.contracts.export --check

# Run all unit and integration suites (hermetic, no GPU/live services)
test: test-frontend test-backend test-tools

# Run WebUI unit/integration tests under both Bun and Vitest
test-frontend:
    cd {{frontend_dir}} && bun test && bun run test

# Run Python unittest suite
test-backend:
    cd {{backend_dir}} && uv run --locked --extra mcp python -m unittest discover -s tests -v

# Run local dataset-prep toolkit unittest suite
test-tools:
    cd {{tools_dir}} && uv run --locked --extra mcp python -m unittest discover -s tests -v

# Build a fresh production bundle and execute Playwright Chromium workflows
test-browser:
    cd {{frontend_dir}} && bun run build && bun run test:browser

# Report coverage for Bun and Python (uses a disposable coverage DB)
coverage:
    #!/usr/bin/env bash
    set -euo pipefail
    (cd {{frontend_dir}} && bun test --coverage)
    tmp_cov=$(mktemp -d)
    trap 'rm -rf "$tmp_cov"' EXIT
    export COVERAGE_FILE="$tmp_cov/.coverage"
    (
        cd {{backend_dir}}
        uv run --locked --extra mcp --with coverage coverage run --branch --source=src -m unittest discover -s tests
        uv run --locked --extra mcp --with coverage coverage report -m
    )

# Build the production WebUI bundle
build:
    cd {{frontend_dir}} && bun run build

# Run a read-only smoke probe against an explicit authorized target
smoke mode="" url="" secret_file="":
    #!/usr/bin/env bash
    set -euo pipefail
    if [[ ( "{{mode}}" != "mcp" && "{{mode}}" != "webui" ) || -z "{{url}}" || -z "{{secret_file}}" || ! -r "{{secret_file}}" ]]; then
        echo "Usage: just smoke <mcp|webui> <url> <readable-secret-file>" >&2
        echo "Refusing to probe an implicit or default target." >&2
        exit 2
    fi
    if [[ "{{mode}}" == "mcp" ]]; then
        cd {{backend_dir}} && uv run --locked --extra mcp python -m fizgig_mcp.smoke_test --url "{{url}}" --token-file "{{secret_file}}"
    else
        cd {{backend_dir}} && uv run --locked --extra mcp python tools/smoke.py --url "{{url}}" --password-file "{{secret_file}}"
    fi
