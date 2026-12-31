"""HTTP health, daemon discovery/lifecycle, and completion client for llama.rs servers."""

from __future__ import annotations

import contextlib
from collections.abc import Iterable
from dataclasses import dataclass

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


async def unload_daemon_profiles(
    client: httpx.AsyncClient, profiles: Iterable[str]
) -> None:
    """Best-effort unload of captioner workers on a persistent ``llama.rs`` daemon."""
    for name in sorted(set(profiles)):
        with contextlib.suppress(httpx.HTTPError):
            response = await client.post("/api/unload", json={"profile": name})
            if response.status_code in {200, 404, 409}:
                continue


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
    response.raise_for_status()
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
