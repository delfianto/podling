"""Pydantic models for crawl discovery, manifests, and run reports."""

from __future__ import annotations

from typing import Literal

from pydantic import Field

from dataset_core.models import PrepModel


class CrawlMediaItem(PrepModel):
    """One discovered media asset before download/staging."""

    platform: str
    kind: Literal["image", "video"]
    source_url: str
    post_id: str
    page_url: str = ""
    title: str = ""
    author: str = ""
    date: str = ""
    width: int | None = None
    height: int | None = None
    ext: str = ""
    index: int = 0
    fallback_urls: list[str] = Field(default_factory=list)
    headers: dict[str, str] = Field(default_factory=dict)


class CrawlManifestEntry(PrepModel):
    """Provenance record appended to `_crawl_meta/manifest.jsonl`."""

    local_path: str
    source_url: str
    page_url: str
    platform: str
    post_id: str
    sha256: str
    bucket: str
    kind: str
    downloaded_at: str
    title: str = ""
    author: str = ""
    date: str = ""
    original_size: str = ""
    query: str = ""


class CrawlItemResult(PrepModel):
    """Per-asset outcome returned by a crawl run."""

    platform: str
    post_id: str
    source_url: str
    kind: str
    status: str
    page_url: str = ""
    title: str = ""
    author: str = ""
    date: str = ""
    bucket: str = ""
    local_path: str = ""
    reason: str = ""
    width: int | None = None
    height: int | None = None
    sha256: str = ""


class CrawlSkip(PrepModel):
    """Non-downloaded or errored discovery/download record."""

    platform: str
    reason: str
    url: str = ""
    page_url: str = ""
    detail: str = ""


class CrawlResult(PrepModel):
    """Summary of a dry-run or applied crawl."""

    dry_run: bool
    platform: str
    staging_root: str
    dataset: str
    discovered: int
    downloaded: int
    would_download: int
    skipped_duplicates: int
    skipped_unsupported: int
    skipped_errors: int
    queries: list[str] = Field(default_factory=list)
    buckets: dict[str, int] = Field(default_factory=dict)
    items: list[CrawlItemResult] = Field(default_factory=list)
    skipped: list[CrawlSkip] = Field(default_factory=list)
    warnings: list[str] = Field(default_factory=list)
