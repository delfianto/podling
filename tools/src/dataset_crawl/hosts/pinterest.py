"""Pinterest public search and board discovery via web resource endpoints."""

from __future__ import annotations

import json
from collections.abc import Iterable, Iterator
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any
from urllib.parse import quote_plus, urlparse

from dataset_core.config import PrepConfig, load_config
from dataset_core.paths import DatasetPrepError, allowed_roots_scope

from ..collector import CrawlRunner
from ..http import CrawlHttpClient, CrawlHttpError, HttpTransport
from ..models import CrawlMediaItem, CrawlResult
from ..staging import CrawlStaging

_PINTEREST_VIDEO_SUFFIXES = frozenset({".mp4", ".webm", ".mov"})


def _headers(referer: str, handler: str) -> dict[str, str]:
    return {
        "Accept": "application/json, text/javascript, */*; q=0.01",
        "X-Requested-With": "XMLHttpRequest",
        "X-Pinterest-AppState": "active",
        "X-Pinterest-PWS-Handler": handler,
        "Referer": referer,
    }


def _resource_url(base_url: str, resource: str) -> str:
    return f"{base_url.rstrip('/')}/resource/{resource}/get/"


def _resource_call(
    client: CrawlHttpClient,
    base_url: str,
    resource: str,
    options: dict[str, Any],
    *,
    source_url: str,
    headers: dict[str, str],
) -> dict[str, Any]:
    payload = json.dumps({"options": options, "context": {}}, separators=(",", ":"))
    response = client.get_json(
        _resource_url(base_url, resource),
        params={"source_url": source_url, "data": payload},
        headers=headers,
    )
    if not isinstance(response, dict):
        raise CrawlHttpError(f"Unexpected Pinterest {resource} response")
    resource_response = response.get("resource_response")
    if not isinstance(resource_response, dict):
        raise CrawlHttpError(f"Pinterest {resource} response missing resource_response")
    error = resource_response.get("error")
    if error:
        raise CrawlHttpError(f"Pinterest {resource} error: {error}")
    return resource_response


def _int_or_none(value: Any) -> int | None:
    if isinstance(value, bool):
        return None
    if isinstance(value, int):
        return value if value > 0 else None
    if isinstance(value, float):
        return int(value) if value > 0 else None
    if isinstance(value, str) and value.strip().isdigit():
        parsed = int(value.strip())
        return parsed if parsed > 0 else None
    return None


def _created_iso(raw: Any) -> str:
    if not isinstance(raw, str) or not raw.strip():
        return ""
    try:
        parsed = parsedate_to_datetime(raw)
    except (TypeError, ValueError):
        return ""
    return parsed.isoformat(timespec="seconds")


def _select_image(
    images: object,
) -> tuple[str, int | None, int | None] | None:
    if not isinstance(images, dict):
        return None
    best: tuple[int, str, int | None, int | None] | None = None
    for key, spec in images.items():
        if not isinstance(spec, dict):
            continue
        url = str(spec.get("url") or "")
        if not url.startswith(("http://", "https://")):
            continue
        width = _int_or_none(spec.get("width"))
        height = _int_or_none(spec.get("height"))
        area = (width or 0) * (height or 0)
        if str(key) == "orig":
            area = 10**12 + area
        if best is None or area > best[0]:
            best = (area, url, width, height)
    if best is None:
        return None
    return best[1], best[2], best[3]


def _select_video(
    videos: object,
) -> tuple[str, str, int | None, int | None] | None:
    if not isinstance(videos, dict):
        return None
    video_list = videos.get("video_list")
    if not isinstance(video_list, dict):
        return None
    direct: list[tuple[int, str, str, int | None, int | None]] = []
    hls: list[tuple[int, str, str, int | None, int | None]] = []
    for spec in video_list.values():
        if not isinstance(spec, dict):
            continue
        url = str(spec.get("url") or "")
        if not url.startswith(("http://", "https://")):
            continue
        path_suffix = Path(urlparse(url).path).suffix.lower()
        width = _int_or_none(spec.get("width"))
        height = _int_or_none(spec.get("height"))
        area = (width or 0) * (height or 0)
        if path_suffix in _PINTEREST_VIDEO_SUFFIXES:
            direct.append((area, url, path_suffix, width, height))
        elif path_suffix == ".m3u8":
            hls.append((area, url, ".mp4", width, height))
    chosen = direct or hls
    if not chosen:
        return None
    chosen.sort(key=lambda entry: entry[0], reverse=True)
    _area, url, ext, width, height = chosen[0]
    return url, ext, width, height


def _pin_to_media(pin: object) -> CrawlMediaItem | None:
    if not isinstance(pin, dict):
        return None
    if pin.get("is_promoted") is True or pin.get("promoted_is_lead_ad") is True:
        return None
    pin_id = str(pin.get("id") or "").strip()
    if not pin_id:
        return None
    pin_type = str(pin.get("type") or "pin")
    if pin_type not in {"pin", ""}:
        return None
    author = ""
    pinner = pin.get("pinner")
    if isinstance(pinner, dict):
        author = str(pinner.get("username") or pinner.get("full_name") or "")
    title = str(
        pin.get("title") or pin.get("grid_title") or pin.get("description") or ""
    ).strip()
    date = _created_iso(pin.get("created_at"))
    page_url = f"https://www.pinterest.com/pin/{pin_id}/"

    video = _select_video(pin.get("videos"))
    if video is not None:
        url, ext, width, height = video
        return CrawlMediaItem(
            platform="pinterest",
            kind="video",
            source_url=url,
            post_id=pin_id,
            page_url=page_url,
            title=title,
            author=author,
            date=date,
            width=width,
            height=height,
            ext=ext,
            index=0,
        )

    image = _select_image(pin.get("images"))
    if image is None:
        return None
    url, width, height = image
    ext = Path(urlparse(url).path).suffix.lower() or ".jpg"
    return CrawlMediaItem(
        platform="pinterest",
        kind="image",
        source_url=url,
        post_id=pin_id,
        page_url=page_url,
        title=title,
        author=author,
        date=date,
        width=width,
        height=height,
        ext=ext,
        index=0,
    )


def _iter_search(
    client: CrawlHttpClient,
    base_url: str,
    query: str,
) -> Iterator[CrawlMediaItem]:
    source_url = f"/search/pins/?q={quote_plus(query)}&rs=typed"
    referer = f"{base_url.rstrip('/')}{source_url}"
    headers = _headers(referer, "www/search/[type].js")
    base_options: dict[str, Any] = {
        "query": query,
        "scope": "pins",
        "rs": "typed",
        "page_size": 250,
    }
    bookmark: str | None = None
    seen_ids: set[str] = set()
    while True:
        options = dict(base_options)
        if bookmark:
            options["bookmarks"] = [bookmark]
        resource_response = _resource_call(
            client,
            base_url,
            "BaseSearchResource",
            options,
            source_url=source_url,
            headers=headers,
        )
        data = resource_response.get("data")
        results: object = None
        if isinstance(data, dict):
            results = data.get("results")
        elif isinstance(data, list):
            results = data
        if not isinstance(results, list) or not results:
            break
        for pin in results:
            item = _pin_to_media(pin)
            if item is None or item.post_id in seen_ids:
                continue
            seen_ids.add(item.post_id)
            yield item
        next_bookmark = resource_response.get("bookmark")
        if not isinstance(next_bookmark, str) or not next_bookmark:
            break
        if next_bookmark == bookmark:
            break
        bookmark = next_bookmark


def _parse_board_reference(board: str) -> tuple[str, str]:
    raw = board.strip()
    if not raw:
        raise DatasetPrepError("Pinterest board reference must not be empty")
    parsed = urlparse(
        raw if "://" in raw else f"https://www.pinterest.com/{raw.lstrip('/')}"
    )
    parts = [part for part in parsed.path.split("/") if part]
    if len(parts) < 2:
        raise DatasetPrepError(
            "Pinterest board must be 'username/board-slug' or a board URL"
        )
    return parts[0], parts[1]


def _iter_board(
    client: CrawlHttpClient,
    base_url: str,
    board: str,
) -> Iterator[CrawlMediaItem]:
    username, slug = _parse_board_reference(board)
    source_url = f"/{username}/{slug}/"
    referer = f"{base_url.rstrip('/')}{source_url}"
    headers = _headers(referer, "www/[username]/[slug].js")
    board_response = _resource_call(
        client,
        base_url,
        "BoardResource",
        {"field_set_key": "detailed", "slug": slug, "username": username},
        source_url=source_url,
        headers=headers,
    )
    board_data = board_response.get("data")
    if not isinstance(board_data, dict):
        raise CrawlHttpError("Pinterest BoardResource response missing board data")
    board_id = str(board_data.get("id") or "").strip()
    if not board_id:
        raise CrawlHttpError("Pinterest board response missing id")

    base_options: dict[str, Any] = {"board_id": board_id, "page_size": 250}
    bookmark: str | None = None
    seen_ids: set[str] = set()
    while True:
        options = dict(base_options)
        if bookmark:
            options["bookmarks"] = [bookmark]
        resource_response = _resource_call(
            client,
            base_url,
            "BoardFeedResource",
            options,
            source_url=source_url,
            headers=headers,
        )
        data = resource_response.get("data")
        results: list[Any] = []
        if isinstance(data, list):
            results = data
        elif isinstance(data, dict):
            nested = data.get("results") or data.get("pins")
            if isinstance(nested, list):
                results = nested
        if not results:
            break
        for pin in results:
            item = _pin_to_media(pin)
            if item is None or item.post_id in seen_ids:
                continue
            seen_ids.add(item.post_id)
            yield item
        next_bookmark = resource_response.get("bookmark")
        if not isinstance(next_bookmark, str) or not next_bookmark:
            break
        if next_bookmark == bookmark:
            break
        bookmark = next_bookmark


def crawl_pinterest(
    intake_root: str | Path,
    slug: str,
    *,
    query: str | None = None,
    board: str | None = None,
    limit: int | None = None,
    dry_run: bool = True,
    config: PrepConfig | None = None,
    http: CrawlHttpClient | None = None,
    transport: HttpTransport | None = None,
) -> CrawlResult:
    """Discover and stage public Pinterest pins into `<intake_root>/<slug>`."""
    clean_query = query.strip() if query and query.strip() else None
    clean_board = board.strip() if board and board.strip() else None
    if not clean_query and not clean_board:
        raise DatasetPrepError(
            "Pinterest crawl requires at least one of query or board"
        )
    cfg = config or load_config()
    effective_limit = limit if limit is not None else cfg.crawl.max_items
    if effective_limit <= 0:
        raise DatasetPrepError("limit must be positive")

    client = http or CrawlHttpClient(
        transport=transport,
        user_agent=cfg.crawl.user_agent,
        timeout=cfg.crawl.timeout_seconds,
        request_delay_seconds=cfg.crawl.request_delay_seconds,
        max_download_bytes=cfg.crawl.max_download_bytes,
        max_retries=cfg.crawl.max_retries,
    )
    label_parts = ["pinterest"]
    if clean_query:
        label_parts.append(f"q={clean_query}")
    if clean_board:
        label_parts.append(f"board={clean_board}")
    query_label = " ".join(label_parts)

    with allowed_roots_scope(cfg.paths.allowed_roots):
        staging = CrawlStaging(intake_root, slug)
    runner = CrawlRunner(
        staging=staging,
        client=client,
        platform="pinterest",
        query_label=query_label,
        query_params={"query": clean_query, "board": clean_board},
        dry_run=dry_run,
        lowres_short_side=cfg.crawl.lowres_short_side,
        limit=effective_limit,
    )

    iterators: list[Iterator[CrawlMediaItem]] = []
    if clean_query:
        iterators.append(
            _iter_search(client, cfg.crawl.pinterest_base_url, clean_query)
        )
    if clean_board:
        iterators.append(_iter_board(client, cfg.crawl.pinterest_base_url, clean_board))
    items: Iterable[CrawlMediaItem]
    if len(iterators) == 1:
        items = iterators[0]
    else:
        items = (item for iterator in iterators for item in iterator)

    return runner.run(items)
