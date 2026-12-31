"""HTTP health, daemon discovery/lifecycle, and completion client for llama.rs servers."""

from __future__ import annotations

import asyncio
import contextlib
import json
from collections.abc import AsyncGenerator, Iterable
from dataclasses import dataclass
from typing import Any

import httpx2 as httpx


@dataclass(frozen=True)
class DaemonProfileInfo:
    id: str
    capabilities: tuple[str, ...]
    idle_timeout_seconds: int = 0
    min_free_mib: int = 0
    force_cpu: bool = False


@dataclass(frozen=True)
class DaemonRuntimeInfo:
    state: str
    max_loaded_models: int = 1
    active_requests: int = 0
    queued: int = 0


async def check_llama_health(client: httpx.AsyncClient) -> None:
    """Verify remote caption server health, converting transport/HTTP errors."""
    try:
        response = await client.get("/health")
        response.raise_for_status()
    except (httpx.ConnectError, httpx.HTTPStatusError) as exc:
        raise RuntimeError("Caption service is unavailable") from exc


async def fetch_daemon_profiles(
    client: httpx.AsyncClient,
) -> dict[str, DaemonProfileInfo] | None:
    """Return registered ``llama.rs`` daemon profiles, or ``None`` for non-daemon servers."""
    try:
        response = await client.get("/api/profiles")
    except httpx.HTTPError as exc:
        raise RuntimeError("Caption service is unavailable") from exc
    if response.status_code == 404:
        return None
    if not response.is_success:
        raise RuntimeError(
            f"Caption service profile discovery failed (HTTP {response.status_code})"
        )
    payload = response.json()
    raw_items = payload.get("data") if isinstance(payload, dict) else None
    if not isinstance(raw_items, list):
        raise TypeError("Caption service returned an invalid profile list")
    profiles: dict[str, DaemonProfileInfo] = {}
    for item in raw_items:
        if not isinstance(item, dict) or not isinstance(item.get("id"), str):
            continue
        raw_caps = item.get("capabilities")
        caps = (
            tuple(c for c in raw_caps if isinstance(c, str))
            if isinstance(raw_caps, list)
            else ()
        )
        idle = item.get("idle_timeout_seconds")
        min_free = item.get("min_free_mib")
        force_cpu = item.get("force_cpu")
        profiles[item["id"]] = DaemonProfileInfo(
            id=item["id"],
            capabilities=caps,
            idle_timeout_seconds=idle
            if isinstance(idle, int) and not isinstance(idle, bool)
            else 0,
            min_free_mib=min_free
            if isinstance(min_free, int) and not isinstance(min_free, bool)
            else 0,
            force_cpu=bool(force_cpu) if isinstance(force_cpu, bool) else False,
        )
    return profiles


async def fetch_daemon_runtime(
    client: httpx.AsyncClient,
) -> DaemonRuntimeInfo | None:
    """Return ``llama.rs`` daemon runtime capacity, or ``None`` for non-daemon servers."""
    try:
        response = await client.get("/api/runtime")
    except httpx.HTTPError as exc:
        raise RuntimeError("Caption service is unavailable") from exc
    if response.status_code == 404:
        return None
    if not response.is_success:
        raise RuntimeError(
            f"Caption service runtime check failed (HTTP {response.status_code})"
        )
    payload = response.json()
    if not isinstance(payload, dict):
        return None
    state = payload.get("state")
    max_loaded = payload.get("max_loaded_models")
    active = payload.get("active_requests")
    queued = payload.get("queued")
    return DaemonRuntimeInfo(
        state=state if isinstance(state, str) else "unknown",
        max_loaded_models=max_loaded
        if isinstance(max_loaded, int)
        and not isinstance(max_loaded, bool)
        and max_loaded > 0
        else 1,
        active_requests=active
        if isinstance(active, int) and not isinstance(active, bool)
        else 0,
        queued=queued
        if isinstance(queued, int) and not isinstance(queued, bool)
        else 0,
    )


def _device_matches(worker_device: str, target: str) -> bool:
    worker = worker_device.strip().lower()
    needle = target.strip().lower()
    if worker == needle:
        return True
    if needle.startswith("gpu") and needle[3:].isdigit():
        return worker == f"cuda{int(needle[3:])}"
    if needle.isdigit():
        return worker == f"cuda{int(needle)}"
    return False


async def unload_daemon_profiles(
    client: httpx.AsyncClient,
    profiles: Iterable[str],
    *,
    wait_ms: int = 5000,
) -> list[str]:
    """Best-effort drain-and-unload of captioner workers on a persistent ``llama.rs`` daemon."""
    unloaded: list[str] = []
    for name in sorted(set(profiles)):
        with contextlib.suppress(httpx.HTTPError):
            response = await client.post(
                "/api/unload", json={"profile": name, "wait_ms": max(0, wait_ms)}
            )
            if response.status_code in {400, 422}:
                response = await client.post("/api/unload", json={"profile": name})
            if response.status_code == 200:
                payload = response.json()
                if isinstance(payload, dict) and isinstance(
                    payload.get("unloaded"), list
                ):
                    unloaded.extend(
                        item for item in payload["unloaded"] if isinstance(item, str)
                    )
                else:
                    unloaded.append(name)
            elif response.status_code in {404, 409}:
                continue
    return sorted(set(unloaded))


async def yield_daemon_vram(
    client: httpx.AsyncClient,
    *,
    device: str | None = None,
    all_profiles: bool = False,
    wait_ms: int = 15000,
) -> dict[str, Any]:
    """Cooperatively drain and unload matching ``llama.rs`` workers to yield VRAM."""
    bounded_wait = max(0, min(wait_ms, 300_000))
    payload: dict[str, Any] = {"wait_ms": bounded_wait}
    if all_profiles or not device:
        payload["all"] = True
    else:
        payload["device"] = device
    response = await client.post("/api/unload", json=payload)
    if response.status_code in {400, 422}:
        # Backwards compatibility for llama.rs <= 0.4.1 without all/device/wait_ms.
        rt_resp = await client.get("/api/runtime")
        rt_resp.raise_for_status()
        rt_data = rt_resp.json()
        raw_workers = rt_data.get("workers") if isinstance(rt_data, dict) else None
        targets: list[str] = []
        if isinstance(raw_workers, list):
            for worker in raw_workers:
                if not isinstance(worker, dict):
                    continue
                profile = worker.get("profile")
                w_dev = worker.get("device")
                if not isinstance(profile, str):
                    continue
                if (
                    all_profiles
                    or not device
                    or (isinstance(w_dev, str) and _device_matches(w_dev, device))
                ):
                    targets.append(profile)
        unloaded = await unload_daemon_profiles(client, targets, wait_ms=0)
        return {
            "state": "idle" if not (set(targets) - set(unloaded)) else "ready",
            "unloaded": unloaded,
            "fallback": True,
        }
    if response.status_code == 409:
        raise RuntimeError(
            "Caption daemon worker is busy and did not drain before timeout"
        )
    if not response.is_success:
        raise RuntimeError(
            f"Caption daemon VRAM yield failed (HTTP {response.status_code})"
        )
    parsed = response.json()
    if isinstance(parsed, dict):
        return parsed
    return {"state": "unknown", "unloaded": []}


async def stream_daemon_events(
    client: httpx.AsyncClient,
) -> AsyncGenerator[tuple[str, dict[str, Any]]]:
    """Stream real-time ``runtime`` and ``worker`` SSE events from ``/api/events``."""
    async with client.stream(
        "GET", "/api/events", headers={"Accept": "text/event-stream"}
    ) as response:
        if not response.is_success:
            raise RuntimeError(
                f"Caption daemon event stream unavailable (HTTP {response.status_code})"
            )
        event_name = "message"
        data_lines: list[str] = []
        async for line in response.aiter_lines():
            if not line:
                if data_lines:
                    raw = "\n".join(data_lines)
                    data_lines = []
                    with contextlib.suppress(ValueError):
                        parsed = json.loads(raw)
                        if isinstance(parsed, dict):
                            yield event_name, parsed
                event_name = "message"
                continue
            if line.startswith(":"):
                continue
            if line.startswith("event:"):
                event_name = line[6:].strip() or "message"
            elif line.startswith("data:"):
                data_lines.append(line[5:].lstrip())
        if data_lines:
            with contextlib.suppress(ValueError):
                parsed = json.loads("\n".join(data_lines))
                if isinstance(parsed, dict):
                    yield event_name, parsed


async def generate_completion(
    client: httpx.AsyncClient,
    *,
    model: str,
    prompt: str,
    context: str = "",
    image_data_url: str | None = None,
    max_tokens: int = 512,
    temperature: float = 0.0,
) -> str:
    """Call ``/v1/chat/completions`` and require a finished, nonempty string result."""
    content: list[dict[str, str | dict[str, str]]] = [
        {"type": "text", "text": prompt + context}
    ]
    if image_data_url:
        content.append({"type": "image_url", "image_url": {"url": image_data_url}})
    for attempt in range(5):
        try:
            response = await client.post(
                "/v1/chat/completions",
                json={
                    "model": model,
                    "messages": [{"role": "user", "content": content}],
                    "stream": False,
                    "max_tokens": max_tokens,
                    "temperature": temperature,
                },
            )
        except httpx.ConnectError:
            if attempt >= 4:
                raise
            await asyncio.sleep((0.5, 1.5, 3.0, 5.0)[attempt])
            continue
        if response.status_code in {502, 503, 504} and attempt < 4:
            await asyncio.sleep((0.5, 1.5, 3.0, 5.0)[attempt])
            continue
        response.raise_for_status()
        break
    else:  # pragma: no cover - loop either breaks or raises
        raise RuntimeError("Caption request failed after retries")
    data = response.json()
    choices = data.get("choices") if isinstance(data, dict) else None
    choice = choices[0] if isinstance(choices, list) and choices else None
    if not isinstance(choice, dict) or not isinstance(choice.get("message"), dict):
        raise TypeError("Model returned an invalid completion")
    text = choice["message"].get("content")
    if (
        choice.get("finish_reason") != "stop"
        or not isinstance(text, str)
        or not text.strip()
    ):
        raise ValueError("Model returned an empty or unfinished caption")
    return text.strip()
