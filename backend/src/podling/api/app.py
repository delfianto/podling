"""Starlette ASGI composition, lifespan management, and gateway CLI entry point."""

from __future__ import annotations

from collections.abc import AsyncGenerator, Awaitable, Callable
from contextlib import asynccontextmanager
from pathlib import Path

import httpx2 as httpx
import uvicorn
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Route

from podling.core.config import GatewayConfig
from podling.domains.captioning.service import CaptionJobs
from podling.domains.prep import BatchPrepJobs
from podling.domains.telemetry.collector import TelemetryCollector

from .dependencies import GatewayDependencies
from .routes.captioning import build_caption_api_handler
from .routes.catalog import build_local_bundles_handler
from .routes.datasets import (
    build_dataset_entries_handler,
    build_dataset_inspect_handler,
)
from .routes.prep import build_prep_api_handler
from .routes.proxy import build_proxy_api_handler
from .routes.spa import build_spa_handler


def _build_v1_caption_action(
    handler: Callable[[Request], Awaitable[Response]], action: str
) -> Callable[[Request], Awaitable[Response]]:
    async def wrapped(request: Request) -> Response:
        request.scope["path_params"] = {**request.path_params, "action": action}
        return await handler(request)

    return wrapped


def create_webui_app(
    upstream_http: httpx.AsyncClient,
    dist_dir: Path,
    catalog_path: Path,
    telemetry: TelemetryCollector | None = None,
    caption_jobs: CaptionJobs | None = None,
    datasets_root: Path | None = None,
    prep_jobs: BatchPrepJobs | None = None,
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
        datasets_root=datasets_root,
        prep_jobs=prep_jobs or BatchPrepJobs(datasets_root=datasets_root),
    )

    @asynccontextmanager
    async def lifespan(_app: Starlette) -> AsyncGenerator[None]:
        async with deps.upstream_http:
            if deps.caption_jobs:
                deps.caption_jobs.recover()
            try:
                yield
            finally:
                if deps.caption_jobs:
                    await deps.caption_jobs.close()

    caption_api = build_caption_api_handler(deps)
    local_bundles = build_local_bundles_handler(deps)
    dataset_inspect = build_dataset_inspect_handler(deps)
    dataset_entries = build_dataset_entries_handler(deps)
    prep_api = build_prep_api_handler(deps)
    proxy_api = build_proxy_api_handler(deps)
    return Starlette(
        lifespan=lifespan,
        routes=[
            Route("/api/v1/system/bundles", local_bundles, methods=["GET"]),
            Route("/api/v1/datasets/inspect", dataset_inspect, methods=["GET"]),
            Route("/api/v1/datasets/entries", dataset_entries, methods=["GET"]),
            Route(
                "/api/v1/prep/jobs/latest",
                _build_v1_caption_action(prep_api, "latest"),
                methods=["GET"],
            ),
            Route(
                "/api/v1/prep/jobs",
                _build_v1_caption_action(prep_api, "start"),
                methods=["POST"],
            ),
            Route(
                "/api/v1/prep/jobs/{job}",
                _build_v1_caption_action(prep_api, "status"),
                methods=["GET"],
            ),
            Route(
                "/api/v1/prep/jobs/{job}/events",
                _build_v1_caption_action(prep_api, "events"),
                methods=["GET"],
            ),
            Route(
                "/api/v1/prep/jobs/{job}/cancel",
                _build_v1_caption_action(prep_api, "cancel"),
                methods=["POST"],
            ),
            Route("/api/v1/training/plan", proxy_api, methods=["POST"]),
            Route(
                "/api/v1/captioning/options",
                _build_v1_caption_action(caption_api, "options"),
                methods=["GET"],
            ),
            Route(
                "/api/v1/captioning/jobs/latest",
                _build_v1_caption_action(caption_api, "latest"),
                methods=["GET"],
            ),
            Route(
                "/api/v1/captioning/jobs",
                _build_v1_caption_action(caption_api, "start"),
                methods=["POST"],
            ),
            Route(
                "/api/v1/captioning/jobs/{job}",
                _build_v1_caption_action(caption_api, "status"),
                methods=["GET"],
            ),
            Route(
                "/api/v1/captioning/jobs/{job}/events",
                _build_v1_caption_action(caption_api, "events"),
                methods=["GET"],
            ),
            Route(
                "/api/v1/captioning/jobs/{job}/images",
                _build_v1_caption_action(caption_api, "images"),
                methods=["GET"],
            ),
            Route(
                "/api/v1/captioning/jobs/{job}/cancel",
                _build_v1_caption_action(caption_api, "cancel"),
                methods=["POST"],
            ),
            Route(
                "/api/v1/captioning/jobs/{job}/resume",
                _build_v1_caption_action(caption_api, "resume"),
                methods=["POST"],
            ),
            Route(
                "/api/v1/captioning/jobs/{job}/apply",
                _build_v1_caption_action(caption_api, "apply"),
                methods=["POST"],
            ),
            Route(
                "/ui-api/local/bundles",
                local_bundles,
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
                proxy_api,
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
            unload_on_finish=cfg.caption.unload_on_finish,
            tagger_root=cfg.caption.tagger_models_root,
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
