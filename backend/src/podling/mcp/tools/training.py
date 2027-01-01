"""Training, preset hydration, preflight, GPU selection, and shared queue MCP tools (19)."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal

from mcp.server import MCPServer
from mcp.server.mcpserver import Context
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from podling.core.settings import derive_trigger, load_backend_config
from podling.domains.datasets.models import DatasetDomainError
from podling.domains.datasets.paths import container_dataset_path
from podling.domains.training.models import TrainingDomainError
from podling.domains.training.presets import (
    extract_builtin_presets,
    extract_family_defaults,
    suggest_lora_name,
)
from podling.domains.training.recommendations import TrainingGoal
from podling.domains.training.recommendations import (
    recommend_training_params as compute_training_recommendations,
)
from podling.domains.training.sample_prompts import SubjectType, build_sample_prompts
from podling.domains.training.validation import (
    extract_family_allowed_keys,
    validate_family_field_allowlist,
)
from podling.integrations.fizgig.schemas import Json

from ..api_bridge import McpApiBridge
from ..elicitation import try_elicit_confirmation


def _datasets_root() -> Path:
    return Path(load_backend_config().paths.datasets_root)


def _normalize_folder_for_training(image_folder: str) -> str:
    try:
        return container_dataset_path(_datasets_root(), image_folder)
    except DatasetDomainError as exc:
        raise ToolError(str(exc)) from None


def register_training_tools(
    server: MCPServer,
    api: McpApiBridge,
    read: ToolAnnotations,
    write: ToolAnnotations,
) -> None:
    @server.tool(annotations=read)
    async def list_queue() -> Json:
        """Read pending jobs and whether the shared queue is held."""
        return await api.list_queue()

    @server.tool(annotations=read)
    async def get_queue_item(item_id: str) -> Json:
        """Read full family/form values of one returned queue ID."""
        return await api.request("queue/item", id=item_id)

    @server.tool(annotations=read)
    async def list_families() -> Json:
        """List supported training families. Use get_family for form fields and presets."""
        data = await api.request("schema")
        return {
            "families": [
                {k: f.get(k) for k in ("key", "display_name", "media", "experimental")}
                for f in data["families"]
            ]
        }

    @server.tool(annotations=read)
    async def get_family(family: str) -> Json:
        """Read the complete upstream form, presets and model requirements for one family."""
        data = await api.request("schema")
        for desc in data["families"]:
            if desc["key"] == family:
                return desc
        raise ToolError("Unknown family")

    @server.tool(annotations=read)
    async def prepare_training(family: str, values: Json, image_folder: str) -> Json:
        """Validate a complete family form and dataset through the UI planner. Never queues/starts. Read get_family first; retain returned warnings."""
        return await api.plan(family, values, image_folder)

    @server.tool(annotations=write)
    async def start_training(
        family: str,
        values: Json,
        image_folder: str,
        confirm_warnings: bool = False,
        ctx: Context | None = None,
    ) -> Json:
        """START training now. Requires explicit user authorization. Supports confirm_warnings or two-way MCP elicitation for advisory warnings. Yields llama.rs VRAM before dispatch."""
        folder = _normalize_folder_for_training(image_folder)

        async def _confirm(warnings: tuple[str, ...]) -> bool:
            summary = "; ".join(warnings)
            return await try_elicit_confirmation(
                ctx,
                f"Training plan has warnings: {summary}. Approve starting {family!r} on {folder!r}?",
            )

        res = await api.start_training(
            family,
            values,
            folder,
            confirm_warnings=confirm_warnings,
            confirm_warnings_fn=_confirm if not confirm_warnings else None,
        )
        if (
            isinstance(res, dict)
            and res.get("submitted") is False
            and not res.get("problems")
            and res.get("warnings")
        ):
            return {
                **res,
                "next_action": "Review the returned warnings and re-call start_training with confirm_warnings=True to proceed.",
            }
        return res

    @server.tool(annotations=write)
    async def queue_training(
        family: str,
        values: Json,
        image_folder: str,
        allow_dispatch: bool = False,
        confirm_warnings: bool = False,
        ctx: Context | None = None,
    ) -> Json:
        """Add a checked run to the shared queue. If unheld, allow_dispatch=True is required. Supports confirm_warnings or two-way MCP elicitation for advisory warnings."""
        folder = _normalize_folder_for_training(image_folder)

        async def _confirm(warnings: tuple[str, ...]) -> bool:
            summary = "; ".join(warnings)
            return await try_elicit_confirmation(
                ctx,
                f"Queued training plan has warnings: {summary}. Approve queueing {family!r}?",
            )

        res = await api.queue_training(
            family,
            values,
            folder,
            allow_dispatch=allow_dispatch,
            confirm_warnings=confirm_warnings,
            confirm_warnings_fn=_confirm if not confirm_warnings else None,
        )
        if (
            isinstance(res, dict)
            and res.get("submitted") is False
            and not res.get("problems")
            and res.get("warnings")
        ):
            return {
                **res,
                "next_action": "Review the returned warnings and re-call queue_training with confirm_warnings=True to proceed.",
            }
        return res

    @server.tool(annotations=write)
    async def start_queue() -> Json:
        """Release the shared queue: ALL pending jobs may train. Requires explicit execution authorization."""
        async with api.mutation_lock:
            return await api.request("queue/start", {})

    @server.tool(annotations=write)
    async def hold_queue() -> Json:
        """Hold pending dispatch. Does not stop the current run; an empty queue cannot stay held."""
        return await api.request("queue/hold", {})

    @server.tool(annotations=write)
    async def pause_training() -> Json:
        """Request a clean pause at the current run's epoch boundary. Does not instantly stop it."""
        return await api.request("pause", {})

    @server.tool(annotations=write)
    async def resume_training() -> Json:
        """RESUME the current paused run using its saved UI state; may consume GPU immediately."""
        return await api.request("resume", {})

    @server.tool(annotations=write)
    async def stop_training() -> Json:
        """STOP the active run through the UI. Unsaved progress may be lost; read status first."""
        return await api.request("stop", {})

    @server.tool(annotations=read)
    async def list_training_presets(family: str) -> Json:
        """List built-in and saved user training presets for one family without dumping the full UI form."""
        schema = await api.request("schema")
        try:
            builtin = extract_builtin_presets(schema, family)
        except TrainingDomainError as exc:
            raise ToolError(str(exc)) from None
        user_data = await api.request("presets", family=family)
        user_presets = user_data.get("user", []) if isinstance(user_data, dict) else []
        return {
            "family": family,
            "builtin": builtin,
            "user": user_presets,
            "next_action": f"Call build_training_config(family={family!r}, dataset=..., preset=...) to hydrate ready-to-submit values.",
        }

    @server.tool(annotations=read)
    async def recommend_training_params(
        family: str,
        dataset: str = "",
        image_count: int = 0,
        face_crop_count: int = 0,
        goal: TrainingGoal = "character",
        subject_type: SubjectType = "female",
        trigger: str = "",
        batch_size: int = 1,
        gradient_accumulation: int = 1,
        prefer_high_res: bool = False,
    ) -> Json:
        """Compute deterministic LoRA hyperparameters and unified checkpoint sample prompts for a dataset and family."""
        count = image_count
        crops = face_crop_count
        cleaned_dataset = dataset.strip()
        if cleaned_dataset:
            root = _datasets_root()
            target = root / cleaned_dataset
            if target.is_dir():
                images = [
                    p
                    for p in target.iterdir()
                    if p.is_file()
                    and p.suffix.lower() in {".png", ".jpg", ".jpeg", ".webp"}
                ]
                if count <= 0:
                    count = len(images)
                if crops <= 0:
                    crops = sum(
                        1 for p in images if p.name.lower().startswith("facecrop_")
                    )
        try:
            rec = compute_training_recommendations(
                family=family,
                image_count=count,
                goal=goal,
                face_crop_count=crops,
                batch_size=batch_size,
                gradient_accumulation=gradient_accumulation,
                prefer_high_res=prefer_high_res,
            )
        except ValueError as exc:
            raise ToolError(str(exc)) from None
        effective_trigger = trigger.strip() or (
            derive_trigger(Path(cleaned_dataset).name) if cleaned_dataset else ""
        )
        prompts = build_sample_prompts(
            family, effective_trigger, subject_type=subject_type
        )
        return {
            **rec,
            "subject_type": subject_type,
            "trigger": effective_trigger,
            "sample_prompts": prompts,
            "next_action": (
                f"Call build_training_config(family={family!r}, dataset={dataset!r}, "
                f"overrides={rec['overrides']!r}) to hydrate ready-to-submit values."
            ),
        }

    @server.tool(annotations=read)
    async def build_training_config(
        family: str,
        dataset: str,
        lora_name: str = "",
        preset: str = "",
        overrides: Json | None = None,
    ) -> Json:
        """Hydrate schema defaults + preset + overrides into validated values ready for prepare_training."""
        folder = _normalize_folder_for_training(dataset)
        schema = await api.request("schema")
        try:
            defaults = extract_family_defaults(schema, family)
            builtin = extract_builtin_presets(schema, family)
            allowed = extract_family_allowed_keys(schema, family)
        except TrainingDomainError as exc:
            raise ToolError(str(exc)) from None

        merged: dict[str, Any] = dict(defaults)
        preset_applied = ""
        chosen_preset = preset.strip() or (builtin[0]["name"] if builtin else "")
        if chosen_preset:
            preset_res = await api.request(
                "preset",
                {"family": family, "name": chosen_preset, "values": defaults},
            )
            if isinstance(preset_res, dict) and isinstance(
                preset_res.get("values"), dict
            ):
                for key, val in preset_res["values"].items():
                    if not str(key).startswith("__") and (
                        not allowed or key in allowed
                    ):
                        merged[key] = val
                preset_applied = chosen_preset

        modified: list[str] = []
        if overrides:
            for key, val in overrides.items():
                merged[key] = val
                modified.append(key)

        desired_name = lora_name.strip()
        if desired_name:
            merged["LORA_NAME"] = desired_name
            if "LORA_NAME" not in modified:
                modified.append("LORA_NAME")
        elif not str(merged.get("LORA_NAME") or "").strip() or str(
            merged.get("LORA_NAME")
        ).startswith("my_lora_"):
            merged["LORA_NAME"] = suggest_lora_name(dataset, family)

        try:
            validate_family_field_allowlist(merged, allowed)
        except TrainingDomainError as exc:
            raise ToolError(str(exc)) from None

        return {
            "family": family,
            "image_folder": folder,
            "preset_applied": preset_applied,
            "values": merged,
            "modified_keys": modified,
            "next_action": f"Call prepare_training(family={family!r}, values=..., image_folder={folder!r}) to validate before dispatch.",
        }

    @server.tool(annotations=write)
    async def remove_queue_item(item_id: str) -> Json:
        """Remove one pending item from the shared training queue."""
        if not item_id.strip():
            raise ToolError("item_id must not be empty")
        return await api.request("queue/remove", {"id": item_id.strip()})

    @server.tool(annotations=write)
    async def move_queue_item(item_id: str, direction: Literal["up", "down"]) -> Json:
        """Move a pending training queue item up or down."""
        if not item_id.strip():
            raise ToolError("item_id must not be empty")
        return await api.request(
            "queue/move", {"id": item_id.strip(), "dir": direction}
        )

    @server.tool(annotations=write)
    async def trigger_run_action(kind: Literal["sample", "save"]) -> Json:
        """Request an immediate sample preview or checkpoint save during the active run."""
        return await api.request("run/now", {"kind": kind})

    @server.tool(annotations=write)
    async def set_sample_override(prompt: str = "", enabled: bool = True) -> Json:
        """Toggle or update the live mid-run sample prompt override."""
        return await api.request(
            "run/sample_override", {"on": enabled, "prompt": prompt}
        )

    @server.tool(annotations=write)
    async def set_active_gpu(cuda_device: int) -> Json:
        """Set Fizgig's active training GPU index (cuda_device in prefs.json)."""
        if not 0 <= cuda_device <= 15:
            raise ToolError("cuda_device must be 0..15")
        return await api.request(
            "prefs", {"changes": {"cuda_device": str(cuda_device)}}
        )
