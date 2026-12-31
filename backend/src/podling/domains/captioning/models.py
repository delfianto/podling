"""Strict Pydantic models, errors, and configuration validation for caption jobs."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

import yaml
from pydantic import BaseModel, ConfigDict, Field

Variant = Literal["long", "short", "taggy"]
JobState = Literal["running", "complete", "failed", "cancelled", "interrupted"]


class CaptionJobError(Exception):
    def __init__(self, message: str, status: int = 400):
        super().__init__(message)
        self.status = status


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)


class Stage(StrictModel):
    model: str = Field(min_length=1)
    prompt: str = Field(min_length=1)
    max_tokens: int = Field(default=512, gt=0, le=4096)
    temperature: float = Field(default=0.0, ge=0, le=2)


class Preset(StrictModel):
    label: str
    witnesses: list[Stage] = Field(min_length=1, max_length=4)
    distill: Stage | None = None
    validate_image: Stage | None = None
    format_caption: Stage | None = None
    max_image_side: int = Field(default=1024, ge=224, le=2048)


class Settings(StrictModel):
    registry: str | None = None
    presets: dict[str, Preset] = Field(min_length=1)


class StartJob(StrictModel):
    folder: str
    preset: str
    limit: int = Field(default=12, ge=0, le=10000)
    trigger: str = Field(default="", max_length=128)


class ApplyJob(StrictModel):
    variant: Variant = "long"


def _validate_registry_profiles(settings: Settings, registry: Path) -> dict[str, Any]:
    raw = yaml.safe_load(registry.read_text())
    for preset in settings.presets.values():
        stages = [
            *preset.witnesses,
            preset.distill,
            preset.validate_image,
            preset.format_caption,
        ]
        for stage in stages:
            if stage and stage.model not in raw["profiles"]:
                raise ValueError(
                    f"profile {stage.model!r} is missing from the llama registry"
                )
    return raw


def load_caption_settings(
    config_path: Path, caption_url: str | None = None
) -> tuple[Settings, Path | None, str]:
    """Load and validate caption presets and registry/remote endpoint settings."""
    try:
        settings = Settings.model_validate(yaml.safe_load(config_path.read_text()))
        if caption_url:
            parsed = urlsplit(caption_url)
            if parsed.scheme not in {"http", "https"} or not parsed.hostname:
                raise ValueError(
                    "FIZGIG_CAPTION_URL must be an http(s) URL with a hostname"
                )
            if settings.registry:
                registry = (config_path.parent / settings.registry).resolve()
                if registry.is_file():
                    _validate_registry_profiles(settings, registry)
            return settings, None, caption_url

        if not settings.registry:
            raise ValueError(
                "registry is required unless FIZGIG_CAPTION_URL is configured"
            )
        registry = (config_path.parent / settings.registry).resolve()
        raw = yaml.safe_load(registry.read_text())
        host, port = raw["listen"].rsplit(":", 1)
        if host not in {"127.0.0.1", "[::1]"} or not 0 < int(port) < 65536:
            raise ValueError("the registry must listen on a fixed loopback port")
        _validate_registry_profiles(settings, registry)
    except (
        OSError,
        ValueError,
        yaml.YAMLError,
        KeyError,
        AttributeError,
        TypeError,
    ) as exc:
        raise CaptionJobError(f"Caption configuration unavailable: {exc}", 503) from exc
    return settings, registry, f"http://{host}:{port}"


def format_preset_options(settings: Settings) -> dict[str, list[dict[str, Any]]]:
    """Build the public ``/options`` preset descriptor payload."""
    return {
        "presets": [
            {
                "id": key,
                "label": preset.label,
                "variants": ["long", "short", "taggy"]
                if preset.format_caption
                else ["long"],
            }
            for key, preset in settings.presets.items()
        ]
    }
