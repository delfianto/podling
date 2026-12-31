"""Loopback FizgigAPI helper (extracted into podling.integrations.fizgig in P4.7)."""

from __future__ import annotations

import asyncio
import json
import os
import re
from pathlib import Path
from typing import Any

import httpx2 as httpx
from mcp.server.mcpserver.exceptions import ToolError

from podling.core.paths import resolve_child_path
from podling.core.redaction import redact

MAX_BYTES = 8 * 1024 * 1024
Json = dict[str, Any]


def child(root: Path, name: str) -> Path:
    try:
        return resolve_child_path(root, name)
    except ValueError as exc:
        raise ToolError(str(exc)) from None


class FizgigAPI:
    def __init__(self, http: httpx.AsyncClient, password: str) -> None:
        self.http = http
        self.password = password
        self.token = ""
        self.auth_lock = asyncio.Lock()
        self.mutation_lock = asyncio.Lock()

    async def login(self) -> None:
        async with self.auth_lock:
            try:
                response = await self.http.get("/")
                response.raise_for_status()
                found = re.search(
                    r'name="fizgig-token" content="([^"]+)"', response.text
                )
                if found is None:
                    raise ToolError("Fizgig login page is incompatible")
                self.token = found.group(1)
                response = await self.http.post(
                    "/api/login",
                    json={"password": self.password},
                    headers={"X-Fizgig-Token": self.token},
                )
                if response.status_code != 200:
                    raise ToolError("Fizgig login failed")
            except httpx.HTTPError:
                raise ToolError("Fizgig UI is unavailable; check its health") from None

    async def request(self, route: str, body: Json | None = None, **params: Any) -> Any:
        if not self.token:
            await self.login()
        # Only named adapter methods supply routes; there is no raw-request tool.
        for attempt in range(2):
            try:
                async with self.http.stream(
                    "GET" if body is None else "POST",
                    "/api/" + route,
                    params=params,
                    json=body,
                    headers={"X-Fizgig-Token": self.token},
                ) as response:
                    if response.status_code in (401, 403) and attempt == 0:
                        await self.login()
                        continue
                    if response.status_code != 200:
                        raise ToolError(
                            f"Fizgig API {route} returned HTTP {response.status_code}"
                        )
                    content = bytearray()
                    async for chunk in response.aiter_bytes():
                        content.extend(chunk)
                        if len(content) > MAX_BYTES:
                            raise ToolError("Fizgig response exceeds 8 MiB")
                    data = redact(json.loads(content), self.password)
            except httpx.HTTPError:
                raise ToolError(
                    "Fizgig request failed or timed out; mutation outcome may be uncertain. Read status before retrying."
                ) from None
            except (ValueError, UnicodeError):
                raise ToolError("Fizgig returned invalid JSON") from None
            if isinstance(data, dict) and data.get("error"):
                raise ToolError(str(data["error"]))
            return data
        raise ToolError("Fizgig authentication failed")

    async def plan(self, family: str, values: Json, image_folder: str) -> Any:
        datasets = Path(os.environ.get("FIZGIG_DATASETS_ROOT", "/datasets")).resolve()
        folder = Path(image_folder).resolve()
        if (
            not folder.is_relative_to(datasets)
            or folder == datasets
            or not folder.is_dir()
        ):
            raise ToolError(
                "Training images must be an existing folder below /datasets"
            )
        if not values.get("LORA_NAME") or not re.fullmatch(
            r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", str(values["LORA_NAME"])
        ):
            raise ToolError(
                "Supply a LoRA name starting with a letter/digit and containing only letters, digits, _, . or -"
            )
        out = Path(
            str(values.get("LORA_OUTPUT_DIR") or "/workspace/output_loras")
        ).resolve()
        output_root = Path(
            os.environ.get("FIZGIG_OUTPUT_ROOT", "/workspace/output_loras")
        ).resolve()
        if not out.is_relative_to(output_root):
            raise ToolError("Training outputs must stay within the Fizgig output root")
        if any(str(k).startswith("__") for k in values):
            raise ToolError("Internal run-control fields cannot be supplied")
        if self.password in json.dumps(values):
            raise ToolError("Configuration must not contain credentials")
        schema = await self.request("schema")
        desc = next((f for f in schema["families"] if f["key"] == family), None)
        if desc is None:
            raise ToolError("Unknown Fizgig family; read get_family first")
        allowed = {
            r["key"]
            for s in desc["form"]["sections"]
            for r in s["rows"]
            if r and "key" in r
        }
        if set(values) - allowed:
            raise ToolError(
                "Configuration contains fields outside the selected family's form"
            )
        result = await self.request(
            "plan", {"family": family, "values": values, "image_folder": str(folder)}
        )
        if not isinstance(result, dict) or any(
            not isinstance(result.get(field), list)
            or not all(isinstance(issue, str) for issue in result[field])
            for field in ("problems", "warnings")
        ):
            raise ToolError("Invalid training plan response")
        if result.get("ok", True) is not True and not result["problems"]:
            raise ToolError("Training plan validation failed")
        return {
            **result,
            "family": family,
            "values": values,
            "image_folder": str(folder),
            "submitted": False,
        }
