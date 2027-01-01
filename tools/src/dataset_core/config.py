"""Layered TOML configuration loader for dataset_prep (`tomllib` + Pydantic)."""

from __future__ import annotations

import os
import tomllib
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .paths import DatasetPrepError

CONFIG_FILENAME = "config.toml"
CONFIG_ENV_VAR = "PODLING_PREP_CONFIG"


def default_config_candidates() -> tuple[Path, ...]:
    """Search order when neither --config nor PODLING_PREP_CONFIG is set."""
    xdg_raw = os.environ.get("XDG_CONFIG_HOME", "").strip()
    xdg_base = Path(xdg_raw).expanduser() if xdg_raw else Path.home() / ".config"
    tools_root = Path(__file__).resolve().parents[3]
    return (
        Path.cwd() / CONFIG_FILENAME,
        tools_root / CONFIG_FILENAME,
        xdg_base / "podling-prep" / CONFIG_FILENAME,
    )


class PathsConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    allowed_roots: list[str] = Field(default_factory=list)
    datasets_root: str = ""
    reject_dir: str = "_reject"
    originals_dir: str = "_originals"
    skip_dirs: list[str] = Field(
        default_factory=lambda: ["_reject", "_duplicates", "_originals", "originals"]
    )


class ModelsConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    face_detector: str = ""


class AuditConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    min_short_side: int = Field(default=512, gt=0)
    warn_short_side: int = Field(default=768, gt=0)
    max_aspect_ratio: float = Field(default=2.5, gt=1.0)


class FaceConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    min_score: float = Field(default=0.5, gt=0.0, lt=1.0)
    min_face_size: int = Field(default=48, gt=0)
    min_face_area_ratio: float = Field(default=0.005, ge=0.0, lt=1.0)
    iou_threshold: float = Field(default=0.4, gt=0.0, lt=1.0)
    input_size: int = Field(default=640, ge=320, le=1280)
    providers: list[str] = Field(default_factory=lambda: ["CPUExecutionProvider"])
    cuda_device_id: int = Field(default=0, ge=0)


class VideoConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    default_mode: Literal["interval", "scene"] = "interval"
    interval_seconds: float = Field(default=1.0, gt=0.0)
    scene_threshold: float = Field(default=0.35, gt=0.0, lt=1.0)
    max_frames: int = Field(default=200, ge=1, le=5000)
    skip_black_frames: bool = True
    black_luma_threshold: float = Field(default=16.0, ge=0.0, le=255.0)


class ArchivesConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    max_files: int = Field(default=5000, ge=1)
    max_single_bytes: int = Field(default=200 * 1024 * 1024, ge=1)
    max_total_bytes: int = Field(default=4 * 1024 * 1024 * 1024, ge=1)


class NamingConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    pattern: str = "{dataset}_{index:04d}"
    start: int = Field(default=1, ge=0)
    sort_by: Literal["name", "mtime", "sha256"] = "name"
    skip_prefixes: list[str] = Field(default_factory=lambda: ["FaceCrop_"])


class ConvertConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target_format: Literal["png", "jpg", "webp"] = "webp"
    quality: int = Field(default=95, ge=1, le=100)


class DedupeConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    dhash_max_distance: int = Field(default=8, ge=0, le=64)
    max_mae: float = Field(default=8.0, ge=0.0)
    max_aspect_delta: float = Field(default=0.15, ge=0.0, lt=1.0)
    quarantine_dir: str = "_duplicates"
    skip_prefixes: list[str] = Field(default_factory=lambda: ["FaceCrop_"])


class CrawlConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    user_agent: str = (
        "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
        "(KHTML, like Gecko) Chrome/124.0.0.0 Safari/537.36 "
        "podling-prep/0.1 (+https://github.com/delfianto/podling)"
    )
    request_delay_seconds: float = Field(default=1.0, ge=0.0)
    timeout_seconds: float = Field(default=30.0, gt=0.0)
    max_retries: int = Field(default=2, ge=0, le=10)
    max_download_bytes: int = Field(default=200 * 1024 * 1024, ge=1)
    lowres_short_side: int = Field(default=512, ge=1)
    max_items: int = Field(default=200, ge=1, le=5000)
    reddit_backend: Literal["auto", "reddit", "pullpush"] = "auto"
    reddit_base_url: str = "https://www.reddit.com"
    pullpush_base_url: str = "https://api.pullpush.io"
    pinterest_base_url: str = "https://www.pinterest.com"
    # Optional x-token for token-gated GirlsReleased sub-sites (from localStorage accessToken).
    girlsreleased_token: str = ""
    # Instagram web app id plus optional authenticated cookies for web_profile_info/feed APIs.
    instagram_app_id: str = "936619743392459"
    instagram_sessionid: str = ""
    instagram_csrftoken: str = ""
    instagram_ds_user_id: str = ""
    # Netscape cookies.txt or JSON cookie export; overridden by the explicit fields above.
    instagram_cookie_file: str = ""


class PrepConfig(BaseModel):
    """Typed runtime configuration resolved from TOML, env overrides, and defaults."""

    model_config = ConfigDict(extra="forbid")

    config_source: str | None = None
    paths: PathsConfig = Field(default_factory=PathsConfig)
    models: ModelsConfig = Field(default_factory=ModelsConfig)
    audit: AuditConfig = Field(default_factory=AuditConfig)
    face: FaceConfig = Field(default_factory=FaceConfig)
    video: VideoConfig = Field(default_factory=VideoConfig)
    archives: ArchivesConfig = Field(default_factory=ArchivesConfig)
    naming: NamingConfig = Field(default_factory=NamingConfig)
    convert: ConvertConfig = Field(default_factory=ConvertConfig)
    dedupe: DedupeConfig = Field(default_factory=DedupeConfig)
    crawl: CrawlConfig = Field(default_factory=CrawlConfig)


def _apply_env_overrides(config: PrepConfig) -> PrepConfig:
    allowed_env = os.environ.get("PODLING_PREP_ALLOWED_ROOTS", "").strip()
    if allowed_env:
        roots = [part.strip() for part in allowed_env.split(os.pathsep) if part.strip()]
        config.paths.allowed_roots = roots
    face_model_env = os.environ.get("PODLING_FACE_MODEL", "").strip()
    if face_model_env:
        config.models.face_detector = face_model_env
    crawl_env = {
        "PODLING_INSTAGRAM_APP_ID": "instagram_app_id",
        "PODLING_INSTAGRAM_SESSIONID": "instagram_sessionid",
        "PODLING_INSTAGRAM_CSRFTOKEN": "instagram_csrftoken",
        "PODLING_INSTAGRAM_DS_USER_ID": "instagram_ds_user_id",
        "PODLING_INSTAGRAM_COOKIE_FILE": "instagram_cookie_file",
    }
    for env_name, attr_name in crawl_env.items():
        value = os.environ.get(env_name, "").strip()
        if value:
            setattr(config.crawl, attr_name, value)
    return config


def load_config(config_path: str | Path | None = None) -> PrepConfig:
    """Load config from explicit path, PODLING_PREP_CONFIG, search paths, or defaults."""
    explicit: Path | None = None
    if config_path is not None and str(config_path).strip():
        explicit = Path(config_path).expanduser().resolve()
        if not explicit.is_file():
            raise DatasetPrepError(f"Config file not found: {explicit}")
    else:
        env_path = os.environ.get(CONFIG_ENV_VAR, "").strip()
        if env_path:
            explicit = Path(env_path).expanduser().resolve()
            if not explicit.is_file():
                raise DatasetPrepError(f"{CONFIG_ENV_VAR} not found: {explicit}")

    target = explicit
    if target is None:
        for candidate in default_config_candidates():
            if candidate.is_file():
                target = candidate.resolve()
                break

    if target is None:
        return _apply_env_overrides(PrepConfig())

    try:
        raw_bytes = target.read_bytes()
        data = tomllib.loads(raw_bytes.decode("utf-8"))
    except (OSError, UnicodeError, tomllib.TOMLDecodeError) as exc:
        raise DatasetPrepError(f"Failed to parse config {target}: {exc}") from exc

    if not isinstance(data, dict):
        raise DatasetPrepError(f"Config must be a TOML table: {target}")

    try:
        parsed = PrepConfig.model_validate({**data, "config_source": str(target)})
    except ValidationError as exc:
        raise DatasetPrepError(f"Invalid config in {target}: {exc}") from exc

    if parsed.audit.warn_short_side < parsed.audit.min_short_side:
        raise DatasetPrepError(
            f"Invalid audit thresholds in {target}: warn_short_side ({parsed.audit.warn_short_side}) "
            f"< min_short_side ({parsed.audit.min_short_side})"
        )

    return _apply_env_overrides(parsed)
