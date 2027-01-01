"""Gateway REST and coalesced SSE routes for fast parallel batch image prep (/api/v1/prep/*)."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncGenerator, Awaitable, Callable

import httpx2 as httpx
from pydantic import ValidationError
from starlette.requests import Request
from starlette.responses import JSONResponse, Response, StreamingResponse

from podling.core.settings import load_backend_config
from podling.domains.datasets.models import DatasetDomainError
from podling.domains.prep import PrepDomainError, StartPrepBatch

from ..dependencies import GatewayDependencies
from ..middleware.session import forwarded_headers, send_stateless

TERMINAL_STATES = frozenset({"complete", "cancelled", "error"})


async def _check_auth(deps: GatewayDependencies, request: Request) -> Response | None:
    try:
        auth_check = await send_stateless(
            deps.upstream_http, "GET", "/api/state", forwarded_headers(request)
        )
    except httpx.HTTPError:
        return JSONResponse({"error": "Upstream Fizgig unavailable"}, status_code=502)
    if auth_check.status_code in {401, 403}:
        return JSONResponse(
            {"error": "Authentication required"}, status_code=auth_check.status_code
        )
    if not auth_check.is_success:
        return JSONResponse(
            {"error": "Fizgig authentication unavailable"}, status_code=502
        )
    return None


def build_prep_api_handler(
    deps: GatewayDependencies,
) -> Callable[[Request], Awaitable[Response]]:
    async def prep_api(request: Request) -> Response:
        auth_err = await _check_auth(deps, request)
        if auth_err is not None:
            return auth_err
        jobs = deps.prep_jobs
        if jobs is None:
            return JSONResponse(
                {"error": "Batch preparation service unavailable"}, status_code=503
            )

        action = request.path_params.get("action", "")
        job_id = request.path_params.get("job", "")

        if action == "latest":
            latest = jobs.get_latest()
            return JSONResponse(
                {"job": latest, "detector_available": jobs.detector_available()}
            )

        if action == "start":
            try:
                raw = await request.json()
            except ValueError:
                return JSONResponse({"error": "Invalid JSON body"}, status_code=400)
            if not isinstance(raw, dict):
                return JSONResponse(
                    {"error": "Invalid prep request: expected JSON object"},
                    status_code=422,
                )
            merged_raw = {**load_backend_config().prep.model_dump(), **raw}
            try:
                req = StartPrepBatch.model_validate(merged_raw)
            except ValidationError as exc:
                return JSONResponse(
                    {"error": f"Invalid prep request: {exc.errors()[0]['msg']}"},
                    status_code=422,
                )
            try:
                snapshot = jobs.start_batch(req)
            except (PrepDomainError, DatasetDomainError) as exc:
                msg = str(exc)
                status = 409 if "already running" in msg.lower() else 400
                return JSONResponse({"error": msg}, status_code=status)
            return JSONResponse(snapshot, status_code=202)

        if action == "status":
            snap = jobs.get_job(job_id)
            if snap is None:
                return JSONResponse({"error": "Prep job not found"}, status_code=404)
            return JSONResponse(snap)

        if action == "cancel":
            if jobs.get_job(job_id) is None:
                return JSONResponse({"error": "Prep job not found"}, status_code=404)
            cancelled = jobs.cancel(job_id)
            return JSONResponse({"cancelled": cancelled}, status_code=202)

        if action == "events":
            q = jobs.subscribe(job_id)
            if q is None:
                return JSONResponse({"error": "Prep job not found"}, status_code=404)

            async def event_stream() -> AsyncGenerator[bytes]:
                try:
                    while True:
                        try:
                            payload = await asyncio.wait_for(q.get(), timeout=15.0)
                        except TimeoutError:
                            yield b": keepalive\n\n"
                            continue
                        data = json.dumps(payload)
                        yield f"event: status\ndata: {data}\n\n".encode()
                        if payload.get("status") in TERMINAL_STATES:
                            break
                finally:
                    jobs.unsubscribe(job_id, q)

            return StreamingResponse(
                event_stream(),
                media_type="text/event-stream",
                headers={
                    "cache-control": "no-cache",
                    "x-accel-buffering": "no",
                },
            )

        return JSONResponse({"error": "Unknown prep action"}, status_code=404)

    return prep_api
