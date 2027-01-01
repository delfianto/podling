"""Shared hoster protocol and small discovery helpers."""

from __future__ import annotations

from collections.abc import Iterator
from pathlib import Path
from typing import Protocol
from urllib.parse import unquote, urlparse

from dataset_core.config import PrepConfig
from dataset_crawl.http import CrawlHttpClient
from dataset_crawl.models import CrawlMediaItem

IMAGE_EXTS = frozenset({".jpg", ".jpeg", ".png", ".webp", ".avif", ".gif"})
VIDEO_EXTS = frozenset(
    {".mp4", ".mkv", ".mov", ".webm", ".avi", ".m4v", ".wmv", ".flv"}
)


class Hoster(Protocol):
    id: str

    def matches(self, url: str) -> bool:
        """Return True when this hoster handles the URL."""
        ...

    def discover(
        self,
        client: CrawlHttpClient,
        url: str,
        *,
        config: PrepConfig,
        limit: int | None = None,
    ) -> Iterator[CrawlMediaItem]:
        """Yield discovered media items for one gallery/viewer URL."""
        ...


def url_hostname(url: str) -> str:
    return (urlparse(url).hostname or "").lower()


def host_matches(url: str, domains: tuple[str, ...]) -> bool:
    host = url_hostname(url)
    return any(host == domain or host.endswith(f".{domain}") for domain in domains)


def url_suffix(url: str) -> str:
    return Path(unquote(urlparse(url).path)).suffix.lower()


def url_stem(url: str) -> str:
    return Path(unquote(urlparse(url).path)).stem


def page_origin(url: str) -> str:
    parsed = urlparse(url)
    return f"{parsed.scheme}://{parsed.netloc}"


def kind_for_url(url: str, *, default: str = "image") -> str:
    suffix = url_suffix(url)
    if suffix == ".gif" or suffix in VIDEO_EXTS:
        return "video"
    if suffix in IMAGE_EXTS:
        return "image"
    return default


def make_media_item(
    *,
    platform: str,
    source_url: str,
    post_id: str,
    page_url: str = "",
    title: str = "",
    author: str = "",
    date: str = "",
    kind: str | None = None,
    width: int | None = None,
    height: int | None = None,
    ext: str | None = None,
    index: int = 0,
    headers: dict[str, str] | None = None,
    fallback_urls: list[str] | None = None,
) -> CrawlMediaItem:
    resolved_kind = kind or kind_for_url(source_url)
    resolved_ext = ext or url_suffix(source_url)
    if not resolved_ext:
        resolved_ext = ".mp4" if resolved_kind == "video" else ".jpg"
    return CrawlMediaItem(
        platform=platform,
        kind="video" if resolved_kind == "video" else "image",
        source_url=source_url,
        post_id=post_id,
        page_url=page_url,
        title=title,
        author=author,
        date=date,
        width=width,
        height=height,
        ext=resolved_ext,
        index=index,
        headers=headers or {},
        fallback_urls=fallback_urls or [],
    )
