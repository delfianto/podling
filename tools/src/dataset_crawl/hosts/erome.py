"""EroMe album discovery (images, videos, and required Referer header)."""

from __future__ import annotations

import re
from collections.abc import Iterator
from urllib.parse import urljoin, urlparse

from dataset_core.config import PrepConfig
from dataset_crawl.http import CrawlHttpClient
from dataset_crawl.models import CrawlMediaItem

from .base import host_matches, make_media_item, url_stem
from .html import HtmlNode, parse_html

_EROME_HEADERS = {"Referer": "https://www.erome.com/"}


def _first_http_attr(nodes: list[HtmlNode], attr: str) -> str:
    for node in nodes:
        value = node.get(attr)
        if value.startswith(("http://", "https://")):
            return value
    return ""


def _group_media(group: HtmlNode, page_url: str) -> tuple[str, str] | None:
    video_url = _first_http_attr(group.find_all("source"), "src")
    if not video_url:
        video_url = _first_http_attr(group.find_all("video"), "src")
    if video_url:
        return "video", urljoin(page_url, video_url)

    for node in group.find_all("div", class_="img"):
        data_src = node.get("data-src")
        if data_src.startswith(("http://", "https://")):
            return "image", urljoin(page_url, data_src)
    for node in group.find_all("img", class_="img-front"):
        src = node.get("src")
        if src.startswith(("http://", "https://")):
            return "image", urljoin(page_url, src)
    return None


class EromeHoster:
    id = "erome"

    def matches(self, url: str) -> bool:
        return host_matches(url, ("erome.com",))

    def discover(
        self,
        client: CrawlHttpClient,
        url: str,
        *,
        config: PrepConfig,
        limit: int | None = None,
    ) -> Iterator[CrawlMediaItem]:
        page_html = client.get_text(url)
        doc = parse_html(page_html)
        album_name = "Erome"
        title_node = doc.find("h1", class_="album-title-page")
        if title_node is not None:
            album_name = title_node.text_content().strip() or album_name

        parsed = urlparse(url)
        path_parts = [part for part in parsed.path.split("/") if part]
        album_id = path_parts[-1] if path_parts else url_stem(url)
        album_id = re.sub(r"[^A-Za-z0-9._-]+", "_", album_id) or "album"
        emitted = 0
        for group in doc.find_all(class_="media-group"):
            found = _group_media(group, url)
            if found is None:
                continue
            kind, media_url = found
            yield make_media_item(
                platform=self.id,
                source_url=media_url,
                post_id=album_id,
                page_url=url,
                title=album_name,
                kind=kind,
                index=emitted,
                headers=_EROME_HEADERS,
            )
            emitted += 1
            if limit is not None and emitted >= limit:
                return
