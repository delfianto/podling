"""Workflow prompts guiding local and cloud LLM agents across Podling tools."""

from __future__ import annotations

from mcp.server import MCPServer


def register_all_prompts(server: MCPServer) -> None:
    """Register compact end-to-end playbooks so small models follow safe tool order."""

    @server.prompt(
        name="character_lora_end_to_end",
        description="Full 5-step playbook: Image Prep -> Batch Caption -> Audit -> Build Config -> Start/Queue.",
    )
    def character_lora_end_to_end(
        dataset: str, family: str = "krea2", trigger: str = ""
    ) -> str:
        trig_hint = f" (trigger: {trigger!r})" if trigger else ""
        return (
            f"Run the safe Character-LoRA workflow for dataset {dataset!r} on family {family!r}{trig_hint}:\n"
            f"1. Call preview_dataset_prep(dataset={dataset!r}) to confirm image count and face-crop plan. "
            "If you want to verify detection, call test_face_detection on 1-2 photos first (returns geometry only, no base64). "
            f"Then call start_dataset_prep(dataset={dataset!r}, wait=True) — keep replace_originals=False so originals/ stays intact.\n"
            f"2. Call list_caption_presets(), then start_caption_job(dataset={dataset!r}, preset='character_lora_dual', "
            f"trigger={trigger!r}, wait=True, auto_apply_variant='long'). It streams live SSE progress with zero polling; "
            "use 'character_lora_anime' for 2D/anime datasets.\n"
            f"3. Call audit_dataset_shot_balance(dataset={dataset!r}) to verify close-up ratio (20-45%) and angle diversity.\n"
            f"4. Call list_training_presets(family={family!r}) and build_training_config(family={family!r}, dataset={dataset!r}). "
            "Pass the returned values to prepare_training(...) to inspect any problems or warnings.\n"
            "5. Only with explicit user authorization, call start_training(..., confirm_warnings=True if warnings were reviewed) "
            "or queue_training(...). Podling cooperatively yields llama.rs VRAM on the training GPU before dispatch."
        )

    @server.prompt(
        name="caption_and_audit_dataset",
        description="Caption a dataset via SSE batch jobs (or CPU ONNX tags) and audit shot/angle balance.",
    )
    def caption_and_audit_dataset(dataset: str, style: str = "photoreal") -> str:
        preset = (
            "character_lora_anime"
            if style.strip().lower() in {"anime", "2d", "illustration"}
            else "character_lora_dual"
        )
        return (
            f"Caption and audit dataset {dataset!r} ({style}):\n"
            "1. Call list_caption_presets() and get_dataset_info(dataset=...).\n"
            f"2. Call start_caption_job(dataset={dataset!r}, preset={preset!r}, wait=True, auto_apply_variant='long'). "
            "If you leave auto_apply_variant='none', remember to call apply_caption_job(job_id=..., variant='long') afterward.\n"
            f"3. Call audit_dataset_shot_balance(dataset={dataset!r}). If any framing/angle bucket looks weak or noisy, inspect samples "
            "via list_captions(dataset=..., bucket=..., limit=25) and edit single captions with set_caption or batch edits with "
            "bulk_affix_captions / bulk_replace_captions (always preview with dry_run=True first)."
        )

    @server.prompt(
        name="inspect_and_tune_lora_blocks",
        description="Inspect a finished LoRA run checkpoint metadata and export a block-weighted variant.",
    )
    def inspect_and_tune_lora_blocks(run_id: str, goal: str = "identity") -> str:
        return (
            f"Inspect and tune LoRA run {run_id!r} for goal {goal!r}:\n"
            f"1. Call get_run_files(run_id={run_id!r}) to locate the .safetensors checkpoint path.\n"
            "2. Call inspect_checkpoint_metadata(path=...) to check training metadata.\n"
            "3. Call get_lora_block_layout(path=...) to inspect block categories and preset curves.\n"
            f"4. Call save_block_weighted_lora(source_path=..., preset_curve={goal!r}, overwrite=False) to export *_eq.safetensors safely."
        )
