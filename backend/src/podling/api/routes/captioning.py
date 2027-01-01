"""Dataset caption job API route handler."""

from __future__ import annotations

import hmac
import json
from collections.abc import AsyncGenerator, Awaitable, Callable

import httpx2 as httpx
from pydantic import ValidationError
from starlette.requests import Request
from starlette.responses import JSONResponse, Response, StreamingResponse

from podling.domains.captioning.models import (
    ApplyJob,
    CaptionJobError,
    ResumeJob,
    StartJob,
)

from ..dependencies import GatewayDependencies
from ..middleware.session import TOKEN_META_RE, forwarded_headers, send_stateless


def build_caption_api_handler(
    deps: GatewayDependencies,
) -> Callable[[Request], Awaitable[Response]]:
    async def caption_api(request: Request) -> Response:
        action = request.path_params["action"]
        try:
            headers = forwarded_headers(request)
            auth = await send_stateless(
                deps.upstream_http, "GET", "/api/state", headers
            )
            if not auth.is_success:
                return JSONResponse(
                    {"error": "Fizgig authentication unavailable"},
                    status_code=auth.status_code,
                )
            if deps.caption_jobs is None:
                raise CaptionJobError("Dataset captioning is not configured", 503)
            job = request.path_params.get("job", "")
            if request.method == "GET":
                if action == "options":
                    return JSONResponse(deps.caption_jobs.options())
                if action == "latest":
                    return JSONResponse(
                        {
                            "job": deps.caption_jobs.latest(
                                request.query_params.get("folder", "")
                            )
                        }
                    )
                if action == "status":
                    return JSONResponse(deps.caption_jobs.status(job))
                if action == "images":
                    filter_mode = request.query_params.get("filter", "all")
                    try:
                        limit = int(request.query_params.get("limit", "50"))
                        offset = int(request.query_params.get("offset", "0"))
                    except ValueError:
                        raise CaptionJobError(
                            "limit and offset must be integers"
                        ) from None
                    return JSONResponse(
                        deps.caption_jobs.images(
                            job,
                            filter_mode=filter_mode,
                            limit=limit,
                            offset=offset,
                        )
                    )
                if action == "events":
                    # Validate existence and return JSON 404 before opening the SSE stream.
                    deps.caption_jobs.status(job)
                    jobs = deps.caption_jobs

                    async def _event_stream() -> AsyncGenerator[str]:
                        async for snapshot in jobs.subscribe(job):
                            yield f"event: status\ndata: {json.dumps(snapshot)}\n\n"

                    return StreamingResponse(
                        _event_stream(),
                        media_type="text/event-stream",
                        headers={
                            "Cache-Control": "no-cache, no-transform",
                            "X-Accel-Buffering": "no",
                        },
                    )
            if request.method == "POST":
                if (
                    request.headers.get("content-type", "").split(";")[0]
                    != "application/json"
                ):
                    raise CaptionJobError("Expected a JSON request", 415)
                page = await send_stateless(deps.upstream_http, "GET", "/", headers)
                match = TOKEN_META_RE.search(page.text) if page.is_success else None
                token = headers.get("x-fizgig-token", "")
                if not match or not hmac.compare_digest(
                    token.encode(), match.group(1).encode()
                ):
                    raise CaptionJobError("Invalid Fizgig request token", 403)
                payload = bytearray()
                async for chunk in request.stream():
                    payload.extend(chunk)
                    if len(payload) > 8192:
                        raise CaptionJobError("Caption request is too large", 413)
                if action == "start":
                    data = StartJob.model_validate_json(payload)
                    return JSONResponse(deps.caption_jobs.start(data), status_code=202)
                if action == "cancel":
                    deps.caption_jobs.cancel(job)
                    return JSONResponse({"cancelled": True}, status_code=202)
                if action == "resume":
                    resume_data = (
                        ResumeJob.model_validate_json(payload)
                        if payload.strip()
                        else ResumeJob()
                    )
                    return JSONResponse(
                        deps.caption_jobs.resume(job, resume_data), status_code=202
                    )
                if action == "apply":
                    data = ApplyJob.model_validate_json(payload)
                    return JSONResponse(deps.caption_jobs.apply(job, data.variant))
            raise CaptionJobError("Unknown caption operation", 404)
        except CaptionJobError as exc:
            return JSONResponse({"error": str(exc)}, status_code=exc.status)
        except ValidationError as exc:
            return JSONResponse(
                {"error": f"Invalid caption request: {exc.errors()[0]['msg']}"},
                status_code=422,
            )
        except httpx.HTTPError:
            return JSONResponse(
                {"error": "Upstream Fizgig unavailable"}, status_code=502
            )

    return caption_api
