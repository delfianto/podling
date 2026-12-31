"""Read-only local model bundle inspection route."""

from __future__ import annotations

import json
from collections.abc import Awaitable, Callable

import httpx2 as httpx
from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from ..dependencies import GatewayDependencies
from ..middleware.session import forwarded_headers, send_stateless


def build_local_bundles_handler(
    deps: GatewayDependencies,
) -> Callable[[Request], Awaitable[Response]]:
    async def local_bundles(request: Request) -> Response:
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
        if not deps.catalog_path.is_file():
            return JSONResponse(
                {
                    "available": False,
                    "catalogPath": str(deps.catalog_path),
                    "active": [],
                    "bundles": {},
                }
            )
        try:
            raw = json.loads(deps.catalog_path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            return JSONResponse(
                {"error": f"Failed to read catalog: {exc}"}, status_code=500
            )

        return JSONResponse(
            {
                "available": True,
                "catalogPath": str(deps.catalog_path),
                "active": raw.get("active")
                if isinstance(raw.get("active"), list)
                else [],
                "bundles": raw.get("bundles")
                if isinstance(raw.get("bundles"), dict)
                else {},
                "externalRoots": (
                    raw.get("external_roots")
                    if isinstance(raw.get("external_roots"), dict)
                    else {}
                ),
            }
        )

    return local_bundles
