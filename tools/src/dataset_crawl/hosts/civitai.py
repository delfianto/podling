"""Civitai model/image discovery via the public REST API."""

from __future__ import annotations

import re
from collections.abc import Iterator
from pathlib import PurePosixPath
from typing import Any
from urllib.parse import parse_qs, quote, unquote, urlparse, urlsplit, urlunsplit

from dataset_core.config import PrepConfig
from dataset_core.paths import DatasetPrepError
from dataset_crawl.http import CrawlHttpClient
from dataset_crawl.models import CrawlMediaItem

from .base import host_matches, kind_for_url, make_media_item, url_suffix

_CIVITAI_CDN = "https://image.civitai.com/xG1nkqKTMzGDvpLrqFT7WA"
_ALLOWED_MEDIA_HOSTS = frozenset({"image.civitai.com", "blobs-b2.civitai.com"})


def _original_url(raw_url: str, filename: str) -> str:
    if raw_url.startswith("https://"):
        parsed = urlsplit(raw_url)
        hostname = (parsed.hostname or "").lower()
        if hostname not in _ALLOWED_MEDIA_HOSTS:
            raise DatasetPrepError(f"Unsupported media host: {hostname}")
        if hostname == "image.civitai.com":
            segments = parsed.path.split("/")
            if len(segments) < 5:
                raise DatasetPrepError("Unrecognized Civitai media URL")
            segments[3] = "original=true,metadata=keep"
            segments[4] = quote(filename, safe="")
            return urlunsplit(
                (
                    parsed.scheme,
                    parsed.netloc,
                    "/".join(segments),
                    parsed.query,
                    parsed.fragment,
                )
            )
        return raw_url
    if not re.fullmatch(r"[a-zA-Z0-9-]+", raw_url):
        raise DatasetPrepError("Unrecognized Civitai media ID")
    return (
        f"{_CIVITAI_CDN}/{raw_url}/original=true,metadata=keep/"
        f"{quote(filename, safe='')}"
    )


class CivitaiHoster:
    id = "civitai"

    def matches(self, url: str) -> bool:
        return host_matches(url, ("civitai.com", "civitai.red"))

    def _collect_images(self, client: CrawlHttpClient, url: str) -> list[Any] | None:
        parsed = urlparse(url)
        path = parsed.path
        model_match = re.match(r"^/models/(\d+)", path)
        if model_match:
            model_id = model_match.group(1)
            version_values = parse_qs(parsed.query).get("modelVersionId")
            version_id = version_values[0] if version_values else None
            if version_id:
                payload = client.get_json(
                    f"https://civitai.com/api/v1/model-versions/{version_id}"
                )
                if isinstance(payload, dict) and isinstance(
                    payload.get("images"), list
                ):
                    return payload["images"]
                return []
            payload = client.get_json(f"https://civitai.com/api/v1/models/{model_id}")
            images: list[Any] = []
            if isinstance(payload, dict):
                versions = payload.get("modelVersions")
                if isinstance(versions, list):
                    for version in versions:
                        if isinstance(version, dict) and isinstance(
                            version.get("images"), list
                        ):
                            images.extend(version["images"])
            return images

        image_match = re.match(r"^/images/(\d+)", path)
        if image_match:
            payload = client.get_json(
                "https://civitai.com/api/v1/images",
                params={"imageId": image_match.group(1), "limit": "100"},
            )
            if isinstance(payload, dict) and isinstance(payload.get("items"), list):
                return payload["items"]
            return []

        raise DatasetPrepError(
            f"Unsupported Civitai URL (expected /models/... or /images/...): {url}"
        )

    def discover(
        self,
        client: CrawlHttpClient,
        url: str,
        *,
        config: PrepConfig,
        limit: int | None = None,
    ) -> Iterator[CrawlMediaItem]:
        images = self._collect_images(client, url)
        if not images:
            return
        seen_ids: set[str] = set()
        emitted = 0
        for image in images:
            if not isinstance(image, dict):
                continue
            raw_id = image.get("id")
            raw_url = str(image.get("url") or "")
            if raw_id is None or not raw_url:
                continue
            image_id = str(raw_id)
            if image_id in seen_ids:
                continue
            seen_ids.add(image_id)
            declared_type = str(image.get("type") or "").lower()
            kind = kind_for_url(
                raw_url,
                default="video" if declared_type == "video" else "image",
            )
            filename = PurePosixPath(unquote(urlparse(raw_url).path)).name
            if not filename:
                filename = f"{image_id}.{'mp4' if kind == 'video' else 'png'}"
            source_url = _original_url(raw_url, filename)
            width = image.get("width")
            height = image.get("height")
            yield make_media_item(
                platform=self.id,
                source_url=source_url,
                post_id=image_id,
                page_url=f"https://civitai.com/images/{image_id}",
                author=str(image.get("username") or ""),
                date=str(image.get("createdAt") or ""),
                kind=kind,
                width=width if isinstance(width, int) else None,
                height=height if isinstance(height, int) else None,
                ext=url_suffix(source_url) or None,
                index=0,
            )
            emitted += 1
            if limit is not None and emitted >= limit:
                return
