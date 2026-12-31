"""Static SPA asset serving and per-response CSRF meta injection."""

from __future__ import annotations

from collections.abc import Awaitable, Callable

import httpx2 as httpx
from starlette.requests import Request
from starlette.responses import FileResponse, HTMLResponse, JSONResponse, Response

from ..dependencies import GatewayDependencies
from ..middleware.session import TOKEN_META_RE, append_upstream_cookies, send_stateless


def build_spa_handler(
    deps: GatewayDependencies,
) -> Callable[[Request], Awaitable[Response]]:
    async def serve_spa(request: Request) -> Response:
        rel_path = request.url.path.lstrip("/")
        if rel_path:
            candidate = (deps.resolved_dist / rel_path).resolve()
            if (
                candidate.is_relative_to(deps.resolved_dist)
                and candidate != deps.resolved_dist
                and candidate.is_file()
            ):
                cache_header = (
                    "public, max-age=31536000, immutable"
                    if rel_path.startswith("assets/")
                    else "no-cache"
                )
                return FileResponse(candidate, headers={"Cache-Control": cache_header})

        if not deps.index_file.is_file():
            return JSONResponse({"error": "WebUI assets not found"}, status_code=500)

        html = deps.index_file.read_text(encoding="utf-8")
        upstream_root: httpx.Response | None = None
        try:
            upstream_root = await send_stateless(
                deps.upstream_http,
                "GET",
                "/",
                {
                    "Accept": "text/html",
                    **(
                        {"Cookie": request.headers["cookie"]}
                        if "cookie" in request.headers
                        else {}
                    ),
                },
            )
            match = TOKEN_META_RE.search(upstream_root.text)
            if match:
                token = match.group(1)
                meta_tag = f'<meta name="fizgig-token" content="{token}" />'
                if "</head>" in html:
                    html = html.replace("</head>", f"  {meta_tag}\n  </head>", 1)
                else:
                    html = meta_tag + html
        except httpx.HTTPError:
            pass

        resp = HTMLResponse(html, headers={"Cache-Control": "no-cache"})
        if upstream_root is not None:
            append_upstream_cookies(resp, upstream_root)
        return resp

    return serve_spa
