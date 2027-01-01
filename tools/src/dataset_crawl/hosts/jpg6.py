"""JPG6 album and viewer discovery (data-object gallery + btn-download viewer)."""

from __future__ import annotations

from collections.abc import Iterator
from urllib.parse import urlparse

from dataset_core.config import PrepConfig
from dataset_crawl.http import CrawlHttpClient
from dataset_crawl.models import CrawlMediaItem

from .base import host_matches, make_media_item, url_stem
from .data_object import extract_btn_download, parse_data_object_items
from .html import parse_html

_EXCLUDED_PREFIXES = (
    "/login",
    "/signup",
    "/upload",
    "/pages",
    "/search",
    "/settings",
    "/explore",
    "/categories",
    "/plugin",
    "/api",
    "/contact",
    "/img",
)


def _viewer_code(url: str, filename: str, fallback: str) -> str:
    parts = [part for part in urlparse(url).path.split("/") if part]
    if parts:
        return parts[-1]
    return url_stem(filename) or fallback


class JPG6Hoster:
    id = "jpg6"

    def matches(self, url: str) -> bool:
        return host_matches(url, ("jpg6.su",))

    def _is_viewer(self, url: str) -> bool:
        return urlparse(url).path.startswith("/img/")

    def _is_excluded(self, url: str) -> bool:
        path = urlparse(url).path
        return any(
            path == prefix or path.startswith(f"{prefix}/")
            for prefix in _EXCLUDED_PREFIXES
        )

    def discover(
        self,
        client: CrawlHttpClient,
        url: str,
        *,
        config: PrepConfig,
        limit: int | None = None,
    ) -> Iterator[CrawlMediaItem]:
        if self._is_viewer(url):
            page_html = client.get_text(url)
            extracted = extract_btn_download(page_html, url)
            if extracted is None:
                return
            direct, filename = extracted
            code = _viewer_code(url, filename, url_stem(url) or "image")
            doc = parse_html(page_html)
            title = ""
            heading = doc.find("h1")
            if heading is not None:
                title = heading.text_content().strip()
            yield make_media_item(
                platform=self.id,
                source_url=direct,
                post_id=code,
                page_url=url,
                title=title or filename or code,
                index=0,
            )
            return

        if self._is_excluded(url):
            return
        page_html = client.get_text(url)
        doc = parse_html(page_html)
        title = ""
        heading = doc.find("h1")
        if heading is not None:
            title = heading.text_content().strip()
        emitted = 0
        seen: set[str] = set()
        for image_url, filename, viewer_url in parse_data_object_items(page_html, url):
            if image_url in seen:
                continue
            seen.add(image_url)
            code = _viewer_code(viewer_url, filename, str(emitted + 1))
            yield make_media_item(
                platform=self.id,
                source_url=image_url,
                post_id=code,
                page_url=viewer_url,
                title=title or filename,
                index=0,
            )
            emitted += 1
            if limit is not None and emitted >= limit:
                return
