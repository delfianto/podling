"""Dataset Image Prep MCP tools (6): options, preview, face settings, test, run, status."""

from __future__ import annotations

import asyncio
import time
from pathlib import Path
from typing import Any, Literal

from mcp.server import MCPServer
from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from podling.core.settings import load_backend_config
from podling.domains.datasets.models import DatasetDomainError
from podling.domains.datasets.paths import (
    container_dataset_path,
    resolve_training_image,
)
from podling.integrations.fizgig.schemas import Json

from ..api_bridge import McpApiBridge
from ..elicitation import safe_report_progress, try_elicit_confirmation

MAX_PREP_LOG_LINES = 80
MAX_PREP_WAIT_SECONDS = 1800


def _datasets_root() -> Path:
    return Path(load_backend_config().paths.datasets_root)


def _append_log_lines(existing: list[str], chunk: Any) -> list[str]:
    if not isinstance(chunk, str) or not chunk:
        return existing
    incoming = [line for line in chunk.splitlines() if line]
    if not incoming:
        return existing
    merged = existing + incoming
    return merged[-MAX_PREP_LOG_LINES:]


def _is_prep_running(status: dict[str, Any]) -> bool:
    return status.get("running") is True or status.get("state") == "running"


def _prep_next_action(status: dict[str, Any], dataset: str = "") -> str:
    if _is_prep_running(status):
        return "Image prep is running. Call get_prep_status(wait_seconds=20) to wait for updates."
    if status.get("error") or status.get("state") == "error":
        return "Image prep failed; inspect log_lines and fix the reported issue before retrying."
    if dataset:
        return f"Image prep finished. Call start_caption_job(dataset={dataset!r}, preset='character_lora_dual', wait=True) next."
    return "Image prep is idle. Call preview_dataset_prep(dataset=...) to review a plan before running."


def register_prep_tools(
    server: MCPServer,
    api: McpApiBridge,
    read: ToolAnnotations,
    write: ToolAnnotations,
) -> None:
    @server.tool(annotations=read)
    async def get_prep_options() -> Json:
        """Read Image Prep modes, target megapixels, face targets, and active face detector settings."""
        return await api.request("prep/options")

    @server.tool(annotations=read)
    async def preview_dataset_prep(
        dataset: str,
        mode: str = "Auto Prep (Face Crops)",
        megapixels: float = 1.0,
        replace_originals: bool = False,
        crops_only: bool = False,
    ) -> Json:
        """Dry-run Image Prep plan showing exact resize/face-crop math without touching disk."""
        if not 0.1 <= megapixels <= 8.0:
            raise ToolError("megapixels must be between 0.1 and 8.0")
        try:
            folder = container_dataset_path(_datasets_root(), dataset)
        except DatasetDomainError as exc:
            raise ToolError(str(exc)) from None
        summary = await api.request(
            "prep/summary",
            folder=folder,
            mode=mode,
            mp=str(megapixels),
            replace=1 if replace_originals else 0,
            crops_only=1 if crops_only else 0,
        )
        out: dict[str, Any] = (
            dict(summary) if isinstance(summary, dict) else {"summary": summary}
        )
        out["dataset"] = dataset
        out["folder"] = folder
        out["next_action"] = (
            f"Call test_face_detection(dataset={dataset!r}, image=...) on 1-2 photos, "
            f"or start_dataset_prep(dataset={dataset!r}, mode={mode!r}, wait=True)."
        )
        return out

    @server.tool(annotations=write)
    async def configure_face_detector(
        detector: Literal["insightface", "yolo", "auto"] | None = None,
        identity: Literal["adaface", "dinov2", "auto"] | None = None,
        yolo_model: str | None = None,
    ) -> Json:
        """Configure Fizgig face detection and identity matching backend (auto-pairs YOLO->DINOv2 and Auto->Auto)."""
        payload: dict[str, Any] = {}
        notice = ""
        if detector is not None:
            payload["detector"] = detector
        if identity is not None:
            payload["identity"] = identity
        if yolo_model is not None:
            payload["yolo_model"] = yolo_model.strip()
        if not payload:
            raise ToolError("Provide at least one of detector, identity, or yolo_model")

        if detector and detector != "insightface" and identity is None:
            opts = await api.request("prep/options")
            current = opts.get("face_settings") if isinstance(opts, dict) else None
            if isinstance(current, dict) and current.get("identity") == "adaface":
                next_identity = "dinov2" if detector == "yolo" else "auto"
                payload["identity"] = next_identity
                notice = (
                    "Identity match switched to DINOv2 (anime/drawn) to pair with YOLO."
                    if next_identity == "dinov2"
                    else "Identity match switched to Auto to pair with combined detectors."
                )

        updated = await api.request("prep/face_settings", payload)
        out: dict[str, Any] = (
            dict(updated) if isinstance(updated, dict) else {"result": updated}
        )
        if notice:
            out["notice"] = notice
        return out

    @server.tool(annotations=read)
    async def test_face_detection(
        dataset: str,
        image: str,
        face_target: str = "Largest Face",
    ) -> Json:
        """Dry-run face detection on one photo (writes nothing; strips base64 image to protect context window)."""
        try:
            image_path = resolve_training_image(_datasets_root(), dataset, image)
        except DatasetDomainError as exc:
            raise ToolError(str(exc)) from None
        raw = await api.request(
            "prep/test", {"path": str(image_path), "face": face_target}
        )
        data = raw if isinstance(raw, dict) else {}
        raw_faces = data.get("faces")
        faces_raw: list[Any] = raw_faces if isinstance(raw_faces, list) else []
        faces = [
            {
                "index": idx + 1,
                "gender": f.get("gender"),
                "area": f.get("area"),
                "selected": bool(f.get("selected")),
                "source": f.get("source"),
            }
            for idx, f in enumerate(faces_raw)
            if isinstance(f, dict)
        ]
        return {
            "dataset": dataset,
            "image": image,
            "finder": data.get("finder"),
            "face_count": len(faces),
            "has_preview_image": bool(data.get("image")),
            "faces": faces,
            "next_action": (
                "If detection looks accurate, call start_dataset_prep(dataset=..., wait=True). "
                "Otherwise switch backend with configure_face_detector(...)."
            ),
        }

    @server.tool(annotations=write)
    async def start_dataset_prep(
        dataset: str,
        mode: str = "Auto Prep (Face Crops)",
        megapixels: float = 1.0,
        face_target: str = "Largest Face",
        padding: int = 20,
        crops_only: bool = False,
        replace_originals: bool = False,
        confirm_overwrite: bool = False,
        wait: bool = True,
        ctx: Context | None = None,
    ) -> Json:
        """Run Image Prep (resize + optional face crops). Streams MCP progress when wait=True; keeps originals/ by default."""
        if not 0 <= padding <= 100:
            raise ToolError("padding must be 0..100")
        if not 0.1 <= megapixels <= 8.0:
            raise ToolError("megapixels must be between 0.1 and 8.0")
        try:
            folder = container_dataset_path(_datasets_root(), dataset)
        except DatasetDomainError as exc:
            raise ToolError(str(exc)) from None

        if replace_originals and not confirm_overwrite:
            approved = await try_elicit_confirmation(
                ctx,
                f"replace_originals=True will overwrite originals in {dataset!r} and skip the originals/ backup. Proceed?",
            )
            if not approved:
                raise ToolError(
                    "replace_originals=True skips the originals/ backup. "
                    "Set replace_originals=False or pass confirm_overwrite=True."
                )

        summary = await api.request(
            "prep/summary",
            folder=folder,
            mode=mode,
            mp=str(megapixels),
            replace=1 if replace_originals else 0,
            crops_only=1 if crops_only else 0,
        )
        count = int(summary.get("count") or 0) if isinstance(summary, dict) else 0
        if count <= 0:
            raise ToolError("No eligible images found to prepare in this dataset")

        await api.request(
            "prep/run",
            {
                "folder": folder,
                "mode": mode,
                "mp": megapixels,
                "face": face_target,
                "padding": padding,
                "replace": replace_originals,
                "crops_only": crops_only,
            },
        )
        if not wait:
            return {
                "started": True,
                "dataset": dataset,
                "folder": folder,
                "image_count": count,
                "next_action": "Call get_prep_status(wait_seconds=20) to follow completion.",
            }

        offset = 0
        log_lines: list[str] = []
        deadline = time.monotonic() + MAX_PREP_WAIT_SECONDS
        latest: dict[str, Any] = {"state": "running"}
        while time.monotonic() < deadline:
            raw_status = await api.request("prep/status", since=offset)
            latest = raw_status if isinstance(raw_status, dict) else {}
            if isinstance(latest.get("size"), int):
                if latest["size"] < offset:
                    log_lines = []
                offset = latest["size"]
            log_lines = _append_log_lines(log_lines, latest.get("log"))
            done = latest.get("done")
            total = latest.get("total")
            note = str(
                latest.get("note")
                or (log_lines[-1] if log_lines else "Preparing images...")
            )
            if (
                isinstance(done, int | float)
                and isinstance(total, int | float)
                and total > 0
            ):
                await safe_report_progress(ctx, float(done), float(total), note)
            else:
                await safe_report_progress(ctx, 0.0, None, note)
            if not _is_prep_running(latest):
                break
            await asyncio.sleep(0.5)

        return {
            "dataset": dataset,
            "folder": folder,
            "state": latest.get("state", "idle"),
            "running": _is_prep_running(latest),
            "done": latest.get("done"),
            "total": latest.get("total"),
            "error": latest.get("error"),
            "log_lines": log_lines,
            "next_action": _prep_next_action(latest, dataset),
        }

    @server.tool(annotations=read)
    async def get_prep_status(
        wait_seconds: int = 0,
        ctx: Context | None = None,
    ) -> Json:
        """Read Image Prep status and bounded log tail. Pass wait_seconds (0..30) to block with progress updates."""
        if not 0 <= wait_seconds <= 30:
            raise ToolError("wait_seconds must be 0..30")
        offset = 0
        log_lines: list[str] = []
        deadline = time.monotonic() + wait_seconds
        latest: dict[str, Any] = {}
        while True:
            raw_status = await api.request("prep/status", since=offset)
            latest = raw_status if isinstance(raw_status, dict) else {}
            if isinstance(latest.get("size"), int):
                if latest["size"] < offset:
                    log_lines = []
                offset = latest["size"]
            log_lines = _append_log_lines(log_lines, latest.get("log"))
            done = latest.get("done")
            total = latest.get("total")
            note = str(
                latest.get("note")
                or (log_lines[-1] if log_lines else "Preparing images...")
            )
            if wait_seconds > 0 and _is_prep_running(latest):
                if (
                    isinstance(done, int | float)
                    and isinstance(total, int | float)
                    and total > 0
                ):
                    await safe_report_progress(ctx, float(done), float(total), note)
                else:
                    await safe_report_progress(ctx, 0.0, None, note)
            if not _is_prep_running(latest) or time.monotonic() >= deadline:
                break
            await asyncio.sleep(0.5)
        return {
            "state": latest.get("state", "idle"),
            "running": _is_prep_running(latest),
            "folder": latest.get("folder"),
            "done": latest.get("done"),
            "total": latest.get("total"),
            "error": latest.get("error"),
            "log_lines": log_lines,
            "next_action": _prep_next_action(latest),
        }
