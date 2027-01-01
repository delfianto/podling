"""Bunkr album/viewer discovery with jsCDN extraction and URL signing."""

from __future__ import annotations

import json
import re
from collections.abc import Iterator
from typing import Any
from urllib.parse import quote, urljoin, urlparse

from dataset_core.config import PrepConfig
from dataset_core.paths import DatasetPrepError
from dataset_crawl.http import CrawlHttpClient
from dataset_crawl.models import CrawlMediaItem

from .base import host_matches, make_media_item, page_origin, url_suffix
from .html import parse_html

BUNKR_DOMAINS = (
    "bunkr.ac",
    "bunkr.black",
    "bunkr.cat",
    "bunkr.ci",
    "bunkr.cr",
    "bunkr.fi",
    "bunkr.is",
    "bunkr.la",
    "bunkr.media",
    "bunkr.org",
    "bunkr.ph",
    "bunkr.pk",
    "bunkr.ps",
    "bunkr.red",
    "bunkr.ru",
    "bunkr.si",
    "bunkr.site",
    "bunkr.sk",
    "bunkr.su",
    "bunkr.to",
    "bunkr.ws",
)


def _extract_json_array(html: str, marker: str) -> list[Any] | None:
    search_from = 0
    decoder = json.JSONDecoder()
    while True:
        index = html.find(marker, search_from)
        if index == -1:
            return None
        equals = html.find("=", index + len(marker))
        if equals != -1:
            start = html.find("[", equals)
            if start != -1:
                try:
                    parsed, _end = decoder.raw_decode(html[start:])
                except ValueError:
                    parsed = None
                if isinstance(parsed, list):
                    return parsed
        search_from = index + len(marker)


def _bunkr_slug_from_viewer(url: str) -> str:
    parts = [part for part in urlparse(url).path.split("/") if part]
    if len(parts) >= 2:
        return parts[-1]
    return "file"


def _collect_album_entries(client: CrawlHttpClient, url: str) -> list[tuple[str, str]]:
    page_html = client.get_text(url)
    origin = page_origin(url)
    entries: list[tuple[str, str]] = []

    album_files = _extract_json_array(page_html, "albumFiles")
    if album_files:
        for item in album_files:
            if not isinstance(item, dict):
                continue
            slug = str(item.get("slug") or "").strip()
            if not slug:
                continue
            name = str(item.get("name") or slug)
            entries.append((f"{origin}/f/{slug}", name))
        if entries:
            return entries

    doc = parse_html(page_html)
    for script in doc.find_all("script"):
        if script.get("src"):
            continue
        text = script.text_content()
        for match in re.finditer(r"=\s*(\[\s*\{.*?\}\s*\])\s*;", text, re.DOTALL):
            try:
                parsed = json.loads(match.group(1))
            except ValueError:
                continue
            if not isinstance(parsed, list):
                continue
            for item in parsed:
                if isinstance(item, dict) and isinstance(item.get("slug"), str):
                    slug = str(item["slug"]).strip()
                    if slug:
                        entries.append(
                            (f"{origin}/f/{slug}", str(item.get("name") or slug))
                        )
            if entries:
                return entries

    seen: set[str] = set()
    for anchor in doc.find_all("a"):
        href = anchor.get("href")
        if "/f/" not in href:
            continue
        viewer_url = urljoin(url, href)
        if viewer_url in seen:
            continue
        seen.add(viewer_url)
        filename = ""
        for node in anchor.iter_descendants():
            classes = node.classes()
            if classes & {"name", "text-ellipsis"} or any(
                "name" in name for name in classes
            ):
                filename = node.text_content().strip()
                if filename:
                    break
        if not filename:
            filename = _bunkr_slug_from_viewer(viewer_url)
        entries.append((viewer_url, filename))
    return entries


def _extract_viewer(
    html: str, viewer_url: str, fallback_filename: str
) -> tuple[str, str]:
    if re.search(r"Server under maintenance", html, re.IGNORECASE):
        raise DatasetPrepError("bunkr server under maintenance")
    match = re.search(r'var\s+jsCDN\s*=\s*"([^"]+)"', html)
    raw_url = match.group(1).replace("\\", "") if match else ""
    if not raw_url:
        for pattern in (
            r"""<source\s+[^>]*src=["']([^"']+)["']""",
            r"""<video\s+[^>]*src=["']([^"']+)["']""",
            r"""<audio\s+[^>]*src=["']([^"']+)["']""",
        ):
            source_match = re.search(pattern, html, re.IGNORECASE)
            if source_match:
                raw_url = source_match.group(1).replace("\\", "")
                break
    if not raw_url:
        raise DatasetPrepError(f"Could not extract bunkr media URL from {viewer_url}")
    name_match = re.search(
        r"""<span[^>]+class=["'][^"']*name text-ellipsis[^"']*["'][^>]*>([^<]+)</span>""",
        html,
        re.IGNORECASE,
    )
    filename = (
        name_match.group(1).strip()
        if name_match and name_match.group(1).strip()
        else fallback_filename
    )
    return raw_url, filename


def _sign_url(client: CrawlHttpClient, raw_url: str) -> str:
    parsed = urlparse(raw_url)
    sign_url = "https://glb-apisign.cdn.cr/sign?path=" + quote(parsed.path, safe="")
    payload = client.get_json(sign_url)
    if (
        not isinstance(payload, dict)
        or not payload.get("token")
        or not payload.get("ex")
    ):
        raise DatasetPrepError("bunkr sign API returned unexpected shape")
    separator = "&" if "?" in raw_url else "?"
    return f"{raw_url}{separator}token={payload['token']}&ex={payload['ex']}"


class BunkrHoster:
    id = "bunkr"

    def matches(self, url: str) -> bool:
        return host_matches(url, BUNKR_DOMAINS)

    def discover(
        self,
        client: CrawlHttpClient,
        url: str,
        *,
        config: PrepConfig,
        limit: int | None = None,
    ) -> Iterator[CrawlMediaItem]:
        path = urlparse(url).path
        if path.startswith("/f/"):
            entries = [(url, _bunkr_slug_from_viewer(url))]
        else:
            entries = _collect_album_entries(client, url)

        for emitted, (viewer_url, filename) in enumerate(entries):
            viewer_html = client.get_text(viewer_url)
            raw_url, resolved_name = _extract_viewer(viewer_html, viewer_url, filename)
            signed_url = _sign_url(client, raw_url)
            slug = _bunkr_slug_from_viewer(viewer_url)
            ext = url_suffix(raw_url) or None
            yield make_media_item(
                platform=self.id,
                source_url=signed_url,
                post_id=slug,
                page_url=viewer_url,
                title=resolved_name,
                ext=ext,
                index=0,
            )
            if limit is not None and emitted + 1 >= limit:
                return
