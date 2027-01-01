"""Shared crawl download loop: dedupe, staging buckets, and manifest logging."""

from __future__ import annotations

import hashlib
import os
import shutil
import tempfile
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

from PIL import Image, ImageOps

from dataset_core.paths import VIDEO_EXTS, DatasetPrepError

from .http import CrawlHttpClient, CrawlHttpError, download_hls_with_ffmpeg
from .models import (
    CrawlItemResult,
    CrawlManifestEntry,
    CrawlMediaItem,
    CrawlResult,
    CrawlSkip,
)
from .staging import CrawlStaging, bucket_for

CRAWL_IMAGE_EXTS = frozenset({".jpg", ".jpeg", ".png", ".webp", ".avif", ".gif"})
CRAWL_VIDEO_EXTS = VIDEO_EXTS | frozenset({".gif"})


def _url_ext(url: str) -> str:
    path = unquote(urlparse(url).path)
    suffix = Path(path).suffix.lower()
    if suffix == ".m3u8":
        return ".mp4"
    return suffix


def _resolve_ext(item: CrawlMediaItem) -> str | None:
    raw_ext = _url_ext(item.source_url)
    ext = item.ext.strip().lower() if item.ext else raw_ext
    if ext and not ext.startswith("."):
        ext = f".{ext}"
    if not ext:
        ext = raw_ext
    if ext == ".m3u8":
        ext = ".mp4"
    allowed = CRAWL_IMAGE_EXTS if item.kind == "image" else CRAWL_VIDEO_EXTS
    if ext in allowed:
        return ext
    if raw_ext in allowed:
        return raw_ext
    return None


def _is_hls_url(url: str) -> bool:
    return urlparse(url).path.lower().endswith(".m3u8")


def _size_str(width: int | None, height: int | None) -> str:
    if width is not None and height is not None:
        return f"{width}x{height}"
    return ""


def _probe_image_size(path: Path) -> tuple[int, int] | None:
    try:
        with Image.open(path) as raw:
            oriented = ImageOps.exif_transpose(raw)
            return oriented.size
    except Exception:  # noqa: BLE001 — non-critical dimension probe
        return None


def _sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        while chunk := stream.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def _install_file(source: Path, destination: Path) -> None:
    """Install source without clobbering an existing destination file."""
    if destination.exists():
        raise DatasetPrepError(f"Refusing to overwrite existing file: {destination}")
    destination.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.link(source, destination)
    except OSError:
        fd, temp_name = tempfile.mkstemp(
            prefix=f".{destination.stem}.",
            suffix=destination.suffix,
            dir=destination.parent,
        )
        os.close(fd)
        temp_path = Path(temp_name)
        try:
            shutil.copy2(source, temp_path)
            os.chmod(temp_path, 0o644)
            if destination.exists():
                raise DatasetPrepError(
                    f"Refusing to overwrite existing file: {destination}"
                )
            os.link(temp_path, destination)
        finally:
            temp_path.unlink(missing_ok=True)


def _item_result(
    item: CrawlMediaItem,
    *,
    status: str,
    reason: str = "",
    bucket: str = "",
    local_path: str = "",
    width: int | None = None,
    height: int | None = None,
    sha256: str = "",
) -> CrawlItemResult:
    return CrawlItemResult(
        platform=item.platform,
        post_id=item.post_id,
        source_url=item.source_url,
        kind=item.kind,
        status=status,
        page_url=item.page_url,
        title=item.title,
        author=item.author,
        date=item.date,
        bucket=bucket,
        local_path=local_path,
        reason=reason,
        width=width if width is not None else item.width,
        height=height if height is not None else item.height,
        sha256=sha256,
    )


class CrawlRunner:
    """Execute discovery -> download -> staging pipeline for one crawl query."""

    def __init__(
        self,
        *,
        staging: CrawlStaging,
        client: CrawlHttpClient,
        platform: str,
        query_label: str,
        query_params: dict[str, Any],
        dry_run: bool,
        lowres_short_side: int,
        limit: int,
    ) -> None:
        self.staging = staging
        self.client = client
        self.platform = platform
        self.query_label = query_label
        self.query_params = query_params
        self.dry_run = dry_run
        self.lowres_short_side = lowres_short_side
        self.limit = limit
        self.known_urls, self.known_hashes, self.manifest_warnings = (
            staging.load_known()
        )

    def _download_to_temp(
        self,
        item: CrawlMediaItem,
        ext: str,
        temp_dir: Path,
    ) -> tuple[Path, str]:
        urls = [item.source_url]
        urls.extend(url for url in item.fallback_urls if url and url != item.source_url)
        last_error: Exception | None = None
        for url in urls:
            fd, temp_name = tempfile.mkstemp(prefix="crawl_", suffix=ext, dir=temp_dir)
            os.close(fd)
            temp_path = Path(temp_name)
            try:
                if _is_hls_url(url):
                    download_hls_with_ffmpeg(
                        url,
                        temp_path,
                        headers=item.headers or None,
                        timeout_seconds=max(600.0, self.client.timeout * 10),
                    )
                else:
                    media = self.client.get_bytes(url, headers=item.headers or None)
                    if not media.body:
                        raise DatasetPrepError(f"Empty response body for {url}")
                    content_type = media.content_type
                    if (
                        content_type.startswith("text/")
                        or "html" in content_type
                        or "json" in content_type
                        or "xml" in content_type
                    ):
                        raise DatasetPrepError(
                            f"Unexpected content type {content_type!r} for {url}"
                        )
                    temp_path.write_bytes(media.body)
                    os.chmod(temp_path, 0o644)
                return temp_path, _sha256_file(temp_path)
            except (CrawlHttpError, DatasetPrepError, OSError) as exc:
                temp_path.unlink(missing_ok=True)
                last_error = exc
        raise DatasetPrepError(
            f"All media URLs failed for {item.source_url}: {last_error}"
        )

    def run(
        self,
        items: Iterable[CrawlMediaItem],
        *,
        warnings: list[str] | None = None,
    ) -> CrawlResult:
        result_warnings = list(warnings or []) + list(self.manifest_warnings)
        items_out: list[CrawlItemResult] = []
        skips: list[CrawlSkip] = []
        bucket_counts: dict[str, int] = {}
        seen_urls: set[str] = set()
        known_urls = set(self.known_urls)
        known_hashes = set(self.known_hashes)
        discovered = 0
        downloaded = 0
        would_download = 0
        skipped_duplicates = 0
        skipped_unsupported = 0
        skipped_errors = 0

        if not self.dry_run:
            self.staging.ensure_dirs()
        temp_context: tempfile.TemporaryDirectory[str] | None = (
            tempfile.TemporaryDirectory(prefix=".crawl_tmp_", dir=self.staging.root)
            if not self.dry_run
            else None
        )
        temp_dir = Path(temp_context.name) if temp_context else None

        try:
            try:
                for item in items:
                    if discovered >= self.limit:
                        break
                    discovered += 1
                    ext = _resolve_ext(item)
                    if ext is None:
                        skipped_unsupported += 1
                        reason = (
                            "unsupported_media_type:"
                            f"{item.ext or _url_ext(item.source_url) or 'unknown'}"
                        )
                        items_out.append(
                            _item_result(item, status="skipped", reason=reason)
                        )
                        skips.append(
                            CrawlSkip(
                                platform=self.platform,
                                url=item.source_url,
                                page_url=item.page_url,
                                reason=reason,
                            )
                        )
                        continue
                    if not item.source_url.startswith(("http://", "https://")):
                        skipped_unsupported += 1
                        items_out.append(
                            _item_result(item, status="skipped", reason="invalid_url")
                        )
                        skips.append(
                            CrawlSkip(
                                platform=self.platform,
                                url=item.source_url,
                                page_url=item.page_url,
                                reason="invalid_url",
                            )
                        )
                        continue
                    if item.source_url in seen_urls or item.source_url in known_urls:
                        skipped_duplicates += 1
                        reason = (
                            "duplicate_url"
                            if item.source_url in seen_urls
                            else "already_in_manifest"
                        )
                        items_out.append(
                            _item_result(item, status="skip_duplicate", reason=reason)
                        )
                        skips.append(
                            CrawlSkip(
                                platform=self.platform,
                                url=item.source_url,
                                page_url=item.page_url,
                                reason=reason,
                            )
                        )
                        continue
                    seen_urls.add(item.source_url)

                    if self.dry_run:
                        bucket = bucket_for(
                            item.kind,
                            item.width,
                            item.height,
                            self.lowres_short_side,
                        )
                        dest = self.staging.plan_destination(item, bucket, ext)
                        would_download += 1
                        bucket_counts[bucket] = bucket_counts.get(bucket, 0) + 1
                        items_out.append(
                            _item_result(
                                item,
                                status="would_download",
                                bucket=bucket,
                                local_path=str(dest),
                            )
                        )
                        continue

                    assert temp_dir is not None
                    try:
                        temp_path, digest = self._download_to_temp(item, ext, temp_dir)
                    except (DatasetPrepError, OSError) as exc:
                        skipped_errors += 1
                        items_out.append(
                            _item_result(
                                item, status="skipped", reason="download_error"
                            )
                        )
                        skips.append(
                            CrawlSkip(
                                platform=self.platform,
                                url=item.source_url,
                                page_url=item.page_url,
                                reason="download_error",
                                detail=str(exc),
                            )
                        )
                        continue

                    if digest in known_hashes:
                        temp_path.unlink(missing_ok=True)
                        skipped_duplicates += 1
                        items_out.append(
                            _item_result(
                                item,
                                status="skip_duplicate",
                                reason="duplicate_sha256",
                                sha256=digest,
                            )
                        )
                        skips.append(
                            CrawlSkip(
                                platform=self.platform,
                                url=item.source_url,
                                page_url=item.page_url,
                                reason="duplicate_sha256",
                                detail=f"sha256:{digest[:12]}",
                            )
                        )
                        continue

                    width, height = item.width, item.height
                    if item.kind == "image":
                        probed = _probe_image_size(temp_path)
                        if probed is not None:
                            width, height = probed
                    bucket = bucket_for(
                        item.kind, width, height, self.lowres_short_side
                    )
                    try:
                        dest = self.staging.plan_destination(item, bucket, ext)
                        _install_file(temp_path, dest)
                    except (DatasetPrepError, OSError) as exc:
                        temp_path.unlink(missing_ok=True)
                        skipped_errors += 1
                        items_out.append(
                            _item_result(item, status="skipped", reason="install_error")
                        )
                        skips.append(
                            CrawlSkip(
                                platform=self.platform,
                                url=item.source_url,
                                page_url=item.page_url,
                                reason="install_error",
                                detail=str(exc),
                            )
                        )
                        continue
                    temp_path.unlink(missing_ok=True)

                    known_urls.add(item.source_url)
                    known_hashes.add(digest)
                    entry = CrawlManifestEntry(
                        local_path=str(dest),
                        source_url=item.source_url,
                        page_url=item.page_url,
                        platform=item.platform,
                        post_id=item.post_id,
                        sha256=digest,
                        bucket=bucket,
                        kind=item.kind,
                        downloaded_at=datetime.now(UTC).isoformat(timespec="seconds"),
                        title=item.title,
                        author=item.author,
                        date=item.date,
                        original_size=_size_str(width, height),
                        query=self.query_label,
                    )
                    self.staging.append_manifest(entry)
                    downloaded += 1
                    bucket_counts[bucket] = bucket_counts.get(bucket, 0) + 1
                    items_out.append(
                        _item_result(
                            item,
                            status="downloaded",
                            bucket=bucket,
                            local_path=str(dest),
                            width=width,
                            height=height,
                            sha256=digest,
                        )
                    )
            except DatasetPrepError as exc:
                skipped_errors += 1
                skips.append(
                    CrawlSkip(
                        platform=self.platform,
                        reason="discovery_error",
                        detail=str(exc),
                    )
                )
                result_warnings.append(f"Discovery stopped: {exc}")
        finally:
            if temp_context is not None:
                temp_context.cleanup()

        result = CrawlResult(
            dry_run=self.dry_run,
            platform=self.platform,
            staging_root=str(self.staging.root),
            dataset=self.staging.slug,
            discovered=discovered,
            downloaded=downloaded,
            would_download=would_download,
            skipped_duplicates=skipped_duplicates,
            skipped_unsupported=skipped_unsupported,
            skipped_errors=skipped_errors,
            queries=[self.query_label],
            buckets=bucket_counts,
            items=items_out,
            skipped=skips,
            warnings=result_warnings,
        )
        if not self.dry_run:
            self.staging.record_run(result)
        return result
