"""Gallery/image hoster URL crawling dispatch (`crawl_gallery`)."""

from __future__ import annotations

from pathlib import Path
from urllib.parse import urlparse

from dataset_core.config import PrepConfig, load_config
from dataset_core.paths import (
    DatasetPrepError,
    allowed_roots_scope,
)

from .collector import CrawlRunner
from .hosts import get_hoster
from .http import CrawlHttpClient, HttpTransport
from .models import CrawlResult
from .staging import CrawlStaging


def crawl_gallery(
    intake_root: str | Path,
    slug: str,
    url: str,
    *,
    limit: int | None = None,
    dry_run: bool = True,
    config: PrepConfig | None = None,
    http: CrawlHttpClient | None = None,
    transport: HttpTransport | None = None,
) -> CrawlResult:
    """Discover and stage media from a supported gallery/album/viewer URL."""
    cleaned = url.strip()
    parsed = urlparse(cleaned)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.netloc:
        raise DatasetPrepError(f"Invalid gallery URL: {url!r}")
    cfg = config or load_config()
    effective_limit = limit if limit is not None else cfg.crawl.max_items
    if effective_limit <= 0:
        raise DatasetPrepError("limit must be positive")
    hoster = get_hoster(cleaned)
    client = http or CrawlHttpClient(
        transport=transport,
        user_agent=cfg.crawl.user_agent,
        timeout=cfg.crawl.timeout_seconds,
        request_delay_seconds=cfg.crawl.request_delay_seconds,
        max_download_bytes=cfg.crawl.max_download_bytes,
        max_retries=cfg.crawl.max_retries,
    )
    with allowed_roots_scope(cfg.paths.allowed_roots):
        staging = CrawlStaging(intake_root, slug)
    runner = CrawlRunner(
        staging=staging,
        client=client,
        platform=hoster.id,
        query_label=f"{hoster.id} {cleaned}",
        query_params={"url": cleaned, "hoster": hoster.id},
        dry_run=dry_run,
        lowres_short_side=cfg.crawl.lowres_short_side,
        limit=effective_limit,
    )
    items = hoster.discover(client, cleaned, config=cfg, limit=effective_limit)
    return runner.run(items)
