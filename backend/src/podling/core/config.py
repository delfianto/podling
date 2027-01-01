"""Typed runtime configuration resolved at entry points (never on import)."""

from __future__ import annotations

import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path

from .errors import ConfigurationError
from .settings import (
    LOOPBACK_HOSTS,
    _validate_http_url,
    load_backend_config,
)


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
        cfg = load_backend_config(environ=environ)
        upstream_url = _validate_http_url(
            cfg.server.upstream_url,
            "FIZGIG_UPSTREAM_URL",
        )
        caption: CaptionRuntimeConfig | None = None
        if cfg.captioning.config_path:
            raw_caption_url = cfg.captioning.caption_url or None
            if raw_caption_url is not None:
                _validate_http_url(raw_caption_url, "FIZGIG_CAPTION_URL")
            caption = CaptionRuntimeConfig(
                config_path=Path(cfg.captioning.config_path),
                dataset_root=Path(cfg.paths.caption_dataset_root),
                state_dir=Path(cfg.paths.caption_state_dir),
                runner=cfg.captioning.runner,
                caption_url=raw_caption_url,
                unload_on_finish=cfg.captioning.unload_on_finish,
                tagger_models_root=Path(cfg.paths.tagger_models_root),
            )
        return cls(
            upstream_url=upstream_url,
            dist_dir=Path(cfg.paths.webui_dist),
            catalog_path=Path(cfg.paths.catalog_path),
            host=cfg.server.webui_host,
            port=cfg.server.webui_port,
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
        cfg = load_backend_config(environ=environ)
        token = env.get("FIZGIG_PASSWORD", "")
        if not token:
            auth_file = Path(cfg.server.auth_file)
            try:
                token = auth_file.read_text(encoding="utf-8").strip()
            except OSError as exc:
                raise ConfigurationError(
                    "A nonempty FIZGIG_PASSWORD token or readable FIZGIG_AUTH_FILE is required"
                ) from exc
        if not token:
            raise ConfigurationError("A nonempty FIZGIG_PASSWORD token is required")

        api_url = _validate_http_url(
            cfg.server.api_url,
            "FIZGIG_API_URL",
            require_loopback=True,
        )
        return cls(
            token=token,
            api_url=api_url,
            allowed_hosts=list(cfg.server.mcp_allowed_hosts),
            host=cfg.server.mcp_host,
            port=cfg.server.mcp_port,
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
        cfg = load_backend_config(environ=environ)
        return cls(
            caption_dataset_root=Path(cfg.paths.caption_dataset_root),
            mcp_datasets_root=Path(cfg.paths.datasets_root),
            output_root=Path(cfg.paths.output_root),
            user_data_root=Path(cfg.paths.user_data_root),
            manifest_root=Path(cfg.paths.manifest_root),
            models_root=Path(cfg.paths.models_root),
            catalog_path=Path(cfg.paths.catalog_path),
        )


__all__ = [
    "LOOPBACK_HOSTS",
    "CaptionRuntimeConfig",
    "DataRootsConfig",
    "GatewayConfig",
    "McpConfig",
]
