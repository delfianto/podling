"""ImgBB album/gallery and viewer discovery ported from clanker-media-dl."""

from __future__ import annotations

from collections.abc import Iterator
from urllib.parse import urljoin, urlparse

from dataset_core.config import PrepConfig
from dataset_crawl.http import CrawlHttpClient
from dataset_crawl.models import CrawlMediaItem

from .base import host_matches, make_media_item, url_stem
from .data_object import extract_btn_download, parse_data_object_items
from .html import parse_html


def _viewer_code(viewer_url: str, filename: str, fallback: str) -> str:
    parts = [part for part in urlparse(viewer_url).path.split("/") if part]
    if parts:
        return parts[-1]
    stem = url_stem(filename)
    return stem or fallback


class ImgBBHoster:
    id = "imgbb"

    def matches(self, url: str) -> bool:
        return host_matches(url, ("ibb.co", "ibb.co.com", "imgbb.com"))

    def _is_gallery(self, url: str) -> bool:
        parsed = urlparse(url)
        host = (parsed.hostname or "").lower()
        path = parsed.path
        if path.startswith("/album/"):
            return True
        return host.endswith(".imgbb.com") and path.strip("/") == ""

    def _next_page(self, html: str, page_url: str) -> str | None:
        doc = parse_html(html)
        for node in doc.find_all(class_="pagination-next"):
            for anchor in node.find_all("a"):
                href = anchor.get("href")
                if href:
                    return urljoin(page_url, href)
        return None

    def discover(
        self,
        client: CrawlHttpClient,
        url: str,
        *,
        config: PrepConfig,
        limit: int | None = None,
    ) -> Iterator[CrawlMediaItem]:
        if self._is_gallery(url):
            page_url = url
            seen_pages: set[str] = set()
            seen_items: set[str] = set()
            emitted = 0
            while page_url and page_url not in seen_pages:
                seen_pages.add(page_url)
                page_html = client.get_text(page_url)
                doc = parse_html(page_html)
                title = ""
                heading = doc.find("h1")
                if heading is not None:
                    title = heading.text_content().strip()
                for image_url, filename, viewer_url in parse_data_object_items(
                    page_html, page_url
                ):
                    if image_url in seen_items:
                        continue
                    seen_items.add(image_url)
                    code = _viewer_code(viewer_url, filename, str(emitted + 1))
                    yield make_media_item(
                        platform=self.id,
                        source_url=image_url,
                        post_id=code,
                        page_url=viewer_url,
                        title=filename,
                        index=0,
                    )
                    emitted += 1
                    if limit is not None and emitted >= limit:
                        return
                page_url = self._next_page(page_html, page_url) or ""
            return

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
