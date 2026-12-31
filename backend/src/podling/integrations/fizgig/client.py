"""Fizgig loopback service client and gateway proxy exchange helpers."""

from __future__ import annotations

import asyncio
import contextlib
import json
import os
from collections.abc import AsyncGenerator, Awaitable, Callable
from pathlib import Path
from typing import Any

import httpx2 as httpx

from podling.core.errors import PodlingError
from podling.core.redaction import redact
from podling.domains.training.models import (
    MUTATING_TRAINING_ROUTES,
    UNCERTAIN_MUTATION_MESSAGE,
    TrainingDomainError,
    TrainingPlanRequest,
)
from podling.domains.training.service import TrainingDomainService
from podling.integrations.llama.client import yield_daemon_vram

from .authentication import FizgigServiceAuth
from .schemas import MAX_BYTES, Json


class FizgigClientError(PodlingError):
    """Error raised when communicating with or validating responses from Fizgig."""


class _FizgigTrainingPort:
    def __init__(self, api: FizgigAPI) -> None:
        self._api = api

    async def fetch_schema(self) -> dict[str, Any]:
        return await self._api.request("schema")

    async def fetch_run(self) -> dict[str, Any]:
        return await self._api.request("run")

    async def request_plan(self, payload: dict[str, Any]) -> Any:
        return await self._api.request("plan", payload)

    async def dispatch_start(self, payload: dict[str, Any]) -> dict[str, Any]:
        await self._api.try_yield_caption_vram()
        return await self._api.request("start", payload)

    async def dispatch_queue_add(self, payload: dict[str, Any]) -> dict[str, Any]:
        if self._api.yield_on_next_queue_add:
            await self._api.try_yield_caption_vram()
        return await self._api.request("queue/add", payload)


class FizgigAPI:
    """Authenticated loopback client for named MCP adapter operations."""

    def __init__(self, http: httpx.AsyncClient, password: str) -> None:
        self.http = http
        self.password = password
        self.auth = FizgigServiceAuth(http, password)
        self.mutation_lock = asyncio.Lock()
        self.yield_on_next_queue_add = False
        self.training = TrainingDomainService(_FizgigTrainingPort(self))

    @property
    def token(self) -> str:
        return self.auth.token

    @token.setter
    def token(self, value: str) -> None:
        self.auth.token = value

    @property
    def auth_lock(self) -> asyncio.Lock:
        return self.auth.auth_lock

    async def login(self) -> None:
        try:
            await self.auth.login()
        except RuntimeError as exc:
            raise FizgigClientError(str(exc)) from None
        except httpx.HTTPError:
            raise FizgigClientError(
                "Fizgig UI is unavailable; check its health"
            ) from None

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
                    if not (200 <= response.status_code < 300):
                        if (
                            body is not None
                            and route in MUTATING_TRAINING_ROUTES
                            and response.status_code in {502, 504}
                        ):
                            raise FizgigClientError(UNCERTAIN_MUTATION_MESSAGE)
                        raise FizgigClientError(
                            f"Fizgig API {route} returned HTTP {response.status_code}"
                        )
                    content = bytearray()
                    async for chunk in response.aiter_bytes():
                        content.extend(chunk)
                        if len(content) > MAX_BYTES:
                            raise FizgigClientError("Fizgig response exceeds 8 MiB")
                    raw_bytes = bytes(content)
                    parsed = json.loads(raw_bytes)
                    if (
                        body is not None
                        and route in MUTATING_TRAINING_ROUTES
                        and not isinstance(parsed, dict)
                    ):
                        raise FizgigClientError(UNCERTAIN_MUTATION_MESSAGE)
                    data = redact(parsed, self.password)
            except httpx.HTTPError:
                raise FizgigClientError(UNCERTAIN_MUTATION_MESSAGE) from None
            except (ValueError, UnicodeError):
                if body is not None and route in MUTATING_TRAINING_ROUTES:
                    raise FizgigClientError(UNCERTAIN_MUTATION_MESSAGE) from None
                raise FizgigClientError("Fizgig returned invalid JSON") from None
            if isinstance(data, dict) and data.get("error"):
                raise FizgigClientError(str(data["error"]))
            if (
                body is not None
                and route in MUTATING_TRAINING_ROUTES
                and isinstance(data, dict)
                and data.get("ok") is False
            ):
                raise FizgigClientError("Training request rejected by the worker.")
            return data
        raise FizgigClientError("Fizgig authentication failed")

    async def stream_sse(
        self, route: str, **params: Any
    ) -> AsyncGenerator[dict[str, Any]]:
        """Stream JSON SSE ``data:`` payloads from an authenticated gateway route."""
        if not self.token:
            await self.login()
        for attempt in range(2):
            try:
                async with self.http.stream(
                    "GET",
                    "/api/" + route,
                    params=params,
                    headers={
                        "X-Fizgig-Token": self.token,
                        "Accept": "text/event-stream",
                    },
                    timeout=httpx.Timeout(None, connect=10.0),
                ) as response:
                    if response.status_code in (401, 403) and attempt == 0:
                        await self.login()
                        continue
                    if not (200 <= response.status_code < 300):
                        raise FizgigClientError(
                            f"Fizgig API {route} returned HTTP {response.status_code}"
                        )
                    data_lines: list[str] = []
                    frame_bytes = 0
                    async for line in response.aiter_lines():
                        if not line:
                            if data_lines:
                                raw = "\n".join(data_lines)
                                data_lines = []
                                frame_bytes = 0
                                with contextlib.suppress(ValueError):
                                    parsed = json.loads(raw)
                                    cleaned = redact(parsed, self.password)
                                    if isinstance(cleaned, dict):
                                        yield cleaned
                            continue
                        if line.startswith(":"):
                            continue
                        if line.startswith("data:"):
                            chunk = line[5:].lstrip()
                            frame_bytes += len(chunk.encode("utf-8"))
                            if frame_bytes > MAX_BYTES:
                                raise FizgigClientError(
                                    "Fizgig SSE event exceeds 8 MiB"
                                )
                            data_lines.append(chunk)
                    if data_lines:
                        with contextlib.suppress(ValueError):
                            parsed = json.loads("\n".join(data_lines))
                            cleaned = redact(parsed, self.password)
                            if isinstance(cleaned, dict):
                                yield cleaned
                    return
            except httpx.HTTPError:
                raise FizgigClientError(
                    "Fizgig SSE stream failed or disconnected"
                ) from None
        raise FizgigClientError("Fizgig authentication failed")

    async def try_yield_caption_vram(self) -> None:
        """Best-effort cooperative unload of llama.rs workers on the training GPU."""
        caption_url = os.environ.get("FIZGIG_CAPTION_URL", "").strip()
        if not caption_url:
            return
        device: str | None = None
        with contextlib.suppress(FizgigClientError, ValueError, TypeError, KeyError):
            prefs = await self.request("prefs")
            raw_dev = prefs.get("cuda_device") if isinstance(prefs, dict) else None
            if raw_dev is not None and str(raw_dev).strip().isdigit():
                device = f"CUDA{int(str(raw_dev).strip())}"
        with contextlib.suppress(httpx.HTTPError, RuntimeError, ValueError, TypeError):
            async with httpx.AsyncClient(
                base_url=caption_url.rstrip("/"),
                timeout=httpx.Timeout(20.0, connect=3.0),
                trust_env=False,
            ) as daemon_client:
                await yield_daemon_vram(
                    daemon_client,
                    device=device,
                    all_profiles=device is None,
                    wait_ms=15000,
                )

    async def plan(self, family: str, values: Json, image_folder: str) -> Any:
        datasets = Path(os.environ.get("FIZGIG_DATASETS_ROOT", "/datasets"))
        output_root = Path(
            os.environ.get("FIZGIG_OUTPUT_ROOT", "/workspace/output_loras")
        )
        req = TrainingPlanRequest(
            family=family, values=values, image_folder=image_folder
        )
        try:
            normalized, folder = await self.training.prepare_plan(
                req,
                datasets_root=datasets,
                output_root=output_root,
                secret=self.password,
            )
        except TrainingDomainError as exc:
            raise FizgigClientError(str(exc)) from None
        return normalized.to_mcp_dict(req, resolved_folder=str(folder), submitted=False)

    async def list_queue(self) -> dict[str, Any]:
        try:
            return await self.training.list_queue()
        except TrainingDomainError as exc:
            raise FizgigClientError(str(exc)) from None

    async def start_training(
        self,
        family: str,
        values: Json,
        image_folder: str,
        *,
        confirm_warnings: bool = False,
        confirm_warnings_fn: Callable[[tuple[str, ...]], Awaitable[bool]] | None = None,
    ) -> dict[str, Any]:
        datasets = Path(os.environ.get("FIZGIG_DATASETS_ROOT", "/datasets"))
        output_root = Path(
            os.environ.get("FIZGIG_OUTPUT_ROOT", "/workspace/output_loras")
        )
        req = TrainingPlanRequest(
            family=family, values=values, image_folder=image_folder
        )
        async with self.mutation_lock:
            try:
                return await self.training.start_training(
                    req,
                    datasets_root=datasets,
                    output_root=output_root,
                    secret=self.password,
                    allow_warning_override=confirm_warnings,
                    confirm_warnings_fn=confirm_warnings_fn,
                )
            except TrainingDomainError as exc:
                raise FizgigClientError(str(exc)) from None

    async def queue_training(
        self,
        family: str,
        values: Json,
        image_folder: str,
        allow_dispatch: bool = False,
        *,
        confirm_warnings: bool = False,
        confirm_warnings_fn: Callable[[tuple[str, ...]], Awaitable[bool]] | None = None,
    ) -> dict[str, Any]:
        datasets = Path(os.environ.get("FIZGIG_DATASETS_ROOT", "/datasets"))
        output_root = Path(
            os.environ.get("FIZGIG_OUTPUT_ROOT", "/workspace/output_loras")
        )
        req = TrainingPlanRequest(
            family=family, values=values, image_folder=image_folder
        )
        async with self.mutation_lock:
            self.yield_on_next_queue_add = allow_dispatch
            try:
                return await self.training.queue_training(
                    req,
                    datasets_root=datasets,
                    output_root=output_root,
                    secret=self.password,
                    allow_dispatch=allow_dispatch,
                    allow_warning_override=confirm_warnings,
                    confirm_warnings_fn=confirm_warnings_fn,
                )
            except TrainingDomainError as exc:
                raise FizgigClientError(str(exc)) from None
            finally:
                self.yield_on_next_queue_add = False
