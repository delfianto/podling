"""Batch VLM/ONNX captioning and cooperative llama.rs daemon MCP tools (8)."""

from __future__ import annotations

import asyncio
import contextlib
import re
from pathlib import Path
from typing import Any, Literal

import httpx2 as httpx
from mcp.server import MCPServer
from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from podling.core.settings import load_backend_config
from podling.domains.datasets.models import DatasetDomainError
from podling.domains.datasets.paths import normalize_dataset_input
from podling.integrations.fizgig.schemas import Json
from podling.integrations.llama.client import (
    fetch_daemon_profiles,
    fetch_daemon_runtime,
    yield_daemon_vram,
)

from ..api_bridge import McpApiBridge
from ..elicitation import safe_report_progress

_JOB_ID_RE = re.compile(r"^[a-fA-F0-9_-]{1,64}$")
_TERMINAL_STATES = frozenset({"complete", "failed", "cancelled"})


def _datasets_root() -> Path:
    return Path(load_backend_config().paths.datasets_root)


def _validate_job_id(job_id: str) -> str:
    cleaned = job_id.strip()
    if not _JOB_ID_RE.match(cleaned):
        raise ToolError("Invalid caption job ID")
    return cleaned


def _caption_next_action(status: dict[str, Any], *, applied: bool = False) -> str:
    state = status.get("status")
    job_id = status.get("id", "")
    dataset = status.get("folder", "")
    generated = status.get("generated", 0)
    total = status.get("total", 0)
    if state == "running":
        return (
            f"Caption job {job_id!r} is still running ({generated}/{total}). "
            f"Call get_caption_job(job_id={job_id!r}, wait_seconds=25) to stream updates."
        )
    if state == "complete":
        if applied:
            return (
                f"Captions written for {dataset!r}. "
                f"Call audit_dataset_shot_balance(dataset={dataset!r}) next."
            )
        return (
            f"Generation complete ({generated}/{total}); .txt sidecars are NOT written yet. "
            f"Call apply_caption_job(job_id={job_id!r}, variant='long') next."
        )
    if state == "cancelled":
        return (
            f"Caption job {job_id!r} was cancelled. Inspect preview or start a new job."
        )
    return f"Caption job {job_id!r} failed: {status.get('failure') or 'see preview errors'}."


def _preset_hint(name: str) -> str:
    hints = {
        "character_lora_dual": "Recommended for photoreal/3D Character LoRAs (dual VLM + ONNX tags, disentangled framing/angle).",
        "character_lora_anime": "Recommended for anime/2D Character LoRAs (ToriiGate + WD EVA02 tags).",
        "wd_eva02_tags": "Fast CPU-only ONNX Danbooru tags (no llama.rs VRAM used).",
        "camie_v2_tags": "Fast CPU-only ONNX Camie v2 Danbooru tags (no llama.rs VRAM used).",
    }
    return hints.get(name, "")


def register_captioning_tools(
    server: MCPServer,
    api: McpApiBridge,
    read: ToolAnnotations,
    write: ToolAnnotations,
) -> None:
    @server.tool(annotations=read)
    async def list_caption_presets() -> Json:
        """List batch captioning presets and output variants (long/short/taggy) with Character-LoRA guidance."""
        raw = await api.request("v1/captioning/options")
        presets = raw.get("presets", []) if isinstance(raw, dict) else []
        enriched = []
        for item in presets:
            if not isinstance(item, dict):
                continue
            name = str(item.get("name") or item.get("id") or "")
            entry = dict(item)
            hint = _preset_hint(name)
            if hint:
                entry["hint"] = hint
            enriched.append(entry)
        return {
            "presets": enriched,
            "next_action": "Call start_caption_job(dataset=..., preset='character_lora_dual', wait=True, auto_apply_variant='long').",
        }

    @server.tool(annotations=write)
    async def start_caption_job(
        dataset: str,
        preset: str = "character_lora_dual",
        trigger: str | None = None,
        limit: int = 0,
        wait: bool = True,
        auto_apply_variant: Literal["none", "long", "short", "taggy"] = "none",
        ctx: Context | None = None,
    ) -> Json:
        """Start a batch caption job. Trigger defaults to the dataset name (pass '' to disable). Streams Gateway SSE progress when wait=True."""
        if not 0 <= limit <= 10000:
            raise ToolError("limit must be 0..10000")
        try:
            rel_folder = normalize_dataset_input(_datasets_root(), dataset)
        except DatasetDomainError as exc:
            raise ToolError(str(exc)) from None

        started = await api.request(
            "v1/captioning/jobs",
            {
                "folder": rel_folder,
                "preset": preset,
                "trigger": None if trigger is None else trigger.strip(),
                "limit": limit,
            },
        )
        latest: dict[str, Any] = dict(started) if isinstance(started, dict) else {}
        job_id = str(latest.get("id") or "")

        if wait and job_id and latest.get("status") not in _TERMINAL_STATES:
            async for snap in api.stream_sse(f"v1/captioning/jobs/{job_id}/events"):
                latest = snap
                done = int(snap.get("generated") or 0) + int(snap.get("failed") or 0)
                total = int(snap.get("total") or 0)
                stage = str(snap.get("stage") or snap.get("status") or "running")
                await safe_report_progress(
                    ctx,
                    float(done),
                    float(total) if total > 0 else None,
                    f"{stage}: {done}/{total}",
                )
                if snap.get("status") in _TERMINAL_STATES:
                    break

        applied_info: dict[str, Any] | None = None
        if (
            latest.get("status") == "complete"
            and auto_apply_variant != "none"
            and job_id
        ):
            apply_res = await api.request(
                f"v1/captioning/jobs/{job_id}/apply", {"variant": auto_apply_variant}
            )
            applied_info = {
                "variant": auto_apply_variant,
                **(apply_res if isinstance(apply_res, dict) else {"result": apply_res}),
            }
            latest["applied"] = applied_info

        latest["next_action"] = _caption_next_action(
            latest, applied=applied_info is not None
        )
        return latest

    @server.tool(annotations=read)
    async def get_caption_job(
        job_id: str,
        wait_seconds: int = 0,
        ctx: Context | None = None,
    ) -> Json:
        """Read caption job status and 12-row preview. Pass wait_seconds (0..30) to stream SSE updates without polling."""
        if not 0 <= wait_seconds <= 30:
            raise ToolError("wait_seconds must be 0..30")
        valid_id = _validate_job_id(job_id)
        if wait_seconds == 0:
            raw = await api.request(f"v1/captioning/jobs/{valid_id}")
            out: dict[str, Any] = dict(raw) if isinstance(raw, dict) else {}
            out["next_action"] = _caption_next_action(out)
            return out

        latest: dict[str, Any] = {}
        try:
            async with asyncio.timeout(wait_seconds):
                async for snap in api.stream_sse(
                    f"v1/captioning/jobs/{valid_id}/events"
                ):
                    latest = snap
                    done = int(snap.get("generated") or 0) + int(
                        snap.get("failed") or 0
                    )
                    total = int(snap.get("total") or 0)
                    stage = str(snap.get("stage") or snap.get("status") or "running")
                    await safe_report_progress(
                        ctx,
                        float(done),
                        float(total) if total > 0 else None,
                        f"{stage}: {done}/{total}",
                    )
                    if snap.get("status") in _TERMINAL_STATES:
                        break
        except TimeoutError:
            if not latest:
                raw = await api.request(f"v1/captioning/jobs/{valid_id}")
                latest = dict(raw) if isinstance(raw, dict) else {}
        latest["next_action"] = _caption_next_action(latest)
        return latest

    @server.tool(annotations=read)
    async def get_latest_caption_job(dataset: str) -> Json:
        """Return the most recent caption job for a dataset folder, if any."""
        try:
            rel_folder = normalize_dataset_input(_datasets_root(), dataset)
        except DatasetDomainError as exc:
            raise ToolError(str(exc)) from None
        raw = await api.request("v1/captioning/jobs/latest", folder=rel_folder)
        job = raw.get("job") if isinstance(raw, dict) else None
        if not isinstance(job, dict):
            return {
                "job": None,
                "dataset": rel_folder,
                "next_action": f"No caption job found for {rel_folder!r}. Call start_caption_job(dataset={rel_folder!r}, wait=True).",
            }
        return {"job": job, "next_action": _caption_next_action(job)}

    @server.tool(annotations=write)
    async def cancel_caption_job(job_id: str) -> Json:
        """Cancel an active batch caption job."""
        valid_id = _validate_job_id(job_id)
        return await api.request(f"v1/captioning/jobs/{valid_id}/cancel", {})

    @server.tool(annotations=write)
    async def apply_caption_job(
        job_id: str,
        variant: Literal["long", "short", "taggy"] = "long",
    ) -> Json:
        """Publish a completed caption job variant to .txt sidecars (no-clobber: never overwrites existing files)."""
        valid_id = _validate_job_id(job_id)
        res = await api.request(
            f"v1/captioning/jobs/{valid_id}/apply", {"variant": variant}
        )
        out: dict[str, Any] = dict(res) if isinstance(res, dict) else {"result": res}
        out["job_id"] = valid_id
        out["variant"] = variant
        out["next_action"] = (
            "Call audit_dataset_shot_balance(dataset=...) to review framing and angle coverage."
        )
        return out

    @server.tool(annotations=read)
    async def get_caption_daemon_status() -> Json:
        """Check configured llama.rs daemon runtime capacity, loaded workers, and registered profiles."""
        caption_url = load_backend_config().captioning.caption_url.strip()
        if not caption_url:
            return {"configured": False, "reason": "FIZGIG_CAPTION_URL is not set"}
        try:
            async with httpx.AsyncClient(
                base_url=caption_url.rstrip("/"),
                timeout=httpx.Timeout(10.0, connect=3.0),
                trust_env=False,
            ) as client:
                runtime = await fetch_daemon_runtime(client)
                profiles = await fetch_daemon_profiles(client)
                raw_rt = await client.get("/api/runtime")
                workers = (
                    raw_rt.json().get("workers", [])
                    if raw_rt.is_success and isinstance(raw_rt.json(), dict)
                    else []
                )
        except (httpx.HTTPError, RuntimeError, ValueError, TypeError) as exc:
            return {"configured": True, "available": False, "error": str(exc)}
        return {
            "configured": True,
            "available": True,
            "state": runtime.state if runtime else "unknown",
            "max_loaded_models": runtime.max_loaded_models if runtime else 1,
            "active_requests": runtime.active_requests if runtime else 0,
            "queued": runtime.queued if runtime else 0,
            "workers": workers,
            "profiles": (
                [
                    {"id": p.id, "capabilities": list(p.capabilities)}
                    for p in profiles.values()
                ]
                if profiles is not None
                else []
            ),
        }

    @server.tool(annotations=write)
    async def yield_caption_daemon_vram(
        device: str = "",
        all_profiles: bool = True,
        wait_ms: int = 15000,
    ) -> Json:
        """Cooperatively drain and unload llama.rs workers to free VRAM for training or external jobs."""
        if not 0 <= wait_ms <= 60000:
            raise ToolError("wait_ms must be 0..60000")
        caption_url = load_backend_config().captioning.caption_url.strip()
        if not caption_url:
            return {"configured": False, "unloaded": []}
        target_dev = device.strip() or None
        use_all = all_profiles if target_dev is None else False
        try:
            async with httpx.AsyncClient(
                base_url=caption_url.rstrip("/"),
                timeout=httpx.Timeout(max(20.0, wait_ms / 1000.0 + 5.0), connect=3.0),
                trust_env=False,
            ) as client:
                with contextlib.suppress(ValueError):
                    return await yield_daemon_vram(
                        client,
                        device=target_dev,
                        all_profiles=use_all,
                        wait_ms=wait_ms,
                    )
        except (httpx.HTTPError, RuntimeError) as exc:
            raise ToolError(str(exc)) from None
        return {"state": "unknown", "unloaded": []}
