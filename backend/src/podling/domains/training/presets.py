"""Training schema default extraction, built-in preset lookup, and LoRA naming."""

from __future__ import annotations

import re
from typing import Any

from .models import TrainingValidationError

SUPPRESSED_SCHEMA_KEYS: frozenset[str] = frozenset(
    {
        "__SAMPLE_LIVE",
        "_when_read",
        "_overtrain_tip",
        "_slider_help_pairs",
        "_slider_help_prompts",
        "_ft_to_lora",
        "_subjects_intro",
        "TURBO_MISSING",
    }
)


def _find_family(schema: dict[str, Any], family: str) -> dict[str, Any]:
    families = schema.get("families")
    if not isinstance(families, list):
        raise TrainingValidationError("Schema response is missing families")
    for entry in families:
        if isinstance(entry, dict) and entry.get("key") == family:
            return entry
    raise TrainingValidationError(f"Unknown family: {family}")


def extract_family_defaults(schema: dict[str, Any], family: str) -> dict[str, Any]:
    """Build default form values for a family, matching the WebUI schema store."""
    fam = _find_family(schema, family)
    defaults: dict[str, Any] = {}
    form = fam.get("form")
    sections = form.get("sections") if isinstance(form, dict) else None
    if not isinstance(sections, list):
        return defaults
    for section in sections:
        if not isinstance(section, dict):
            continue
        rows = section.get("rows")
        if not isinstance(rows, list):
            continue
        for row in rows:
            if not isinstance(row, dict):
                continue
            key = row.get("key")
            if (
                isinstance(key, str)
                and key
                and key not in SUPPRESSED_SCHEMA_KEYS
                and "default" in row
                and row["default"] is not None
            ):
                defaults[key] = row["default"]
            parts = row.get("parts")
            if isinstance(parts, list):
                for part in parts:
                    if not isinstance(part, dict):
                        continue
                    pkey = part.get("key")
                    if (
                        isinstance(pkey, str)
                        and pkey
                        and "default" in part
                        and part["default"] is not None
                    ):
                        defaults[pkey] = part["default"]
    return defaults


def extract_builtin_presets(
    schema: dict[str, Any], family: str
) -> list[dict[str, Any]]:
    """Return built-in preset descriptors for one training family."""
    fam = _find_family(schema, family)
    form = fam.get("form")
    raw = form.get("presets") if isinstance(form, dict) else None
    if not isinstance(raw, list) or not raw:
        raw = fam.get("presets")
    if not isinstance(raw, list):
        return []
    presets: list[dict[str, Any]] = []
    for item in raw:
        if isinstance(item, dict) and isinstance(item.get("name"), str):
            presets.append(
                {
                    "name": item["name"],
                    "description": item.get("description") or item.get("label") or "",
                }
            )
        elif isinstance(item, str):
            presets.append({"name": item, "description": ""})
    return presets


def suggest_lora_name(dataset_name: str, family: str) -> str:
    """Derive a clean training-safe LoRA identifier matching the Composer UI."""
    leaf = dataset_name.rstrip("/").rsplit("/", 1)[-1] or "dataset"
    clean = re.sub(r"[^a-z0-9_-]", "_", leaf.lower()).strip("_") or "dataset"
    fam = re.sub(r"[^a-z0-9_-]", "_", family.lower()).strip("_") or "lora"
    return f"{fam}_{clean}_v1"[:128]
