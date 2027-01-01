"""GirlsReleased API gallery crawler ported from clanker-media-dl."""

from __future__ import annotations

import math
import re
import time
from collections.abc import Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime
from urllib.parse import quote, unquote, urlparse

from dataset_core.config import PrepConfig
from dataset_core.paths import DatasetPrepError
from dataset_crawl.http import CrawlHttpClient, CrawlHttpError
from dataset_crawl.models import CrawlMediaItem

from .base import host_matches, kind_for_url, make_media_item, page_origin
from .resolvers import resolve_leaf, thumbnail_to_full


@dataclass(frozen=True)
class ParsedSetFile:
    viewer_url: str
    thumbnail_url: str
    filename: str


@dataclass(frozen=True)
class ParsedSet:
    name: str
    site: str
    model: str
    posted_at: int | None
    files: list[ParsedSetFile] = field(default_factory=list)


def _model_name(models: object) -> str:
    if (
        isinstance(models, list)
        and models
        and isinstance(models[0], (list, tuple))
        and len(models[0]) > 1
        and models[0][1]
    ):
        return str(models[0][1])
    return ""


def parse_posted_at(raw: object) -> int | None:
    if isinstance(raw, bool) or raw is None:
        return None
    if not isinstance(raw, (str, int, float)):
        return None
    try:
        value = float(raw)
    except (TypeError, ValueError):
        return None
    if not math.isfinite(value):
        return None
    seconds = int(value / 1000) if value > 1e11 else int(value)
    if seconds < 946684800 or seconds > int(time.time()) + 86400:
        return None
    return seconds


def parse_set(data: object) -> ParsedSet | None:
    if not isinstance(data, dict):
        return None
    set_value = data.get("set")
    if not isinstance(set_value, (list, dict)):
        return None
    if isinstance(set_value, list):
        if len(set_value) < 5:
            return None
        name = str(set_value[1] or "")
        posted_at = parse_posted_at(set_value[2])
        site = str(set_value[3] or "")
        files_array: object = set_value[4]
        model = _model_name(set_value[5] if len(set_value) > 5 else None)
    else:
        name = str(set_value.get("name") or "")
        site = str(set_value.get("site") or "")
        posted_at = parse_posted_at(set_value.get("date"))
        files_array = set_value.get("images")
        model = _model_name(set_value.get("models"))
    if not isinstance(files_array, list):
        return None

    files: list[ParsedSetFile] = []
    for entry in files_array:
        if not isinstance(entry, list) or len(entry) < 5:
            continue
        viewer_url = str(entry[3] or "")
        thumbnail_url = str(entry[4] or "")
        original_filename = str(entry[5] or "") if len(entry) > 5 else ""
        if not viewer_url and not thumbnail_url:
            continue
        if viewer_url.startswith("/set/"):
            continue
        if viewer_url.startswith("/"):
            absolute_viewer = f"https://girlsreleased.com{viewer_url}"
        else:
            absolute_viewer = viewer_url
        filename = (
            original_filename
            or absolute_viewer.rstrip("/").rsplit("/", 1)[-1]
            or "file"
        )
        files.append(
            ParsedSetFile(
                viewer_url=absolute_viewer,
                thumbnail_url=thumbnail_url,
                filename=filename,
            )
        )
    return ParsedSet(
        name=name,
        site=site,
        model=model,
        posted_at=posted_at,
        files=files,
    )


def _format_posted_timestamp(posted_at: int | None) -> str:
    if posted_at is None:
        return ""
    moment = datetime.fromtimestamp(posted_at, tz=UTC)
    return moment.strftime("%Y.%m.%d_%H.%M.%S")


def _dotify(value: str) -> str:
    cleaned = re.sub(r"[\s/\\]+", ".", value.strip())
    cleaned = re.sub(r"\.{2,}", ".", cleaned)
    return cleaned.strip(".")


def derive_gallery_name(
    site: str,
    model: str,
    name: str,
    posted_at: int | None = None,
) -> str:
    studio = re.sub(r"\.[a-z]{2,6}$", "", site, flags=re.IGNORECASE)
    if studio:
        studio = studio[:1].upper() + studio[1:]
    gallery_name = name
    if model.strip():
        gallery_name = re.sub(
            rf"^{re.escape(model.strip())}\s*-\s*|\s*-\s*{re.escape(model.strip())}",
            "",
            gallery_name,
            flags=re.IGNORECASE,
        )
    if site.strip():
        gallery_name = re.sub(
            rf"^{re.escape(site.strip())}\s*-\s*|\s*-\s*{re.escape(site.strip())}",
            "",
            gallery_name,
            flags=re.IGNORECASE,
        )
    segment = "_".join(
        part
        for part in (
            _format_posted_timestamp(posted_at),
            _dotify(model),
            _dotify(gallery_name),
        )
        if part
    )
    return f"{studio}/{segment}" if studio else segment


def _posted_iso(posted_at: int | None) -> str:
    if posted_at is None:
        return ""
    return datetime.fromtimestamp(posted_at, tz=UTC).isoformat(timespec="seconds")


def _auth_headers(config: PrepConfig) -> dict[str, str]:
    token = config.crawl.girlsreleased_token.strip()
    return {"x-token": token} if token else {}


def _iter_set_items(
    client: CrawlHttpClient,
    base_url: str,
    set_id: str,
    headers: dict[str, str],
    *,
    limit: int | None = None,
) -> Iterator[CrawlMediaItem]:
    payload = client.get_json(f"{base_url}/api/0.2/set/{set_id}", headers=headers)
    if not isinstance(payload, dict):
        raise CrawlHttpError(f"Unexpected GirlsReleased set payload for {set_id}")
    parsed = parse_set(payload)
    if parsed is None:
        return
    date = _posted_iso(parsed.posted_at)
    for index, file in enumerate(parsed.files):
        direct = thumbnail_to_full(file.thumbnail_url)
        filename = file.filename
        if direct is None:
            resolution = resolve_leaf(client, file.viewer_url)
            direct = resolution.url
            filename = resolution.filename or file.filename
        yield make_media_item(
            platform="girlsreleased",
            source_url=direct,
            post_id=set_id,
            page_url=file.viewer_url,
            title=parsed.name or filename,
            author=parsed.model,
            date=date,
            kind=kind_for_url(direct, default="image"),
            index=index,
        )
        if limit is not None and index + 1 >= limit:
            return


def _iter_site_items(
    client: CrawlHttpClient,
    base_url: str,
    site: str,
    model_id: str | None,
    headers: dict[str, str],
    *,
    limit: int | None = None,
) -> Iterator[CrawlMediaItem]:
    emitted = 0
    seen_ids: set[int] = set()
    for page in range(1, 201):
        path = f"/api/0.3/sets/site/{quote(site, safe='')}"
        if model_id:
            path += f"/model/{quote(model_id, safe='')}"
        path += f"/sort/date/page/{page}"
        try:
            payload = client.get_json(base_url + path, headers=headers)
        except CrawlHttpError:
            if page == 1:
                raise
            break
        if not isinstance(payload, dict):
            raise CrawlHttpError(
                f"Unexpected GirlsReleased listing payload on page {page}"
            )
        sets = payload.get("sets")
        if not isinstance(sets, list) or not sets:
            break
        for entry in sets:
            if not isinstance(entry, list) or not entry:
                continue
            try:
                set_id = int(entry[0])
            except (TypeError, ValueError):
                continue
            if set_id in seen_ids:
                continue
            seen_ids.add(set_id)
            remaining = None if limit is None else limit - emitted
            if remaining is not None and remaining <= 0:
                return
            for item in _iter_set_items(
                client,
                base_url,
                str(set_id),
                headers,
                limit=remaining,
            ):
                yield item
                emitted += 1
                if limit is not None and emitted >= limit:
                    return
        if len(sets) <= 100:
            break


class GirlsReleasedHoster:
    id = "girlsreleased"

    def matches(self, url: str) -> bool:
        return host_matches(url, ("girlsreleased.com",))

    def discover(
        self,
        client: CrawlHttpClient,
        url: str,
        *,
        config: PrepConfig,
        limit: int | None = None,
    ) -> Iterator[CrawlMediaItem]:
        parsed = urlparse(url)
        path = parsed.path
        base_url = page_origin(url) or "https://girlsreleased.com"
        headers = _auth_headers(config)
        if "/set/" in path:
            match = re.search(r"/set/(\d+)", path)
            if not match:
                raise DatasetPrepError(f"Invalid GirlsReleased set URL: {url}")
            yield from _iter_set_items(
                client,
                base_url,
                match.group(1),
                headers,
                limit=limit,
            )
            return
        site_match = re.match(r"^/site/([^/]+)(?:/model/([^/]+))?", path)
        if site_match:
            site = unquote(site_match.group(1))
            model_id = unquote(site_match.group(2)) if site_match.group(2) else None
            yield from _iter_site_items(
                client,
                base_url,
                site,
                model_id,
                headers,
                limit=limit,
            )
            return
        raise DatasetPrepError(
            f"Unsupported GirlsReleased URL (expected /site/... or /set/...): {url}"
        )
