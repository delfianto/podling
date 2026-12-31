"""Stateless /api/* proxy route with SSE streaming and telemetry enrichment."""

from __future__ import annotations

import contextlib
import json
from collections.abc import Awaitable, Callable

from starlette.requests import Request
from starlette.responses import JSONResponse, Response

from podling.domains.telemetry.collector import extract_accepted_cuda_device
from podling.domains.training.models import (
    MUTATING_TRAINING_ROUTES,
    UNCERTAIN_MUTATION_MESSAGE,
    MutationOutcomeKind,
    TrainingValidationError,
)
from podling.domains.training.validation import (
    classify_mutation_response,
    normalize_plan_response,
)

from ..dependencies import GatewayDependencies
from ..middleware.session import (
    append_upstream_cookies,
    forwarded_headers,
    proxy_http_exchange,
    proxy_sse_stream,
)


def build_proxy_api_handler(
    deps: GatewayDependencies,
) -> Callable[[Request], Awaitable[Response]]:
    async def proxy_api(request: Request) -> Response:
        if request.url.path == "/api/v1/training/plan":
            subpath = "plan"
            target_path = "/api/plan"
        else:
            subpath = request.path_params.get("rest", "")
            target_path = f"/api/{subpath}"
        target_url = (
            f"{target_path}?{request.url.query}" if request.url.query else target_path
        )

        method = request.method
        body = await request.body() if method not in {"GET", "HEAD"} else b""

        is_sse_request = (
            target_path == "/api/log"
            or "text/event-stream" in request.headers.get("accept", "")
        )
        if is_sse_request and method == "GET":
            return await proxy_sse_stream(
                deps.upstream_http, target_url, forwarded_headers(request)
            )

        is_mutating_training = method == "POST" and subpath in MUTATING_TRAINING_ROUTES
        upstream_res = await proxy_http_exchange(
            deps.upstream_http, method, target_url, forwarded_headers(request), body
        )
        if upstream_res is None:
            if is_mutating_training:
                return JSONResponse(
                    {"error": UNCERTAIN_MUTATION_MESSAGE, "outcome": "uncertain"},
                    status_code=502,
                )
            return JSONResponse(
                {"error": "Upstream Fizgig unavailable"}, status_code=502
            )

        content_bytes = upstream_res.content
        res_headers: dict[str, str] = {}
        for h_name in ("content-type", "content-disposition", "cache-control"):
            h_val = upstream_res.headers.get(h_name)
            if h_val:
                res_headers[h_name] = h_val

        if is_mutating_training and upstream_res.status_code == 200:
            outcome = classify_mutation_response(
                status_code=200, raw_body=content_bytes
            )
            if outcome.kind == MutationOutcomeKind.UNCERTAIN:
                return JSONResponse(
                    {"error": UNCERTAIN_MUTATION_MESSAGE, "outcome": "uncertain"},
                    status_code=502,
                )

        if target_path == "/api/thumb" and upstream_res.status_code == 200:
            # Fizgig sends `no-store, private, max-age=3600`, where `no-store`
            # defeats browser caching on scroll/tab switches. Strip only `no-store`.
            cc = res_headers.get("cache-control", "")
            if cc:
                parts = [
                    p.strip() for p in cc.split(",") if p.strip().lower() != "no-store"
                ]
                if parts:
                    res_headers["cache-control"] = ", ".join(parts)

        if target_path == "/api/prefs" and upstream_res.status_code == 200:
            saved_cuda = extract_accepted_cuda_device(content_bytes, body, method)
            if saved_cuda is not None:
                deps.telemetry.active_cuda_device = saved_cuda

        if (
            target_path == "/api/plan"
            and method == "POST"
            and upstream_res.status_code == 200
        ):
            try:
                plan_payload = json.loads(content_bytes)
                normalized = normalize_plan_response(plan_payload)
            except (ValueError, UnicodeError, TrainingValidationError) as exc:
                return JSONResponse(
                    {
                        "error": str(exc)
                        if isinstance(exc, TrainingValidationError)
                        else "Invalid training plan response"
                    },
                    status_code=502,
                )
            content_bytes = json.dumps(normalized.to_dict()).encode("utf-8")
            res_headers["content-type"] = "application/json"

        if target_path == "/api/stats" and upstream_res.status_code == 200:
            with contextlib.suppress(ValueError, TypeError):
                stats_data = json.loads(content_bytes)
                if isinstance(stats_data, dict):
                    gpus = await deps.telemetry.get_gpus()
                    cpu = deps.telemetry.get_cpu()
                    deps.telemetry.enrich_stats(stats_data, gpus, cpu)
                    content_bytes = json.dumps(stats_data).encode("utf-8")
                    res_headers["content-type"] = "application/json"

        resp = Response(
            content=content_bytes,
            status_code=upstream_res.status_code,
            headers=res_headers,
        )
        append_upstream_cookies(resp, upstream_res)
        return resp

    return proxy_api
