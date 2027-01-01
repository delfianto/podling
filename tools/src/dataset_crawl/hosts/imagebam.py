"""ImageBam gallery/viewer discovery ported from clanker-media-dl."""

from __future__ import annotations

import html as html_module
import re
from collections.abc import Iterator
from urllib.parse import urljoin, urlparse

from dataset_core.config import PrepConfig
from dataset_crawl.http import CrawlHttpClient
from dataset_crawl.models import CrawlMediaItem

from .base import host_matches, make_media_item, url_stem
from .html import HtmlNode, parse_html

_IMAGEBAM_HEADERS = {"Cookie": "nsfw_inter=1"}


def _viewer_id(url: str) -> str:
    parts = [part for part in urlparse(url).path.split("/") if part]
    return parts[-1] if parts else url_stem(url)


def _cdn_to_viewer(url: str) -> str | None:
    parsed = urlparse(url)
    path = parsed.path
    match = re.match(
        r"^/(?:[a-f0-9]{2}/){3}([A-Z0-9]{7,})_[ot]\.(?:gif|jpe?g|png)$",
        path,
        re.IGNORECASE,
    )
    if match:
        return f"https://www.imagebam.com/view/{match.group(1)}"
    match = re.match(
        r"^/(?:[a-f0-9]{2}/){3}([a-z0-9]+)\.(?:png|jpe?g|gif)$",
        path,
        re.IGNORECASE,
    )
    if match:
        return f"https://www.imagebam.com/image/{match.group(1)}"
    return None


def _main_image_node(doc: HtmlNode) -> HtmlNode | None:
    for node in doc.find_all("img"):
        if node.has_class("main-image"):
            return node
    return None


def _main_image_url(html: str, page_url: str) -> str:
    doc = parse_html(html)
    node = _main_image_node(doc)
    if node is not None:
        src = node.get("src") or node.get("data-src")
        if src:
            return urljoin(page_url, src)
    match = re.search(
        r"""<img[^>]+src=["']([^"']+)["'][^>]*class=["'][^"']*main-image""",
        html,
        re.IGNORECASE,
    )
    if match:
        return urljoin(page_url, html_module.unescape(match.group(1)))
    return ""


class ImageBamHoster:
    id = "imagebam"

    def matches(self, url: str) -> bool:
        return host_matches(url, ("imagebam.com",))

    def discover(
        self,
        client: CrawlHttpClient,
        url: str,
        *,
        config: PrepConfig,
        limit: int | None = None,
    ) -> Iterator[CrawlMediaItem]:
        parsed = urlparse(url)
        host = (parsed.hostname or "").lower()
        target = url
        if host.startswith(("thumbs", "images")):
            viewer = _cdn_to_viewer(url)
            if viewer:
                target = viewer
        page_html = client.get_text(target, headers=_IMAGEBAM_HEADERS)
        doc = parse_html(page_html)
        album_name = ""
        name_node = doc.find(id_="gallery-name")
        if name_node is not None:
            album_name = name_node.text_content().strip()

        main_img = _main_image_node(doc)
        if main_img is not None:
            src = main_img.get("src") or main_img.get("data-src")
            if src:
                direct = urljoin(target, src)
                yield make_media_item(
                    platform=self.id,
                    source_url=direct,
                    post_id=_viewer_id(target),
                    page_url=target,
                    title=album_name or _viewer_id(target),
                    index=0,
                )
            return

        anchors = doc.find_all("a", class_="thumbnail")
        if not anchors:
            anchors = [
                anchor
                for anchor in doc.find_all("a")
                if re.search(r"/(?:view|image)/[A-Za-z0-9]+", anchor.get("href"))
            ]
        seen: set[str] = set()
        emitted = 0
        for anchor in anchors:
            href = anchor.get("href")
            if not href:
                continue
            viewer_url = urljoin(target, href)
            if viewer_url in seen:
                continue
            seen.add(viewer_url)
            title_node = anchor.find(class_="title")
            title = (
                title_node.text_content().strip()
                if title_node is not None
                else album_name
            )
            viewer_html = client.get_text(viewer_url, headers=_IMAGEBAM_HEADERS)
            direct = _main_image_url(viewer_html, viewer_url)
            if not direct:
                continue
            file_id = _viewer_id(viewer_url)
            yield make_media_item(
                platform=self.id,
                source_url=direct,
                post_id=file_id,
                page_url=viewer_url,
                title=title or file_id,
                index=0,
            )
            emitted += 1
            if limit is not None and emitted >= limit:
                return
