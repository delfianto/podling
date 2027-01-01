"""Programmatic public web crawling harness (Reddit and Pinterest) for dataset intake."""

from .collector import CrawlRunner
from .gallery import crawl_gallery
from .hosts import HOSTERS, get_hoster
from .hosts.instagram import (
    crawl_instagram,
    parse_instagram_node,
    parse_instagram_target,
)
from .hosts.pinterest import crawl_pinterest
from .hosts.reddit import crawl_reddit, extract_post_media
from .http import (
    CrawlHttpClient,
    CrawlHttpError,
    HttpResponse,
    HttpTransport,
    MediaDownload,
)
from .models import (
    CrawlItemResult,
    CrawlManifestEntry,
    CrawlMediaItem,
    CrawlResult,
    CrawlSkip,
)
from .staging import BUCKETS, META_DIR, CrawlStaging

__all__ = [
    "BUCKETS",
    "HOSTERS",
    "META_DIR",
    "CrawlHttpClient",
    "CrawlHttpError",
    "CrawlItemResult",
    "CrawlManifestEntry",
    "CrawlMediaItem",
    "CrawlResult",
    "CrawlRunner",
    "CrawlSkip",
    "CrawlStaging",
    "HttpResponse",
    "HttpTransport",
    "MediaDownload",
    "crawl_gallery",
    "crawl_instagram",
    "crawl_pinterest",
    "crawl_reddit",
    "extract_post_media",
    "get_hoster",
    "parse_instagram_node",
    "parse_instagram_target",
]
