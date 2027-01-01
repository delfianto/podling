"""Reddit media discovery via public JSON endpoints or the PullPush archive API."""

from __future__ import annotations

import html
import itertools
import time
from collections.abc import Iterable, Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal
from urllib.parse import quote, unquote, urlparse

from dataset_core.config import PrepConfig, load_config
from dataset_core.paths import DatasetPrepError, allowed_roots_scope

from ..collector import CrawlRunner
from ..http import CrawlHttpClient, CrawlHttpError, HttpTransport
from ..models import CrawlMediaItem, CrawlResult
from ..staging import CrawlStaging

RedditBackend = Literal["auto", "reddit", "pullpush"]

_IMAGE_SUFFIXES = frozenset({".jpg", ".jpeg", ".png", ".webp", ".avif"})
_VIDEO_SUFFIXES = frozenset({".mp4", ".webm", ".mov", ".mkv", ".m4v"})
_SORT_VALUES = frozenset({"relevance", "hot", "new", "top", "rising", "comments"})
_TIMEFRAMES = frozenset({"hour", "day", "week", "month", "year", "all"})
_TIMEFRAME_SECONDS = {
    "hour": 3600,
    "day": 86400,
    "week": 7 * 86400,
    "month": 30 * 86400,
    "year": 365 * 86400,
}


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


def _mime_ext(mime: str) -> str:
    subtype = mime.split("/", 1)[-1].split(";", 1)[0].strip().lower()
    if subtype in {"jpeg", "pjpeg", "jpg"}:
        return ".jpg"
    if subtype in {"png", "webp", "gif", "avif"}:
        return f".{subtype}"
    return ".jpg"


def _created_iso(raw: Any) -> str:
    try:
        timestamp = float(raw)
    except (TypeError, ValueError):
        return ""
    if timestamp <= 0:
        return ""
    return datetime.fromtimestamp(timestamp, tz=UTC).isoformat(timespec="seconds")


def _post_page_url(post: dict[str, Any]) -> str:
    permalink = str(post.get("permalink") or "").strip()
    if permalink.startswith(("http://", "https://")):
        return permalink
    if permalink:
        return "https://www.reddit.com" + (
            permalink if permalink.startswith("/") else f"/{permalink}"
        )
    post_id = str(post.get("id") or "")
    return f"https://www.reddit.com/comments/{post_id}" if post_id else ""


def _make_item(
    post: dict[str, Any],
    page_url: str,
    *,
    kind: Literal["image", "video"],
    source_url: str,
    ext: str,
    width: int | None = None,
    height: int | None = None,
    index: int = 0,
    fallback_urls: list[str] | None = None,
) -> CrawlMediaItem:
    return CrawlMediaItem.model_validate(
        {
            "platform": "reddit",
            "kind": kind,
            "source_url": source_url,
            "post_id": str(post.get("id") or ""),
            "page_url": page_url,
            "title": str(post.get("title") or ""),
            "author": str(post.get("author") or ""),
            "date": _created_iso(post.get("created_utc")),
            "width": width,
            "height": height,
            "ext": ext,
            "index": index,
            "fallback_urls": fallback_urls or [],
        }
    )


def _preview_source(post: dict[str, Any]) -> tuple[str, int | None, int | None]:
    preview = post.get("preview")
    if not isinstance(preview, dict):
        return "", None, None
    images = preview.get("images")
    if not isinstance(images, list) or not images:
        return "", None, None
    first = images[0]
    if not isinstance(first, dict):
        return "", None, None
    source = first.get("source")
    if not isinstance(source, dict):
        return "", None, None
    url = html.unescape(str(source.get("url") or ""))
    if not url.startswith(("http://", "https://")):
        return "", None, None
    return url, _int_or_none(source.get("width")), _int_or_none(source.get("height"))


def _extract_gallery(post: dict[str, Any], page_url: str) -> list[CrawlMediaItem]:
    metadata = post.get("media_metadata")
    if not isinstance(metadata, dict):
        return []
    order: list[str] = []
    gallery_data = post.get("gallery_data")
    if isinstance(gallery_data, dict):
        items = gallery_data.get("items")
        if isinstance(items, list):
            for entry in items:
                if isinstance(entry, dict) and entry.get("media_id"):
                    order.append(str(entry["media_id"]))
    if not order:
        order = [str(key) for key in metadata]
    results: list[CrawlMediaItem] = []
    for media_id in order:
        meta = metadata.get(media_id)
        if not isinstance(meta, dict):
            continue
        mime = str(meta.get("m") or "")
        if not mime.startswith("image/"):
            continue
        if str(meta.get("status") or "valid") != "valid":
            continue
        ext = _mime_ext(mime)
        source_data = meta.get("s")
        width: int | None = None
        height: int | None = None
        fallback_urls: list[str] = []
        if isinstance(source_data, dict):
            width = _int_or_none(source_data.get("x"))
            height = _int_or_none(source_data.get("y"))
            raw_u = source_data.get("u")
            if raw_u:
                fallback = html.unescape(str(raw_u))
                if fallback.startswith(("http://", "https://")):
                    fallback_urls.append(fallback)
        results.append(
            _make_item(
                post,
                page_url,
                kind="image",
                source_url=f"https://i.redd.it/{media_id}{ext}",
                ext=ext,
                width=width,
                height=height,
                index=len(results),
                fallback_urls=fallback_urls,
            )
        )
    return results


def _extract_video(post: dict[str, Any], page_url: str) -> list[CrawlMediaItem]:
    for container_key in ("secure_media", "media"):
        container = post.get(container_key)
        if not isinstance(container, dict):
            continue
        video = container.get("reddit_video")
        if not isinstance(video, dict):
            continue
        fallback_url = html.unescape(str(video.get("fallback_url") or ""))
        hls_url = html.unescape(str(video.get("hls_url") or ""))
        url = fallback_url or hls_url
        if not url.startswith(("http://", "https://")):
            continue
        return [
            _make_item(
                post,
                page_url,
                kind="video",
                source_url=url,
                ext=".mp4",
                width=_int_or_none(video.get("width")),
                height=_int_or_none(video.get("height")),
                index=0,
            )
        ]
    return []


def _extract_direct(post: dict[str, Any], page_url: str) -> list[CrawlMediaItem]:
    preview_url, preview_w, preview_h = _preview_source(post)
    candidates: list[str] = []
    for key in ("url_overridden_by_dest", "url"):
        raw = post.get(key)
        if isinstance(raw, str) and raw.strip():
            candidates.append(html.unescape(raw.strip()))
    seen: set[str] = set()
    for url in candidates:
        if url in seen or not url.startswith(("http://", "https://")):
            continue
        seen.add(url)
        parsed = urlparse(url)
        suffix = Path(unquote(parsed.path)).suffix.lower()
        if suffix in _IMAGE_SUFFIXES:
            return [
                _make_item(
                    post,
                    page_url,
                    kind="image",
                    source_url=url,
                    ext=suffix,
                    width=preview_w,
                    height=preview_h,
                    index=0,
                )
            ]
        if suffix in _VIDEO_SUFFIXES:
            return [
                _make_item(
                    post,
                    page_url,
                    kind="video",
                    source_url=url,
                    ext=suffix,
                    index=0,
                )
            ]
        if suffix == ".gif":
            return [
                _make_item(
                    post,
                    page_url,
                    kind="video",
                    source_url=url,
                    ext=".gif",
                    index=0,
                )
            ]
    if preview_url:
        suffix = Path(unquote(urlparse(preview_url).path)).suffix.lower()
        if suffix in _IMAGE_SUFFIXES:
            return [
                _make_item(
                    post,
                    page_url,
                    kind="image",
                    source_url=preview_url,
                    ext=suffix,
                    width=preview_w,
                    height=preview_h,
                    index=0,
                )
            ]
    return []


def extract_post_media(
    post: dict[str, Any], *, _depth: int = 0
) -> list[CrawlMediaItem]:
    """Extract media candidates from one Reddit post JSON object."""
    page_url = _post_page_url(post)
    items: list[CrawlMediaItem] = []
    if post.get("is_gallery") or post.get("media_metadata"):
        items = _extract_gallery(post, page_url)
    if not items:
        items = _extract_video(post, page_url)
    if not items:
        items = _extract_direct(post, page_url)
    if not items and _depth == 0:
        crossposts = post.get("crosspost_parent_list")
        if (
            isinstance(crossposts, list)
            and crossposts
            and isinstance(crossposts[0], dict)
        ):
            items = extract_post_media(crossposts[0], _depth=1)

    deduped: list[CrawlMediaItem] = []
    seen_urls: set[str] = set()
    for item in items:
        if item.source_url in seen_urls:
            continue
        seen_urls.add(item.source_url)
        deduped.append(item.model_copy(update={"index": len(deduped)}))
    return deduped


def _iter_reddit_json(
    client: CrawlHttpClient,
    base_url: str,
    *,
    subreddit: str | None,
    query: str | None,
    user: str | None,
    sort: str,
    timeframe: str,
    include_nsfw: bool,
    title_contains: str | None,
) -> Iterator[CrawlMediaItem]:
    base = base_url.rstrip("/")
    params: dict[str, str] = {
        "limit": "100",
        "raw_json": "1",
        "t": timeframe,
    }
    if subreddit:
        sub = quote(subreddit.strip().strip("/"), safe="")
        if query:
            path = f"/r/{sub}/search.json"
            params.update(
                {"q": query, "restrict_sr": "1", "sort": sort, "type": "link"}
            )
            if include_nsfw:
                params["include_over_18"] = "on"
        else:
            listing_sort = sort if sort in {"hot", "new", "top", "rising"} else "top"
            path = f"/r/{sub}/{listing_sort}.json"
    elif user and not query:
        path = f"/user/{quote(user.strip().strip('/'), safe='')}/submitted.json"
        params["sort"] = sort if sort in {"hot", "new", "top"} else "top"
    else:
        path = "/search.json"
        search_query = query or ""
        if user:
            search_query = f"author:{user.strip()} {search_query}".strip()
        params.update({"q": search_query, "sort": sort, "type": "link"})
        if include_nsfw:
            params["include_over_18"] = "on"

    after: str | None = None
    seen_posts: set[str] = set()
    while True:
        page_params = dict(params)
        if after:
            page_params["after"] = after
        payload = client.get_json(base + path, params=page_params)
        if not isinstance(payload, dict):
            raise CrawlHttpError(f"Unexpected Reddit JSON payload from {path}")
        data = payload.get("data")
        if not isinstance(data, dict):
            raise CrawlHttpError(f"Reddit response missing data object from {path}")
        children = data.get("children")
        if not isinstance(children, list):
            children = []
        for child in children:
            if not isinstance(child, dict):
                continue
            post = child.get("data")
            if not isinstance(post, dict):
                continue
            post_id = str(post.get("id") or "")
            if post_id and post_id in seen_posts:
                continue
            if post_id:
                seen_posts.add(post_id)
            if (
                title_contains
                and title_contains.casefold()
                not in str(post.get("title") or "").casefold()
            ):
                continue
            yield from extract_post_media(post)
        next_after = data.get("after")
        if not children or not isinstance(next_after, str) or not next_after:
            break
        after = next_after


def _iter_pullpush(
    client: CrawlHttpClient,
    base_url: str,
    *,
    subreddit: str | None,
    query: str | None,
    user: str | None,
    sort: str,
    timeframe: str,
    title_contains: str | None,
) -> Iterator[CrawlMediaItem]:
    endpoint = f"{base_url.rstrip('/')}/reddit/search/submission/"
    params: dict[str, str] = {"size": "100", "sort": "desc"}
    if sort in {"top", "relevance"}:
        params["sort_type"] = "score"
    elif sort == "comments":
        params["sort_type"] = "num_comments"
    else:
        params["sort_type"] = "created_utc"
    if subreddit:
        params["subreddit"] = subreddit.strip().strip("/")
    if query:
        params["q"] = query
    if user:
        params["author"] = user.strip()
    if timeframe in _TIMEFRAME_SECONDS:
        params["after"] = str(int(time.time() - _TIMEFRAME_SECONDS[timeframe]))

    before: int | None = None
    seen_posts: set[str] = set()
    while True:
        page_params = dict(params)
        if before is not None:
            page_params["before"] = str(before)
        payload = client.get_json(endpoint, params=page_params)
        if not isinstance(payload, dict):
            raise CrawlHttpError("Unexpected PullPush payload")
        error = payload.get("error")
        if error:
            raise CrawlHttpError(f"PullPush API error: {error}")
        posts = payload.get("data")
        if not isinstance(posts, list):
            raise CrawlHttpError("PullPush response missing data list")
        if not posts:
            break
        new_posts = 0
        oldest: float | None = None
        for post in posts:
            if not isinstance(post, dict):
                continue
            post_id = str(post.get("id") or "")
            if post_id and post_id in seen_posts:
                continue
            if post_id:
                seen_posts.add(post_id)
            new_posts += 1
            created = post.get("created_utc")
            if (
                isinstance(created, (int, float))
                and not isinstance(created, bool)
                and (oldest is None or created < oldest)
            ):
                oldest = float(created)
            if (
                title_contains
                and title_contains.casefold()
                not in str(post.get("title") or "").casefold()
            ):
                continue
            yield from extract_post_media(post)
        if len(posts) < 100 or new_posts == 0 or oldest is None:
            break
        next_before = int(oldest)
        if before is not None and next_before >= before:
            break
        before = next_before


def crawl_reddit(
    intake_root: str | Path,
    slug: str,
    *,
    query: str | None = None,
    subreddit: str | None = None,
    user: str | None = None,
    sort: str = "top",
    timeframe: str = "all",
    limit: int | None = None,
    include_nsfw: bool = True,
    title_contains: str | None = None,
    backend: RedditBackend | None = None,
    dry_run: bool = True,
    config: PrepConfig | None = None,
    http: CrawlHttpClient | None = None,
    transport: HttpTransport | None = None,
) -> CrawlResult:
    """Discover and stage public Reddit media into `<intake_root>/<slug>`."""
    clean_query = query.strip() if query and query.strip() else None
    clean_subreddit = (
        subreddit.strip().strip("/")
        if subreddit and subreddit.strip().strip("/")
        else None
    )
    clean_user = (
        user.strip().strip("/").removeprefix("u/").removeprefix("user/")
        if user and user.strip()
        else None
    )
    clean_user = clean_user or None
    clean_title = (
        title_contains.strip() if title_contains and title_contains.strip() else None
    )
    if not any((clean_query, clean_subreddit, clean_user)):
        raise DatasetPrepError(
            "Reddit crawl requires at least one of query, subreddit, or user"
        )
    if sort not in _SORT_VALUES:
        raise DatasetPrepError(
            f"Unsupported Reddit sort {sort!r}; choose one of "
            f"{', '.join(sorted(_SORT_VALUES))}"
        )
    if timeframe not in _TIMEFRAMES:
        raise DatasetPrepError(
            f"Unsupported Reddit timeframe {timeframe!r}; choose one of "
            f"{', '.join(sorted(_TIMEFRAMES))}"
        )

    cfg = config or load_config()
    selected_backend: RedditBackend = backend or cfg.crawl.reddit_backend
    if selected_backend not in {"auto", "reddit", "pullpush"}:
        raise DatasetPrepError(
            f"Unsupported Reddit backend {selected_backend!r}; choose auto, reddit, or pullpush"
        )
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
    label_parts = ["reddit"]
    if clean_subreddit:
        label_parts.append(f"r/{clean_subreddit}")
    if clean_user:
        label_parts.append(f"u/{clean_user}")
    if clean_query:
        label_parts.append(f"q={clean_query}")
    if clean_title:
        label_parts.append(f"title~={clean_title}")
    label_parts.append(f"sort={sort}")
    label_parts.append(f"t={timeframe}")
    query_label = " ".join(label_parts)

    with allowed_roots_scope(cfg.paths.allowed_roots):
        staging = CrawlStaging(intake_root, slug)
    runner = CrawlRunner(
        staging=staging,
        client=client,
        platform="reddit",
        query_label=query_label,
        query_params={
            "query": clean_query,
            "subreddit": clean_subreddit,
            "user": clean_user,
            "sort": sort,
            "timeframe": timeframe,
            "include_nsfw": include_nsfw,
            "title_contains": clean_title,
            "backend": selected_backend,
        },
        dry_run=dry_run,
        lowres_short_side=cfg.crawl.lowres_short_side,
        limit=effective_limit,
    )

    def _primary() -> Iterator[CrawlMediaItem]:
        return _iter_reddit_json(
            client,
            cfg.crawl.reddit_base_url,
            subreddit=clean_subreddit,
            query=clean_query,
            user=clean_user,
            sort=sort,
            timeframe=timeframe,
            include_nsfw=include_nsfw,
            title_contains=clean_title,
        )

    def _fallback() -> Iterator[CrawlMediaItem]:
        return _iter_pullpush(
            client,
            cfg.crawl.pullpush_base_url,
            subreddit=clean_subreddit,
            query=clean_query,
            user=clean_user,
            sort=sort,
            timeframe=timeframe,
            title_contains=clean_title,
        )

    warnings: list[str] = []
    if selected_backend == "reddit":
        items: Iterable[CrawlMediaItem] = _primary()
    elif selected_backend == "pullpush":
        items = _fallback()
    else:
        primary_iter = _primary()
        try:
            first = next(primary_iter)
        except StopIteration:
            items = iter(())
        except CrawlHttpError as exc:
            warnings.append(
                f"Reddit JSON API unavailable ({exc}); falling back to PullPush archive API."
            )
            items = _fallback()
        else:
            items = itertools.chain([first], primary_iter)

    return runner.run(items, warnings=warnings)
