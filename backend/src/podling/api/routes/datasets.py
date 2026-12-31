"""Read-only owned dataset folder inspection route (/api/v1/datasets/inspect)."""

from __future__ import annotations

import os
from collections.abc import Awaitable, Callable
from pathlib import Path

import httpx2 as httpx
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from podling.domains.datasets.captions import (
    inspect_dataset_folder,
    list_dataset_entries,
)
from podling.domains.datasets.models import DatasetDomainError

from ..dependencies import GatewayDependencies
from ..middleware.session import forwarded_headers, send_stateless


def build_dataset_inspect_handler(
    deps: GatewayDependencies,
) -> Callable[[Request], Awaitable[Response]]:
    async def inspect_dataset(request: Request) -> Response:
        try:
            auth_check = await send_stateless(
                deps.upstream_http, "GET", "/api/state", forwarded_headers(request)
            )
        except httpx.HTTPError:
            return JSONResponse(
                {"error": "Upstream Fizgig unavailable"}, status_code=502
            )
        if auth_check.status_code in {401, 403}:
            return JSONResponse(
                {"error": "Authentication required"}, status_code=auth_check.status_code
            )
        if not auth_check.is_success:
            return JSONResponse(
                {"error": "Fizgig authentication unavailable"}, status_code=502
            )
        dataset = request.query_params.get("dataset", "")
        root = deps.datasets_root or Path(
            os.environ.get("FIZGIG_DATASETS_ROOT", "/datasets")
        )
        try:
            inspection = inspect_dataset_folder(root, dataset)
        except DatasetDomainError as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)
        return JSONResponse(inspection.to_dict())

    return inspect_dataset


def build_dataset_entries_handler(
    deps: GatewayDependencies,
) -> Callable[[Request], Awaitable[Response]]:
    async def dataset_entries(request: Request) -> Response:
        try:
            auth_check = await send_stateless(
                deps.upstream_http, "GET", "/api/state", forwarded_headers(request)
            )
        except httpx.HTTPError:
            return JSONResponse(
                {"error": "Upstream Fizgig unavailable"}, status_code=502
            )
        if auth_check.status_code in {401, 403}:
            return JSONResponse(
                {"error": "Authentication required"}, status_code=auth_check.status_code
            )
        if not auth_check.is_success:
            return JSONResponse(
                {"error": "Fizgig authentication unavailable"}, status_code=502
            )
        folder = request.query_params.get("folder", "")
        root = deps.datasets_root or Path(
            os.environ.get("FIZGIG_DATASETS_ROOT", "/datasets")
        )
        try:
            items = list_dataset_entries(root, folder)
        except DatasetDomainError as exc:
            return JSONResponse({"error": str(exc)}, status_code=400)
        return JSONResponse({"items": items})

    return dataset_entries
