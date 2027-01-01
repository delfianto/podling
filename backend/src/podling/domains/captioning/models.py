"""Strict Pydantic models, errors, and configuration validation for caption jobs."""

from __future__ import annotations

from pathlib import Path
from typing import Any, Literal
from urllib.parse import urlsplit

import yaml
from pydantic import BaseModel, ConfigDict, Field, model_validator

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


class OnnxTaggerConfig(StrictModel):
    kind: Literal["wd", "camie"]
    model: str = Field(min_length=1)
    tags: str = Field(min_length=1)
    threshold: float = Field(default=0.35, gt=0.0, lt=1.0)
    max_tags: int = Field(default=48, ge=1, le=200)
    include_character_tags: bool = False
    replace_underscores: bool = True


class Preset(StrictModel):
    label: str
    witnesses: list[Stage] = Field(default_factory=list, max_length=4)
    onnx_tagger: str | None = None
    distill: Stage | None = None
    validate_image: Stage | None = None
    format_caption: Stage | None = None
    max_image_side: int = Field(default=1024, ge=224, le=2048)

    @model_validator(mode="after")
    def _require_source(self) -> Preset:
        if not self.witnesses and self.onnx_tagger is None:
            raise ValueError("Preset requires at least one witness or an onnx_tagger")
        return self


class Settings(StrictModel):
    registry: str | None = None
    taggers: dict[str, OnnxTaggerConfig] = Field(default_factory=dict)
    presets: dict[str, Preset] = Field(min_length=1)

    @model_validator(mode="after")
    def _check_tagger_refs(self) -> Settings:
        for preset_id, preset in self.presets.items():
            if (
                preset.onnx_tagger is not None
                and preset.onnx_tagger not in self.taggers
            ):
                raise ValueError(
                    f"Preset {preset_id!r} references unknown onnx_tagger {preset.onnx_tagger!r}"
                )
        return self


class StartJob(StrictModel):
    folder: str
    preset: str
    limit: int = Field(default=12, ge=0, le=10000)
    trigger: str | None = Field(default=None, max_length=128)
    batch_size: int = Field(default=0, ge=0, le=1000)
    parallel_requests: int = Field(default=2, ge=1, le=8)
    auto_apply_variant: Variant | None = None


class ResumeJob(StrictModel):
    parallel_requests: int | None = Field(default=None, ge=1, le=8)
    auto_apply_variant: Variant | None = None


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


def preset_variants(preset: Preset) -> list[Variant]:
    """Return available output variants for a captioning preset."""
    if preset.format_caption:
        return ["long", "short", "taggy"]
    if preset.onnx_tagger and preset.witnesses:
        return ["long", "taggy"]
    if preset.onnx_tagger and not preset.witnesses:
        return ["taggy"]
    return ["long"]


def format_preset_options(settings: Settings) -> dict[str, list[dict[str, Any]]]:
    """Build the public ``/options`` preset descriptor payload."""
    return {
        "presets": [
            {
                "id": key,
                "label": preset.label,
                "variants": preset_variants(preset),
            }
            for key, preset in settings.presets.items()
        ]
    }
