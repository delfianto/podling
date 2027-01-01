"""Fallback hoster for leaf viewer sites and direct media URLs."""

from __future__ import annotations

from collections.abc import Iterator

from dataset_core.config import PrepConfig
from dataset_crawl.http import CrawlHttpClient
from dataset_crawl.models import CrawlMediaItem

from .base import IMAGE_EXTS, VIDEO_EXTS, make_media_item, url_stem, url_suffix
from .resolvers import leaf_resolver_id, resolve_leaf


class LeafHoster:
    id = "leaf"

    def matches(self, url: str) -> bool:
        if leaf_resolver_id(url) is not None:
            return True
        return url_suffix(url) in IMAGE_EXTS | VIDEO_EXTS

    def discover(
        self,
        client: CrawlHttpClient,
        url: str,
        *,
        config: PrepConfig,
        limit: int | None = None,
    ) -> Iterator[CrawlMediaItem]:
        resolver_id = leaf_resolver_id(url)
        if url_suffix(url) in IMAGE_EXTS | VIDEO_EXTS:
            platform = resolver_id or "direct"
            post_id = url_stem(url) or "media"
            yield make_media_item(
                platform=platform,
                source_url=url,
                post_id=post_id,
                page_url=url,
                title=post_id,
                index=0,
            )
            return
        resolution = resolve_leaf(client, url)
        platform = resolver_id or "leaf"
        post_id = url_stem(url) or "media"
        yield make_media_item(
            platform=platform,
            source_url=resolution.url,
            post_id=post_id,
            page_url=url,
            title=resolution.filename or post_id,
            index=0,
        )
