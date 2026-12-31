"""Read-only live smoke probes for Podling MCP and WebUI gateway endpoints."""

from __future__ import annotations

import argparse
import asyncio
import http.cookiejar
import json
import re
import urllib.error
import urllib.request
from pathlib import Path

import httpx2 as httpx

MCP_SMOKE_DOC = "Read-only live protocol smoke test; no queue mutations or GPU work."
WEBUI_SMOKE_DOC = (
    "Check the live UI, authentication and model preferences without starting work."
)
READ_ONLY_MCP_TOOLS = (
    "get_status",
    "list_runs",
    "list_queue",
    "get_gpu_stats",
    "list_families",
    "list_model_bundles",
    "get_paths",
    "list_datasets",
    "list_outputs",
    "get_logs",
)


async def check_mcp(url: str, token: str) -> None:
    """Exercise read-only MCP tool calls against an explicitly authorized endpoint."""
    # Lazy imports keep this module importable in gateway-only installs without [mcp].
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client

    async with httpx.AsyncClient(trust_env=False) as anonymous:
        response = await anonymous.post(url, json={})
        assert response.status_code == 401
    async with (
        httpx.AsyncClient(
            headers={"Authorization": "Bearer " + token}, timeout=30, trust_env=False
        ) as http,
        streamable_http_client(url, http_client=http) as (read, write),
        ClientSession(read, write) as session,
    ):
        await session.initialize()
        tools = await session.list_tools()
        print(f"MCP handshake: {len(tools.tools)} tools")
        for name in READ_ONLY_MCP_TOOLS:
            result = await session.call_tool(name, {})
            assert not result.is_error, name
            print("PASS", name)


def main_mcp(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=MCP_SMOKE_DOC)
    parser.add_argument("--url", default="http://127.0.0.1:8083/mcp")
    parser.add_argument(
        "--token-file", type=Path, default=Path("/run/secrets/FIZGIG_PASSWORD")
    )
    args = parser.parse_args(argv)
    asyncio.run(check_mcp(args.url, args.token_file.read_text().strip()))


def check_webui(url: str, password: str) -> None:
    """Verify UI HTML, CSRF token, auth rejection, login, and read-only API calls."""
    base = url.rstrip("/")
    client = urllib.request.build_opener(
        urllib.request.ProxyHandler({}),
        urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()),
    )
    with client.open(base + "/", timeout=10) as response:
        page = response.read().decode()
    token = re.search(r'name="fizgig-token" content="([^"]+)"', page)
    if token is None:
        raise RuntimeError("Page does not contain the Fizgig session token")
    headers = {"X-Fizgig-Token": token.group(1), "Content-Type": "application/json"}
    try:
        client.open(
            urllib.request.Request(base + "/api/schema", headers=headers), timeout=10
        )
    except urllib.error.HTTPError as error:
        if error.code != 401:
            raise
    else:
        raise RuntimeError("Unauthenticated API unexpectedly accessible")
    request = urllib.request.Request(
        base + "/api/login",
        data=json.dumps({"password": password}).encode(),
        headers=headers,
    )
    with client.open(request, timeout=10) as response:
        assert response.status == 200
    for endpoint in ("schema", "prefs", "state"):
        request = urllib.request.Request(base + "/api/" + endpoint, headers=headers)
        with client.open(request, timeout=20) as response:
            data = json.load(response)
        if "error" in data:
            raise RuntimeError(f"{endpoint} API error: {data['error']}")
        if endpoint == "prefs":
            assert data["password_on"] is True
            assert data["output_default"] == "/workspace/output_loras"
        if endpoint == "state":
            print("UI family:", data.get("family"))
    print(
        "PASS: UI served, unauthenticated API rejected, login and authenticated APIs work"
    )


def main_webui(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description=WEBUI_SMOKE_DOC)
    parser.add_argument("--url", default="http://127.0.0.1:8082")
    parser.add_argument("--password-file", type=Path, required=True)
    args = parser.parse_args(argv)
    check_webui(args.url, args.password_file.read_text().strip())
