"""Shared helpers for ImgBB/JPG6-style `.list-item[data-object]` galleries."""

from __future__ import annotations

import json
from urllib.parse import unquote, urljoin, urlparse

from .html import parse_html


def parse_data_object_items(html: str, page_url: str) -> list[tuple[str, str, str]]:
    """Return `(image_url, filename, viewer_url)` entries from `.list-item` nodes."""
    doc = parse_html(html)
    results: list[tuple[str, str, str]] = []
    for node in doc.find_all(class_="list-item"):
        raw = node.get("data-object")
        if not raw:
            continue
        try:
            parsed = json.loads(unquote(raw))
        except (ValueError, TypeError):
            continue
        if not isinstance(parsed, dict):
            continue
        image = parsed.get("image")
        if not isinstance(image, dict):
            continue
        image_url = str(image.get("url") or "")
        if not image_url.startswith(("http://", "https://")):
            continue
        filename = str(image.get("filename") or parsed.get("filename") or "")
        if not filename:
            filename = unquote(urlparse(image_url).path.rsplit("/", 1)[-1])
        viewer = str(parsed.get("url_viewer") or "")
        if not viewer.startswith(("http://", "https://")):
            viewer = page_url
        results.append((image_url, filename or "file", viewer))
    return results


def extract_btn_download(html: str, page_url: str) -> tuple[str, str] | None:
    """Extract `(image_url, filename)` from an `a.btn-download` viewer page."""
    doc = parse_html(html)
    for anchor in doc.find_all("a"):
        if not anchor.has_class("btn-download"):
            continue
        href = anchor.get("href")
        if href:
            return urljoin(page_url, href), anchor.get("download")
    for meta in doc.find_all("meta"):
        if meta.get("property").lower() == "og:image" and meta.get("content"):
            url = urljoin(page_url, meta.get("content"))
            return url, unquote(urlparse(url).path.rsplit("/", 1)[-1])
    return None
