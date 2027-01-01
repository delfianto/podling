"""ImgBox gallery/viewer discovery with thumbnail-to-original URL transform."""

from __future__ import annotations

import re
from collections.abc import Iterator
from urllib.parse import urljoin, urlparse

from dataset_core.config import PrepConfig
from dataset_crawl.http import CrawlHttpClient
from dataset_crawl.models import CrawlMediaItem

from .base import host_matches, make_media_item, url_stem
from .html import parse_html


def _transform_thumb(url: str) -> str:
    url = re.sub(
        r"thumbs(\d*)\.imgbox\.com",
        r"images\1.imgbox.com",
        url,
        flags=re.IGNORECASE,
    )
    return re.sub(r"_[bt]\.", "_o.", url, flags=re.IGNORECASE)


def _id_from_thumb(url: str) -> str:
    stem = url_stem(url)
    return re.sub(r"_[bt]$", "", stem, flags=re.IGNORECASE)


class ImgBoxHoster:
    id = "imgbox"

    def matches(self, url: str) -> bool:
        return host_matches(url, ("imgbox.com",))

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
        path = parsed.path

        if host.startswith(("thumbs", "images")):
            source_url = _transform_thumb(url)
            file_id = _id_from_thumb(url) or "image"
            yield make_media_item(
                platform=self.id,
                source_url=source_url,
                post_id=file_id,
                page_url=f"https://imgbox.com/{file_id}",
                title=file_id,
                index=0,
            )
            return

        if path.startswith("/g/"):
            page_html = client.get_text(url)
            doc = parse_html(page_html)
            container = doc.find(id_="gallery-view-content") or doc
            title = ""
            heading = doc.find("h1")
            if heading is not None:
                title = re.sub(
                    r"\s*-\s*\d+\s+images\s*$",
                    "",
                    heading.text_content().strip(),
                    flags=re.IGNORECASE,
                )
            emitted = 0
            for image in container.find_all("img"):
                thumb = image.get("src") or image.get("data-src")
                if not thumb:
                    continue
                full_url = _transform_thumb(urljoin(url, thumb))
                file_id = _id_from_thumb(thumb)
                if not file_id:
                    file_id = str(emitted + 1)
                yield make_media_item(
                    platform=self.id,
                    source_url=full_url,
                    post_id=file_id,
                    page_url=url,
                    title=title or file_id,
                    index=0,
                )
                emitted += 1
                if limit is not None and emitted >= limit:
                    return
            return

        page_html = client.get_text(url)
        doc = parse_html(page_html)
        direct = ""
        img_node = doc.find(id_="img")
        if img_node is not None:
            direct = img_node.get("src") or img_node.get("data-src")
        if not direct:
            for meta in doc.find_all("meta"):
                if meta.get("property").lower() == "og:image":
                    direct = meta.get("content")
                    break
        if not direct:
            return
        direct = urljoin(url, direct)
        file_id = url_stem(url) or "image"
        title = ""
        content = doc.find(class_="image-content")
        if content is not None:
            title = content.get("title")
        yield make_media_item(
            platform=self.id,
            source_url=direct,
            post_id=file_id,
            page_url=url,
            title=title or file_id,
            index=0,
        )
