"""Layered TOML runtime configuration and naming rules (`tomllib` + Pydantic)."""

from __future__ import annotations

import argparse
import json
import os
import re
import string
import sys
import tomllib
from collections.abc import Mapping
from pathlib import Path
from urllib.parse import urlsplit

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)

from .errors import ConfigurationError

CONFIG_FILENAME = "config.toml"
CONFIG_ENV_VAR = "PODLING_CONFIG"
LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})

_LORA_PLACEHOLDERS = frozenset({"family", "dataset", "trigger"})
_TRIGGER_PLACEHOLDERS = frozenset({"match", "dataset"})
_FALSEY = frozenset({"0", "false", "no", "off"})
_TRUEY = frozenset({"1", "true", "yes", "on"})


def default_config_candidates() -> tuple[Path, ...]:
    """Search order when neither explicit path nor PODLING_CONFIG is set."""
    xdg_raw = os.environ.get("XDG_CONFIG_HOME", "").strip()
    xdg_base = Path(xdg_raw).expanduser() if xdg_raw else Path.home() / ".config"
    backend_root = Path(__file__).resolve().parents[3]
    return (
        Path.cwd() / CONFIG_FILENAME,
        backend_root / CONFIG_FILENAME,
        xdg_base / "podling" / CONFIG_FILENAME,
    )


def _validate_placeholders(
    template: str, allowed: frozenset[str], field_label: str
) -> str:
    cleaned = template.strip()
    if not cleaned:
        raise ValueError(f"{field_label} must not be empty")
    formatter = string.Formatter()
    for _, field_name, _, _ in formatter.parse(cleaned):
        if field_name is not None and field_name not in allowed:
            raise ValueError(
                f"{field_label} uses unknown placeholder '{{{field_name}}}'; "
                f"allowed: {', '.join(sorted(allowed))}"
            )
    return cleaned


def _parse_port(raw: str, name: str) -> int:
    try:
        port = int(raw)
    except ValueError as exc:
        raise ConfigurationError(f"{name} must be an integer port") from exc
    if not 1 <= port <= 65535:
        raise ConfigurationError(f"{name} must be between 1 and 65535")
    return port


def _validate_http_url(url: str, name: str, *, require_loopback: bool = False) -> str:
    parsed = urlsplit(url)
    if parsed.scheme not in {"http", "https"} or not parsed.hostname:
        raise ConfigurationError(f"{name} must be an http(s) URL with a hostname")
    if require_loopback and parsed.hostname not in LOOPBACK_HOSTS:
        raise ConfigurationError(f"{name} must use container loopback")
    return url


def _parse_bool_env(raw: str, name: str) -> bool:
    normalized = raw.strip().lower()
    if normalized in _TRUEY:
        return True
    if normalized in _FALSEY:
        return False
    raise ConfigurationError(f"{name} must be a boolean value (1/0, true/false)")


class PathsConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    datasets_root: str = "/datasets"
    caption_dataset_root: str = "/datasets"
    output_root: str = "/workspace/output_loras"
    user_data_root: str = "/workspace/user_data"
    originals_root: str = ""
    manifest_root: str = "/catalog"
    models_root: str = "/models"
    catalog_path: str = "/etc/fizgig/models.json"
    caption_state_dir: str = "/workspace/user_data/caption-jobs"
    tagger_models_root: str = "/srv/models/captioner"
    prep_detector_model: str = ""
    sample_prompts_path: str = ""
    webui_dist: str = "/opt/fizgig-webui"


class ServerConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    upstream_url: str = "http://127.0.0.1:18081"
    webui_host: str = "0.0.0.0"
    webui_port: int = Field(default=8081, ge=1, le=65535)
    mcp_host: str = "0.0.0.0"
    mcp_port: int = Field(default=8083, ge=1, le=65535)
    api_url: str = "http://127.0.0.1:8081"
    mcp_allowed_hosts: list[str] = Field(
        default_factory=lambda: ["localhost:*", "127.0.0.1:*", "fizgig:*"]
    )
    offline: bool = True
    auth_file: str = "/run/secrets/FIZGIG_PASSWORD"

    @field_validator("mcp_allowed_hosts")
    @classmethod
    def _check_allowed_hosts(cls, value: list[str]) -> list[str]:
        cleaned = [item.strip() for item in value if item.strip()]
        if not cleaned:
            raise ValueError("mcp_allowed_hosts must contain at least one host")
        return cleaned


class CaptioningConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    config_path: str = ""
    runner: str = "llama"
    caption_url: str = ""
    unload_on_finish: bool = True


class PrepConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    target_mp: float = Field(default=1.0, ge=0.25, le=4.0)
    face_crops: bool = True
    min_face_px: int = Field(default=400, ge=128, le=2048)
    workers: int = Field(default=8, ge=1, le=32)
    move_originals: bool = True
    backup_originals: bool = True


class NamingConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lora_pattern: str = "{family}_{dataset}"
    trigger_regex: str = r"^[^_]+_(.+)$"
    trigger_group: int = Field(default=1, ge=0)
    trigger_template: str = "{match}"
    sanitize_lowercase: bool = True
    max_lora_length: int = Field(default=128, ge=16, le=256)

    @field_validator("lora_pattern")
    @classmethod
    def _check_lora_pattern(cls, value: str) -> str:
        return _validate_placeholders(value, _LORA_PLACEHOLDERS, "naming.lora_pattern")

    @field_validator("trigger_template")
    @classmethod
    def _check_trigger_template(cls, value: str) -> str:
        return _validate_placeholders(
            value, _TRIGGER_PLACEHOLDERS, "naming.trigger_template"
        )

    @model_validator(mode="after")
    def _check_trigger_regex(self) -> NamingConfig:
        if not self.trigger_regex:
            return self
        try:
            compiled = re.compile(self.trigger_regex)
        except re.error as exc:
            raise ValueError(f"Invalid naming.trigger_regex: {exc}") from exc
        if self.trigger_group > compiled.groups:
            raise ValueError(
                f"naming.trigger_group ({self.trigger_group}) exceeds capturing groups "
                f"in naming.trigger_regex ({compiled.groups})"
            )
        return self


class BackendConfig(BaseModel):
    """Typed backend runtime configuration merged from TOML, env vars, and defaults."""

    model_config = ConfigDict(extra="forbid")

    config_source: str | None = None
    paths: PathsConfig = Field(default_factory=PathsConfig)
    server: ServerConfig = Field(default_factory=ServerConfig)
    captioning: CaptioningConfig = Field(default_factory=CaptioningConfig)
    prep: PrepConfig = Field(default_factory=PrepConfig)
    naming: NamingConfig = Field(default_factory=NamingConfig)


def _apply_env_overrides(
    config: BackendConfig, env: Mapping[str, str]
) -> BackendConfig:
    path_env_map = (
        ("FIZGIG_DATASETS_ROOT", "datasets_root"),
        ("FIZGIG_DATASET_ROOT", "caption_dataset_root"),
        ("FIZGIG_OUTPUT_ROOT", "output_root"),
        ("FIZGIG_USER_DATA", "user_data_root"),
        ("FIZGIG_ORIGINALS_ROOT", "originals_root"),
        ("FIZGIG_MANIFEST_ROOT", "manifest_root"),
        ("FIZGIG_MODELS_ROOT", "models_root"),
        ("FIZGIG_MODEL_CATALOG", "catalog_path"),
        ("FIZGIG_CAPTION_STATE", "caption_state_dir"),
        ("FIZGIG_TAGGER_MODELS_ROOT", "tagger_models_root"),
        ("FIZGIG_PREP_DETECTOR_MODEL", "prep_detector_model"),
        ("FIZGIG_SAMPLE_PROMPTS", "sample_prompts_path"),
        ("FIZGIG_WEBUI_DIST", "webui_dist"),
    )
    for env_key, attr in path_env_map:
        if env_key in env:
            val = env[env_key].strip()
            if val or attr in {
                "originals_root",
                "prep_detector_model",
                "sample_prompts_path",
            }:
                setattr(config.paths, attr, val)

    if "FIZGIG_UPSTREAM_URL" in env and env["FIZGIG_UPSTREAM_URL"].strip():
        config.server.upstream_url = env["FIZGIG_UPSTREAM_URL"].strip()
    if "FIZGIG_WEBUI_HOST" in env and env["FIZGIG_WEBUI_HOST"].strip():
        config.server.webui_host = env["FIZGIG_WEBUI_HOST"].strip()
    if "FIZGIG_WEBUI_PORT" in env and env["FIZGIG_WEBUI_PORT"].strip():
        config.server.webui_port = _parse_port(
            env["FIZGIG_WEBUI_PORT"].strip(), "FIZGIG_WEBUI_PORT"
        )
    if "FIZGIG_MCP_HOST" in env and env["FIZGIG_MCP_HOST"].strip():
        config.server.mcp_host = env["FIZGIG_MCP_HOST"].strip()
    if "FIZGIG_MCP_PORT" in env and env["FIZGIG_MCP_PORT"].strip():
        config.server.mcp_port = _parse_port(
            env["FIZGIG_MCP_PORT"].strip(), "FIZGIG_MCP_PORT"
        )
    if "FIZGIG_API_URL" in env and env["FIZGIG_API_URL"].strip():
        config.server.api_url = env["FIZGIG_API_URL"].strip()
    if "FIZGIG_MCP_ALLOWED_HOSTS" in env:
        allowed_hosts = [
            item.strip()
            for item in env["FIZGIG_MCP_ALLOWED_HOSTS"].split(",")
            if item.strip()
        ]
        if not allowed_hosts:
            raise ConfigurationError(
                "FIZGIG_MCP_ALLOWED_HOSTS must contain at least one host"
            )
        config.server.mcp_allowed_hosts = allowed_hosts
    if "FIZGIG_OFFLINE" in env and env["FIZGIG_OFFLINE"].strip():
        config.server.offline = _parse_bool_env(env["FIZGIG_OFFLINE"], "FIZGIG_OFFLINE")
    if "FIZGIG_AUTH_FILE" in env and env["FIZGIG_AUTH_FILE"].strip():
        config.server.auth_file = env["FIZGIG_AUTH_FILE"].strip()

    if "FIZGIG_CAPTION_CONFIG" in env:
        config.captioning.config_path = env["FIZGIG_CAPTION_CONFIG"].strip()
    if "FIZGIG_CAPTION_RUNNER" in env and env["FIZGIG_CAPTION_RUNNER"].strip():
        config.captioning.runner = env["FIZGIG_CAPTION_RUNNER"].strip()
    if "FIZGIG_CAPTION_URL" in env:
        config.captioning.caption_url = env["FIZGIG_CAPTION_URL"].strip()
    if (
        "FIZGIG_CAPTION_UNLOAD_ON_FINISH" in env
        and env["FIZGIG_CAPTION_UNLOAD_ON_FINISH"].strip()
    ):
        raw_unload = env["FIZGIG_CAPTION_UNLOAD_ON_FINISH"].strip().lower()
        config.captioning.unload_on_finish = raw_unload not in _FALSEY

    return config


def load_backend_config(
    config_path: str | Path | None = None,
    *,
    environ: Mapping[str, str] | None = None,
    allow_file_discovery: bool | None = None,
) -> BackendConfig:
    """Load config from explicit path, PODLING_CONFIG, search paths, env overrides, and defaults.

    When ``environ`` is supplied explicitly, automatic file discovery is disabled unless
    ``allow_file_discovery=True`` or ``config_path`` / ``PODLING_CONFIG`` is provided, so
    hermetic tests never pick up a developer's local ``config.toml``.
    """
    env = os.environ if environ is None else environ
    discover = (
        (environ is None) if allow_file_discovery is None else allow_file_discovery
    )

    explicit: Path | None = None
    if config_path is not None and str(config_path).strip():
        explicit = Path(config_path).expanduser().resolve()
        if not explicit.is_file():
            raise ConfigurationError(f"Config file not found: {explicit}")
    else:
        env_path = env.get(CONFIG_ENV_VAR, "").strip()
        if env_path:
            explicit = Path(env_path).expanduser().resolve()
            if not explicit.is_file():
                raise ConfigurationError(f"{CONFIG_ENV_VAR} not found: {explicit}")

    target = explicit
    if target is None and discover:
        for candidate in default_config_candidates():
            if candidate.is_file():
                target = candidate.resolve()
                break

    if target is None:
        return _apply_env_overrides(BackendConfig(), env)

    try:
        data = tomllib.loads(target.read_bytes().decode("utf-8"))
    except (OSError, UnicodeError, tomllib.TOMLDecodeError) as exc:
        raise ConfigurationError(f"Failed to parse config {target}: {exc}") from exc

    if not isinstance(data, dict):
        raise ConfigurationError(f"Config must be a TOML table: {target}")

    try:
        parsed = BackendConfig.model_validate({**data, "config_source": str(target)})
    except ValidationError as exc:
        raise ConfigurationError(f"Invalid config in {target}: {exc}") from exc

    return _apply_env_overrides(parsed, env)


def _sanitize_identifier(raw: str, *, lowercase: bool) -> str:
    text = raw.lower() if lowercase else raw
    pattern = r"[^a-z0-9_-]" if lowercase else r"[^A-Za-z0-9_-]"
    return re.sub(pattern, "_", text).strip("_")


def derive_trigger(dataset_name: str, naming: NamingConfig | None = None) -> str:
    """Derive a default trigger word from ``dataset_name`` using configured regex rules."""
    cfg = load_backend_config().naming if naming is None else naming
    leaf = dataset_name.rstrip("/").rsplit("/", 1)[-1].strip()
    if not leaf:
        return ""
    if not cfg.trigger_regex:
        return leaf
    match = re.search(cfg.trigger_regex, leaf)
    if match is None:
        return leaf
    extracted = (match.group(cfg.trigger_group) or "").strip()
    if not extracted:
        return leaf
    formatted = cfg.trigger_template.format(match=extracted, dataset=leaf).strip()
    return formatted or leaf


def derive_lora_name(
    dataset_name: str, family: str, naming: NamingConfig | None = None
) -> str:
    """Derive a training-safe LoRA name from ``dataset_name`` and ``family``."""
    cfg = load_backend_config().naming if naming is None else naming
    leaf = dataset_name.rstrip("/").rsplit("/", 1)[-1].strip() or "dataset"
    clean_dataset = (
        _sanitize_identifier(leaf, lowercase=cfg.sanitize_lowercase) or "dataset"
    )
    clean_family = (
        _sanitize_identifier(family, lowercase=cfg.sanitize_lowercase) or "lora"
    )
    raw_trigger = derive_trigger(leaf, cfg)
    clean_trigger = (
        _sanitize_identifier(raw_trigger, lowercase=cfg.sanitize_lowercase)
        or clean_dataset
    )
    rendered = cfg.lora_pattern.format(
        family=clean_family,
        dataset=clean_dataset,
        trigger=clean_trigger,
    )
    cleaned = _sanitize_identifier(rendered, lowercase=cfg.sanitize_lowercase)
    return (cleaned or f"{clean_family}_{clean_dataset}")[: cfg.max_lora_length]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Inspect resolved Podling backend configuration and test naming rules."
    )
    parser.add_argument(
        "--config",
        type=Path,
        default=None,
        help="Explicit path to a backend config.toml file.",
    )
    parser.add_argument(
        "--show",
        action="store_true",
        help="Print merged configuration as JSON.",
    )
    parser.add_argument(
        "--dataset",
        default="",
        help="Preview derived LoRA name and trigger word for this dataset folder.",
    )
    parser.add_argument(
        "--family",
        default="krea2",
        help="Training family used with --dataset (default: krea2).",
    )
    args = parser.parse_args(argv)
    try:
        cfg = load_backend_config(args.config)
    except ConfigurationError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    if args.dataset:
        payload: dict[str, object] = {
            "config_source": cfg.config_source,
            "dataset": args.dataset,
            "family": args.family,
            "lora_name": derive_lora_name(args.dataset, args.family, cfg.naming),
            "trigger": derive_trigger(args.dataset, cfg.naming),
        }
        print(json.dumps(payload, indent=2))
        return 0

    print(json.dumps(cfg.model_dump(), indent=2))
    return 0


__all__ = [
    "CONFIG_ENV_VAR",
    "CONFIG_FILENAME",
    "LOOPBACK_HOSTS",
    "BackendConfig",
    "CaptioningConfig",
    "NamingConfig",
    "PathsConfig",
    "PrepConfig",
    "ServerConfig",
    "default_config_candidates",
    "derive_lora_name",
    "derive_trigger",
    "load_backend_config",
    "main",
]

if __name__ == "__main__":
    raise SystemExit(main())
