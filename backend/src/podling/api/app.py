"""Starlette ASGI composition, lifespan management, and gateway CLI entry point."""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from pathlib import Path

import httpx2 as httpx
import uvicorn
from starlette.applications import Starlette
from starlette.routing import Route

from podling.core.config import GatewayConfig
from podling.domains.captioning.service import CaptionJobs
from podling.domains.telemetry.collector import TelemetryCollector

from .dependencies import GatewayDependencies
from .routes.captioning import build_caption_api_handler
from .routes.catalog import build_local_bundles_handler
from .routes.proxy import build_proxy_api_handler
from .routes.spa import build_spa_handler


def create_webui_app(
    upstream_http: httpx.AsyncClient,
    dist_dir: Path,
    catalog_path: Path,
    telemetry: TelemetryCollector | None = None,
    caption_jobs: CaptionJobs | None = None,
) -> Starlette:
    resolved_dist = dist_dir.resolve()
    deps = GatewayDependencies(
        upstream_http=upstream_http,
        dist_dir=dist_dir,
        resolved_dist=resolved_dist,
        index_file=resolved_dist / "index.html",
        catalog_path=catalog_path,
        telemetry=telemetry or TelemetryCollector(),
        caption_jobs=caption_jobs,
    )

    @asynccontextmanager
    async def lifespan(_app: Starlette) -> AsyncIterator[None]:
        async with deps.upstream_http:
            if deps.caption_jobs:
                deps.caption_jobs.recover()
            try:
                yield
            finally:
                if deps.caption_jobs:
                    await deps.caption_jobs.close()

    caption_api = build_caption_api_handler(deps)
    return Starlette(
        lifespan=lifespan,
        routes=[
            Route(
                "/ui-api/local/bundles",
                build_local_bundles_handler(deps),
                methods=["GET"],
            ),
            Route(
                "/api/dataset-captioner/{action}",
                caption_api,
                methods=["GET", "POST"],
            ),
            Route(
                "/api/dataset-captioner/{job}/{action}",
                caption_api,
                methods=["GET", "POST"],
            ),
            Route(
                "/api/{rest:path}",
                build_proxy_api_handler(deps),
                methods=["GET", "POST", "PUT", "DELETE", "HEAD"],
            ),
            Route("/{rest:path}", build_spa_handler(deps), methods=["GET", "HEAD"]),
        ],
    )


def main() -> None:
    cfg = GatewayConfig.from_env()
    upstream_http = httpx.AsyncClient(
        base_url=cfg.upstream_url,
        timeout=httpx.Timeout(60.0, connect=10.0),
        trust_env=False,
    )
    caption_jobs = (
        CaptionJobs(
            cfg.caption.config_path,
            cfg.caption.dataset_root,
            cfg.caption.state_dir,
            cfg.caption.runner,
            caption_url=cfg.caption.caption_url,
        )
        if cfg.caption
        else None
    )
    app = create_webui_app(
        upstream_http,
        cfg.dist_dir,
        cfg.catalog_path,
        caption_jobs=caption_jobs,
    )
    uvicorn.run(app, host=cfg.host, port=cfg.port, access_log=False)


if __name__ == "__main__":
    main()
