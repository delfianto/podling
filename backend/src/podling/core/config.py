"""Typed runtime configuration resolved at entry points (never on import)."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

from .errors import ConfigurationError

LOOPBACK_HOSTS = frozenset({"127.0.0.1", "localhost", "::1"})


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


@dataclass(frozen=True)
class CaptionRuntimeConfig:
    config_path: Path
    dataset_root: Path
    state_dir: Path
    runner: str
    caption_url: str | None
    unload_on_finish: bool = True
    tagger_models_root: Path = Path("/srv/models/captioner")


@dataclass(frozen=True)
class GatewayConfig:
    upstream_url: str
    dist_dir: Path
    catalog_path: Path
    host: str
    port: int
    caption: CaptionRuntimeConfig | None

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> GatewayConfig:
        env = os.environ if environ is None else environ
        upstream_url = _validate_http_url(
            env.get("FIZGIG_UPSTREAM_URL", "http://127.0.0.1:18081"),
            "FIZGIG_UPSTREAM_URL",
        )
        raw_caption_config = env.get("FIZGIG_CAPTION_CONFIG", "")
        caption: CaptionRuntimeConfig | None = None
        if raw_caption_config:
            raw_caption_url = env.get("FIZGIG_CAPTION_URL") or None
            if raw_caption_url is not None:
                _validate_http_url(raw_caption_url, "FIZGIG_CAPTION_URL")
            raw_unload = env.get("FIZGIG_CAPTION_UNLOAD_ON_FINISH", "1").strip().lower()
            caption = CaptionRuntimeConfig(
                config_path=Path(raw_caption_config),
                dataset_root=Path(env.get("FIZGIG_DATASET_ROOT", "/datasets")),
                state_dir=Path(
                    env.get("FIZGIG_CAPTION_STATE", "/workspace/user_data/caption-jobs")
                ),
                runner=env.get("FIZGIG_CAPTION_RUNNER", "llama"),
                caption_url=raw_caption_url,
                unload_on_finish=raw_unload not in {"0", "false", "no", "off"},
                tagger_models_root=Path(
                    env.get("FIZGIG_TAGGER_MODELS_ROOT", "/srv/models/captioner")
                ),
            )
        return cls(
            upstream_url=upstream_url,
            dist_dir=Path(env.get("FIZGIG_WEBUI_DIST", "/opt/fizgig-webui")),
            catalog_path=Path(
                env.get("FIZGIG_MODEL_CATALOG", "/etc/fizgig/models.json")
            ),
            host=env.get("FIZGIG_WEBUI_HOST", "0.0.0.0"),
            port=_parse_port(env.get("FIZGIG_WEBUI_PORT", "8081"), "FIZGIG_WEBUI_PORT"),
            caption=caption,
        )


@dataclass(frozen=True)
class McpConfig:
    token: str
    api_url: str
    allowed_hosts: list[str]
    host: str
    port: int

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> McpConfig:
        env = os.environ if environ is None else environ
        token = env.get("FIZGIG_PASSWORD", "")
        if not token:
            auth_file = Path(
                env.get("FIZGIG_AUTH_FILE", "/run/secrets/FIZGIG_PASSWORD")
            )
            try:
                token = auth_file.read_text(encoding="utf-8").strip()
            except OSError as exc:
                raise ConfigurationError(
                    "A nonempty FIZGIG_PASSWORD token or readable FIZGIG_AUTH_FILE is required"
                ) from exc
        if not token:
            raise ConfigurationError("A nonempty FIZGIG_PASSWORD token is required")

        api_url = _validate_http_url(
            env.get("FIZGIG_API_URL", "http://127.0.0.1:8081"),
            "FIZGIG_API_URL",
            require_loopback=True,
        )
        raw_hosts = env.get(
            "FIZGIG_MCP_ALLOWED_HOSTS", "localhost:*,127.0.0.1:*,fizgig:*"
        )
        allowed_hosts = [item.strip() for item in raw_hosts.split(",") if item.strip()]
        if not allowed_hosts:
            raise ConfigurationError(
                "FIZGIG_MCP_ALLOWED_HOSTS must contain at least one host"
            )
        return cls(
            token=token,
            api_url=api_url,
            allowed_hosts=allowed_hosts,
            host=env.get("FIZGIG_MCP_HOST", "0.0.0.0"),
            port=_parse_port(env.get("FIZGIG_MCP_PORT", "8083"), "FIZGIG_MCP_PORT"),
        )


@dataclass(frozen=True)
class DataRootsConfig:
    caption_dataset_root: Path
    mcp_datasets_root: Path
    output_root: Path
    user_data_root: Path
    manifest_root: Path
    models_root: Path
    catalog_path: Path

    @classmethod
    def from_env(cls, environ: Mapping[str, str] | None = None) -> DataRootsConfig:
        env = os.environ if environ is None else environ
        return cls(
            caption_dataset_root=Path(env.get("FIZGIG_DATASET_ROOT", "/datasets")),
            mcp_datasets_root=Path(env.get("FIZGIG_DATASETS_ROOT", "/datasets")),
            output_root=Path(env.get("FIZGIG_OUTPUT_ROOT", "/workspace/output_loras")),
            user_data_root=Path(env.get("FIZGIG_USER_DATA", "/workspace/user_data")),
            manifest_root=Path(env.get("FIZGIG_MANIFEST_ROOT", "/catalog")),
            models_root=Path(env.get("FIZGIG_MODELS_ROOT", "/models")),
            catalog_path=Path(
                env.get("FIZGIG_MODEL_CATALOG", "/etc/fizgig/models.json")
            ),
        )
