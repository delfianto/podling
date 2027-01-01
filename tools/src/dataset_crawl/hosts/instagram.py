"""Instagram profile/post discovery via the web API with cookie authentication."""

from __future__ import annotations

import html
import json
import re
from collections.abc import Iterator
from dataclasses import dataclass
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

_INSTAGRAM_API_BASE = "https://www.instagram.com"
_RESERVED_PATHS = frozenset(
    {
        "accounts",
        "api",
        "direct",
        "explore",
        "developer",
        "legal",
        "p",
        "reel",
        "reels",
        "stories",
        "tv",
    }
)
_USERNAME_RE = re.compile(r"^[A-Za-z0-9._]{1,30}$")


@dataclass(frozen=True)
class InstagramTarget:
    kind: Literal["profile", "post"]
    username: str = ""
    shortcode: str = ""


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


def _taken_iso(raw: Any) -> str:
    try:
        timestamp = float(raw)
    except (TypeError, ValueError):
        return ""
    if timestamp <= 0:
        return ""
    return datetime.fromtimestamp(timestamp, tz=UTC).isoformat(timespec="seconds")


def parse_instagram_target(raw: str) -> InstagramTarget:
    """Parse a username, profile URL, or post/reel URL."""
    value = raw.strip()
    if not value:
        raise DatasetPrepError("Instagram username or URL must not be empty")
    if value.startswith("@"):
        value = value[1:].strip()
    if "/" not in value and "://" not in value:
        if not _USERNAME_RE.fullmatch(value):
            raise DatasetPrepError(f"Invalid Instagram username: {raw!r}")
        return InstagramTarget(kind="profile", username=value)
    parsed = urlparse(value if "://" in value else f"https://{value}")
    host = (parsed.hostname or "").lower()
    if host and not (host == "instagram.com" or host.endswith(".instagram.com")):
        raise DatasetPrepError(f"Not an Instagram URL: {raw!r}")
    parts = [part for part in parsed.path.split("/") if part]
    if not parts:
        raise DatasetPrepError(f"Instagram URL missing username or post code: {raw!r}")
    first = parts[0].lower()
    if first in {"p", "reel", "reels", "tv"}:
        if len(parts) < 2:
            raise DatasetPrepError(f"Instagram post URL missing shortcode: {raw!r}")
        return InstagramTarget(kind="post", shortcode=parts[1])
    username = parts[0]
    if first in _RESERVED_PATHS or not _USERNAME_RE.fullmatch(username):
        raise DatasetPrepError(f"Unsupported Instagram URL: {raw!r}")
    return InstagramTarget(kind="profile", username=username)


def _load_cookie_file(path_value: str) -> dict[str, str]:
    path = Path(path_value).expanduser()
    if not path.is_file():
        raise DatasetPrepError(f"Instagram cookie file not found: {path}")
    text = path.read_text(encoding="utf-8", errors="replace")
    cookies: dict[str, str] = {}
    if path.suffix.lower() == ".json":
        try:
            parsed: object = json.loads(text)
        except json.JSONDecodeError as exc:
            raise DatasetPrepError(
                f"Invalid Instagram cookie JSON {path}: {exc}"
            ) from exc
        entries: object
        if isinstance(parsed, list):
            entries = parsed
        elif isinstance(parsed, dict):
            entries = parsed.get("cookies")
        else:
            entries = None
        if isinstance(entries, list):
            for entry in entries:
                if not isinstance(entry, dict):
                    continue
                name = str(entry.get("name") or "")
                value = str(entry.get("value") or "")
                domain = str(entry.get("domain") or "instagram.com")
                if name and "instagram.com" in domain:
                    cookies[name] = value
        return cookies
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("#HttpOnly_"):
            line = line[len("#HttpOnly_") :]
        elif line.startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) < 7:
            continue
        domain, name, value = parts[0], parts[5], parts[6]
        if "instagram.com" in domain and name:
            cookies[name] = value
    return cookies


def _instagram_cookies(config: PrepConfig) -> dict[str, str]:
    cookies: dict[str, str] = {}
    cookie_file = config.crawl.instagram_cookie_file.strip()
    if cookie_file:
        cookies.update(_load_cookie_file(cookie_file))
    overrides = (
        ("instagram_sessionid", "sessionid"),
        ("instagram_csrftoken", "csrftoken"),
        ("instagram_ds_user_id", "ds_user_id"),
    )
    for attr_name, cookie_name in overrides:
        value = str(getattr(config.crawl, attr_name)).strip()
        if value:
            cookies[cookie_name] = value
    return cookies


def _instagram_headers(
    config: PrepConfig, *, referer: str = "https://www.instagram.com/"
) -> dict[str, str]:
    cookies = _instagram_cookies(config)
    headers = {
        "Accept": "*/*",
        "X-IG-App-ID": config.crawl.instagram_app_id,
        "X-ASBD-ID": "129477",
        "X-IG-WWW-Claim": "0",
        "X-Requested-With": "XMLHttpRequest",
        "Origin": "https://www.instagram.com",
        "Referer": referer,
    }
    if cookies:
        headers["Cookie"] = "; ".join(
            f"{name}={value}" for name, value in cookies.items() if value
        )
        csrf = cookies.get("csrftoken")
        if csrf:
            headers["X-CSRFToken"] = csrf
    return headers


def _get_json(
    client: CrawlHttpClient,
    url: str,
    *,
    params: dict[str, str] | None,
    headers: dict[str, str],
) -> object:
    try:
        return client.get_json(url, params=params, headers=headers)
    except CrawlHttpError as exc:
        raise DatasetPrepError(
            "Instagram API returned no JSON (login wall, missing cookies, or rate limit). "
            "Provide authenticated cookies via [crawl] instagram_sessionid, "
            "instagram_csrftoken, instagram_ds_user_id, or instagram_cookie_file "
            "(or PODLING_INSTAGRAM_* environment variables). "
            f"Original error: {exc}"
        ) from exc


def _caption_text(node: dict[str, Any]) -> str:
    caption = node.get("caption")
    if isinstance(caption, dict):
        text = caption.get("text")
        if isinstance(text, str):
            return text.strip()
    elif isinstance(caption, str):
        return caption.strip()
    edge = node.get("edge_media_to_caption")
    if isinstance(edge, dict):
        edges = edge.get("edges")
        if isinstance(edges, list) and edges:
            first = edges[0]
            if isinstance(first, dict):
                inner = first.get("node")
                if isinstance(inner, dict) and isinstance(inner.get("text"), str):
                    return inner["text"].strip()
    return ""


def _author(node: dict[str, Any], fallback: str) -> str:
    for key in ("user", "owner"):
        value = node.get(key)
        if isinstance(value, dict):
            username = value.get("username")
            if isinstance(username, str) and username:
                return username
    if isinstance(node.get("user"), str):
        return str(node["user"])
    return fallback


def _best_image(media: dict[str, Any]) -> tuple[str, int | None, int | None] | None:
    candidates: list[Any] = []
    image_versions = media.get("image_versions2")
    if isinstance(image_versions, dict) and isinstance(
        image_versions.get("candidates"), list
    ):
        candidates.extend(image_versions["candidates"])
    if isinstance(media.get("display_resources"), list):
        candidates.extend(media["display_resources"])
    best: tuple[int, str, int | None, int | None] | None = None
    for candidate in candidates:
        if not isinstance(candidate, dict):
            continue
        url = str(candidate.get("url") or "")
        if not url.startswith(("http://", "https://")):
            continue
        width = _int_or_none(candidate.get("width"))
        height = _int_or_none(candidate.get("height"))
        area = (width or 0) * (height or 0)
        if best is None or area > best[0]:
            best = (area, url, width, height)
    if best is not None:
        return best[1], best[2], best[3]
    display_url = media.get("display_url")
    if isinstance(display_url, str) and display_url.startswith(("http://", "https://")):
        return (
            display_url,
            _int_or_none(media.get("original_width")),
            _int_or_none(media.get("original_height")),
        )
    return None


def _best_video(media: dict[str, Any]) -> tuple[str, int | None, int | None] | None:
    versions = media.get("video_versions")
    best: tuple[int, str, int | None, int | None] | None = None
    if isinstance(versions, list):
        for version in versions:
            if not isinstance(version, dict):
                continue
            url = str(version.get("url") or "")
            if not url.startswith(("http://", "https://")):
                continue
            width = _int_or_none(version.get("width"))
            height = _int_or_none(version.get("height"))
            area = (width or 0) * (height or 0)
            if best is None or area > best[0]:
                best = (area, url, width, height)
    if best is not None:
        return best[1], best[2], best[3]
    video_url = media.get("video_url")
    if isinstance(video_url, str) and video_url.startswith(("http://", "https://")):
        return (
            video_url,
            _int_or_none(media.get("width")),
            _int_or_none(media.get("height")),
        )
    return None


def _post_page_url(code: str, product_type: str) -> str:
    if product_type in {"clips", "reels"}:
        return f"https://www.instagram.com/reel/{code}/"
    return f"https://www.instagram.com/p/{code}/"


def _media_item(
    media: dict[str, Any],
    *,
    code: str,
    page_url: str,
    title: str,
    author: str,
    date: str,
    index: int,
) -> CrawlMediaItem | None:
    video = _best_video(media)
    if video is not None:
        url, width, height = video
        return CrawlMediaItem(
            platform="instagram",
            kind="video",
            source_url=url,
            post_id=code,
            page_url=page_url,
            title=title,
            author=author,
            date=date,
            width=width,
            height=height,
            ext=".mp4",
            index=index,
            headers={"Referer": page_url},
        )
    image = _best_image(media)
    if image is None:
        return None
    url, width, height = image
    suffix = Path(unquote(urlparse(url).path)).suffix.lower() or ".jpg"
    return CrawlMediaItem(
        platform="instagram",
        kind="image",
        source_url=url,
        post_id=code,
        page_url=page_url,
        title=title,
        author=author,
        date=date,
        width=width,
        height=height,
        ext=suffix,
        index=index,
        headers={"Referer": page_url},
    )


def parse_instagram_node(
    node: object, *, default_username: str = ""
) -> list[CrawlMediaItem]:
    """Parse one Instagram timeline/feed media node (including carousels)."""
    if not isinstance(node, dict):
        return []
    code = str(
        node.get("code")
        or node.get("shortcode")
        or node.get("pk")
        or node.get("id")
        or ""
    ).strip()
    if not code:
        return []
    product_type = str(node.get("product_type") or "")
    page_url = _post_page_url(code, product_type)
    title = _caption_text(node)
    author = _author(node, default_username)
    date = _taken_iso(node.get("taken_at"))

    carousel = node.get("carousel_media")
    media_entries: list[tuple[int, dict[str, Any]]] = []
    if isinstance(carousel, list) and carousel:
        for index, child in enumerate(carousel):
            if isinstance(child, dict):
                media_entries.append((index, child))
    else:
        media_entries.append((0, node))

    results: list[CrawlMediaItem] = []
    seen_urls: set[str] = set()
    for index, media in media_entries:
        item = _media_item(
            media,
            code=code,
            page_url=page_url,
            title=title,
            author=author,
            date=date,
            index=index,
        )
        if item is None or item.source_url in seen_urls:
            continue
        seen_urls.add(item.source_url)
        results.append(item)
    return results


def _iter_profile(
    client: CrawlHttpClient,
    username: str,
    config: PrepConfig,
    limit: int,
) -> Iterator[CrawlMediaItem]:
    referer = f"{_INSTAGRAM_API_BASE}/{username}/"
    headers = _instagram_headers(config, referer=referer)
    payload = _get_json(
        client,
        f"{_INSTAGRAM_API_BASE}/api/v1/users/web_profile_info/",
        params={"username": username},
        headers=headers,
    )
    if not isinstance(payload, dict):
        raise DatasetPrepError("Unexpected Instagram profile response")
    data = payload.get("data")
    user = data.get("user") if isinstance(data, dict) else None
    if not isinstance(user, dict):
        raise DatasetPrepError(
            f"Instagram profile not found or requires login: {username}"
        )
    user_id = str(user.get("id") or user.get("pk") or "").strip()
    if not user_id:
        raise DatasetPrepError(
            f"Instagram profile response missing user id: {username}"
        )

    timeline = user.get("edge_owner_to_timeline_media")
    if not isinstance(timeline, dict):
        timeline = user.get("edge_web_feed_timeline")
    if not isinstance(timeline, dict):
        timeline = {}

    seen_urls: set[str] = set()
    emitted = 0

    def _emit(node: object) -> Iterator[CrawlMediaItem]:
        nonlocal emitted
        for item in parse_instagram_node(node, default_username=username):
            if item.source_url in seen_urls:
                continue
            seen_urls.add(item.source_url)
            yield item
            emitted += 1
            if emitted >= limit:
                return

    edges = timeline.get("edges")
    if isinstance(edges, list):
        for edge in edges:
            if not isinstance(edge, dict):
                continue
            yield from _emit(edge.get("node"))
            if emitted >= limit:
                return

    page_info = timeline.get("page_info")
    cursor = (
        page_info.get("end_cursor")
        if isinstance(page_info, dict) and page_info.get("has_next_page")
        else None
    )
    if not isinstance(cursor, str) or not cursor:
        return
    seen_cursors = {cursor}
    while cursor:
        if emitted >= limit:
            return
        feed = _get_json(
            client,
            f"{_INSTAGRAM_API_BASE}/api/v1/feed/user/{quote(user_id, safe='')}/",
            params={"count": "12", "max_id": cursor},
            headers=headers,
        )
        if not isinstance(feed, dict):
            raise DatasetPrepError("Unexpected Instagram feed response")
        items = feed.get("items")
        if not isinstance(items, list) or not items:
            break
        for node in items:
            yield from _emit(node)
            if emitted >= limit:
                return
        more = bool(feed.get("more_available"))
        next_cursor = feed.get("next_max_id")
        if (
            not more
            or not isinstance(next_cursor, str)
            or not next_cursor
            or next_cursor in seen_cursors
        ):
            break
        seen_cursors.add(next_cursor)
        cursor = next_cursor


def _extract_post_node(payload: object) -> dict[str, Any] | None:
    if not isinstance(payload, dict):
        return None
    items = payload.get("items")
    if isinstance(items, list) and items:
        first = items[0]
        if isinstance(first, dict):
            media = first.get("media_or_ad")
            if isinstance(media, dict):
                return media
            return first
    graphql = payload.get("graphql")
    if isinstance(graphql, dict):
        media = graphql.get("shortcode_media")
        if isinstance(media, dict):
            return media
    return None


def _unescape_embedded_url(raw: str) -> str:
    try:
        decoded = json.loads(f'"{raw}"')
        if isinstance(decoded, str):
            return decoded
    except ValueError:
        pass
    return html.unescape(raw.replace("\\/", "/"))


def _discover_post(
    client: CrawlHttpClient,
    shortcode: str,
    config: PrepConfig,
    limit: int,
) -> Iterator[CrawlMediaItem]:
    referer = f"{_INSTAGRAM_API_BASE}/p/{shortcode}/"
    headers = _instagram_headers(config, referer=referer)
    payload: object | None = None
    last_error: Exception | None = None
    try:
        payload = _get_json(
            client,
            f"{_INSTAGRAM_API_BASE}/p/{shortcode}/",
            params={"__a": "1", "__d": "dis"},
            headers=headers,
        )
    except DatasetPrepError as exc:
        last_error = exc

    node = _extract_post_node(payload)
    if node is not None:
        for emitted, item in enumerate(parse_instagram_node(node), start=1):
            yield item
            if emitted >= limit:
                return
        return

    # Best-effort fallback for public embed pages.
    try:
        embed_html = client.get_text(
            f"{_INSTAGRAM_API_BASE}/p/{shortcode}/embed/captioned/",
            headers={"Referer": referer},
        )
    except CrawlHttpError as exc:
        if last_error is not None:
            raise last_error from exc
        raise DatasetPrepError(
            f"Could not fetch Instagram post {shortcode}: {exc}"
        ) from exc
    video_match = re.search(r'"video_url":"([^"]+)"', embed_html)
    image_match = re.search(r'"display_url":"([^"]+)"', embed_html)
    source_url = ""
    kind = "image"
    if video_match:
        source_url = _unescape_embedded_url(video_match.group(1))
        kind = "video"
    elif image_match:
        source_url = _unescape_embedded_url(image_match.group(1))
    if not source_url.startswith(("http://", "https://")):
        if last_error is not None:
            raise last_error
        raise DatasetPrepError(
            f"Could not extract media from Instagram post {shortcode}"
        )
    yield CrawlMediaItem(
        platform="instagram",
        kind="video" if kind == "video" else "image",
        source_url=source_url,
        post_id=shortcode,
        page_url=f"{_INSTAGRAM_API_BASE}/p/{shortcode}/",
        ext=".mp4" if kind == "video" else ".jpg",
        index=0,
        headers={"Referer": referer},
    )


def crawl_instagram(
    intake_root: str | Path,
    slug: str,
    *,
    username: str | None = None,
    url: str | None = None,
    limit: int | None = None,
    dry_run: bool = True,
    config: PrepConfig | None = None,
    http: CrawlHttpClient | None = None,
    transport: HttpTransport | None = None,
) -> CrawlResult:
    """Discover and stage Instagram profile/post media into `<intake_root>/<slug>`."""
    raw_target = url if url and url.strip() else username
    if not raw_target:
        raise DatasetPrepError("Instagram crawl requires username or url")
    target = parse_instagram_target(raw_target)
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
    label = (
        f"instagram @{target.username}"
        if target.kind == "profile"
        else f"instagram {target.shortcode}"
    )
    with allowed_roots_scope(cfg.paths.allowed_roots):
        staging = CrawlStaging(intake_root, slug)
    runner = CrawlRunner(
        staging=staging,
        client=client,
        platform="instagram",
        query_label=label,
        query_params={
            "username": target.username,
            "shortcode": target.shortcode,
            "kind": target.kind,
        },
        dry_run=dry_run,
        lowres_short_side=cfg.crawl.lowres_short_side,
        limit=effective_limit,
    )
    if target.kind == "profile":
        items = _iter_profile(client, target.username, cfg, effective_limit)
    else:
        items = _discover_post(client, target.shortcode, cfg, effective_limit)
    return runner.run(items)
