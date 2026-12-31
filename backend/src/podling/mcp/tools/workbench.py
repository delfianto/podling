"""Metadata inspection and Block Studio LoRA weighting MCP tools (3)."""

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Literal

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations

from podling.integrations.fizgig.schemas import Json

from ..api_bridge import McpApiBridge


def _output_root() -> Path:
    return Path(
        os.environ.get("FIZGIG_OUTPUT_ROOT", "/workspace/output_loras")
    ).resolve()


def _models_root() -> Path:
    return Path(os.environ.get("FIZGIG_MODELS_ROOT", "/models")).resolve()


def _confine_safetensors(raw_path: str, roots: tuple[Path, ...]) -> Path:
    cleaned = raw_path.strip()
    if not cleaned:
        raise ToolError("Checkpoint path must not be empty")
    candidate = Path(cleaned)
    if ".." in candidate.parts:
        raise ToolError("Path traversal is not allowed")
    resolved = candidate.resolve()
    if resolved.suffix.lower() != ".safetensors":
        raise ToolError("Path must point to a .safetensors file")
    if not any(resolved.is_relative_to(root) for root in roots):
        raise ToolError("Checkpoint path is outside the allowed output/models roots")
    return resolved


def _apply_preset_curve(
    layout: dict[str, Any],
    preset: Literal["custom", "identity", "style", "balanced"],
    custom_weights: dict[str, float] | None,
) -> dict[str, float]:
    blocks_raw = layout.get("blocks")
    categories_raw = layout.get("categories") or layout.get("groups") or []
    weights: dict[str, float] = {}
    block_ids: list[str] = []
    if isinstance(blocks_raw, list):
        for blk in blocks_raw:
            if isinstance(blk, dict) and isinstance(blk.get("id"), str):
                bid = blk["id"]
                block_ids.append(bid)
                weights[bid] = 1.0
    elif isinstance(blocks_raw, dict):
        for bid in blocks_raw:
            if isinstance(bid, str):
                block_ids.append(bid)
                weights[bid] = 1.0

    if preset == "custom":
        if not custom_weights:
            raise ToolError("block_weights is required when preset_curve='custom'")
        for bid, val in custom_weights.items():
            if bid not in weights and weights:
                raise ToolError(f"Unknown block ID: {bid}")
            weights[bid] = round(max(0.0, min(2.0, float(val))), 2)
        return weights

    if preset == "balanced":
        return weights

    if isinstance(categories_raw, list):
        for cat in categories_raw:
            if not isinstance(cat, dict):
                continue
            cname = str(cat.get("name") or cat.get("label") or "").lower()
            raw_ids = cat.get("blockIds") or cat.get("blocks") or cat.get("ids") or []
            if not isinstance(raw_ids, list):
                continue
            if preset == "identity":
                if "identity" in cname or "core" in cname:
                    val = 1.25
                elif "id" in cname:
                    val = 1.1
                elif "comp" in cname or "style" in cname:
                    val = 0.55
                else:
                    val = 0.85
            else:
                if "comp" in cname or ("style" in cname and "id" not in cname):
                    val = 1.3
                elif "detail" in cname or "surface" in cname:
                    val = 1.25
                elif "identity" in cname:
                    val = 0.45
                else:
                    val = 0.8
            for item in raw_ids:
                if isinstance(item, str) and item in weights:
                    weights[item] = val
    return weights


def register_workbench_tools(
    server: MCPServer,
    api: McpApiBridge,
    read: ToolAnnotations,
    write: ToolAnnotations,
) -> None:
    @server.tool(annotations=read)
    async def inspect_checkpoint_metadata(path: str) -> Json:
        """Read safetensors header metadata for a checkpoint under output/models roots (read-only)."""
        target = _confine_safetensors(path, (_output_root(), _models_root()))
        return await api.request("metadata", path=str(target))

    @server.tool(annotations=read)
    async def get_lora_block_layout(path: str = "", family: str = "") -> Json:
        """Inspect LoRA block categories and IDs by detecting family from checkpoint or using family key."""
        chosen_family = family.strip()
        detected_name = ""
        if path.strip():
            target = _confine_safetensors(path, (_output_root(), _models_root()))
            info = await api.request("studio/lorafamily", path=str(target))
            if isinstance(info, dict) and info.get("key") and not chosen_family:
                chosen_family = str(info["key"])
                detected_name = str(info.get("name") or chosen_family)
        if not chosen_family:
            raise ToolError("Provide either a checkpoint path or a family key")
        layout = await api.request("studio/layout", family=chosen_family)
        return {
            "family": chosen_family,
            "name": detected_name
            or (str(layout.get("name") or "") if isinstance(layout, dict) else ""),
            "layout": layout,
            "preset_curves": ["balanced", "identity", "style", "custom"],
            "next_action": "Call save_block_weighted_lora(source_path=..., preset_curve='identity') to export *_eq.safetensors.",
        }

    @server.tool(annotations=write)
    async def save_block_weighted_lora(
        source_path: str,
        output_path: str = "",
        family: str = "",
        preset_curve: Literal["custom", "identity", "style", "balanced"] = "identity",
        block_weights: dict[str, float] | None = None,
        overwrite: bool = False,
    ) -> Json:
        """Export a block-weighted LoRA .safetensors variant under FIZGIG_OUTPUT_ROOT."""
        out_root = _output_root()
        src = _confine_safetensors(source_path, (out_root,))
        raw_out = output_path.strip() or str(
            src.with_name(src.stem + "_eq" + src.suffix)
        )
        dst = _confine_safetensors(raw_out, (out_root,))
        chosen_family = family.strip()
        if not chosen_family:
            info = await api.request("studio/lorafamily", path=str(src))
            if isinstance(info, dict) and info.get("key"):
                chosen_family = str(info["key"])
        if not chosen_family:
            raise ToolError("Could not detect LoRA family; pass family explicitly")
        layout = await api.request("studio/layout", family=chosen_family)
        if not isinstance(layout, dict):
            raise ToolError("Invalid block layout returned by Fizgig")
        weights_map = _apply_preset_curve(layout, preset_curve, block_weights)
        res = await api.request(
            "studio/save",
            {
                "out": str(dst),
                "overwrite": overwrite,
                "include_donor": False,
                "state": {
                    "primary": str(src),
                    "family": chosen_family,
                    "blocks": weights_map,
                },
            },
        )
        if isinstance(res, dict) and res.get("exists") and not overwrite:
            return {
                "ok": False,
                "exists": True,
                "output_path": str(dst),
                "next_action": "Output already exists; choose a new output_path or re-call with overwrite=True.",
            }
        return {
            "ok": True,
            "source_path": str(src),
            "output_path": str(dst),
            "family": chosen_family,
            "preset_curve": preset_curve,
            "block_count": len(weights_map),
            "result": res,
        }
