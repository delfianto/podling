"""Leaf viewer resolvers ported from clanker-media-dl (imx, imagevenue, imagetwist)."""

from __future__ import annotations

import re
from dataclasses import dataclass
from urllib.parse import urlparse

from dataset_core.paths import DatasetPrepError
from dataset_crawl.http import CrawlHttpClient

from .base import IMAGE_EXTS, VIDEO_EXTS, host_matches, url_hostname, url_suffix

_IMAGETWIST_DOMAINS = (
    "imagetwist.com",
    "imagetwist.to",
    "imagetwist.info",
    "imagehaha.com",
    "imagehaha.to",
    "imagehaha.info",
)


@dataclass(frozen=True)
class LeafResolution:
    url: str
    filename: str = ""


def imx_matches(url: str) -> bool:
    return host_matches(url, ("imx.to",))


def imagevenue_matches(url: str) -> bool:
    host = url_hostname(url)
    if host.startswith("cdn-"):
        return False
    if url_suffix(url) in IMAGE_EXTS:
        return False
    return host_matches(url, ("imagevenue.com",))


def imagetwist_matches(url: str) -> bool:
    return host_matches(url, _IMAGETWIST_DOMAINS)


def thumbnail_to_full(thumb_url: str) -> str | None:
    """Convert an imx.to `/u/t/` thumbnail URL directly to its `/u/i/` full URL."""
    parsed = urlparse(thumb_url)
    host = (parsed.hostname or "").lower()
    if not (host == "imx.to" or host.endswith(".imx.to")):
        return None
    if "/u/t/" not in parsed.path:
        return None
    return thumb_url.replace("/u/t/", "/u/i/", 1)


def _secure(url: str) -> str:
    if url.startswith("//"):
        return f"https:{url}"
    if url.lower().startswith("http://"):
        return "https://" + url[7:]
    return url


def _resolve_imx(client: CrawlHttpClient, viewer_url: str) -> LeafResolution:
    html = client.post_form(
        viewer_url, form={"imgContinue": "Continue to your image..."}
    )
    img_match = re.search(
        r"""<img[^>]+src=["'](https://[^"']+\.(?:jpg|jpeg|png))["']""",
        html,
        re.IGNORECASE,
    )
    if not img_match or not img_match.group(1):
        raise DatasetPrepError(f"DEAD_LINK: imx.to image not found — {viewer_url}")
    title_match = re.search(
        r"<title>\s*(?:IMX\.to\s*/\s*)?([^<]+)</title>", html, re.IGNORECASE
    )
    filename = title_match.group(1).strip() if title_match else ""
    return LeafResolution(url=_secure(img_match.group(1)), filename=filename)


def _resolve_imagevenue(client: CrawlHttpClient, viewer_url: str) -> LeafResolution:
    # Prime any interstitial cookie, then re-read the viewer page.
    client.get_text(viewer_url, headers={"Cache-Control": "no-store"})
    html = client.get_text(viewer_url, headers={"Cache-Control": "no-cache"})

    img_match = re.search(
        r"""<img[^>]+class=["'][^"']*img-fluid[^"']*["'][^>]+src=["'](https?://[^"']+)["']""",
        html,
        re.IGNORECASE,
    )
    if not img_match:
        # Also accept src before class.
        img_match = re.search(
            r"""<img[^>]+src=["'](https?://[^"']+)["'][^>]+class=["'][^"']*img-fluid[^"']*["']""",
            html,
            re.IGNORECASE,
        )
    if not img_match:
        img_match = re.search(
            r"""<img[^>]+src=["'](https?://cdn[^"']+\.(?:jpg|jpeg|png|gif|webp)[^"']*)["']""",
            html,
            re.IGNORECASE,
        )
    if not img_match:
        img_match = re.search(
            r"""<meta[^>]+property=["']og:image["'][^>]+content=["'](https?://[^"']+)["']""",
            html,
            re.IGNORECASE,
        )
    if not img_match or not img_match.group(1):
        raise DatasetPrepError("Failed to extract image URL from ImageVenue page")
    title_match = re.search(r"<title>[^<]*?-\s*([^<]+)</title>", html, re.IGNORECASE)
    filename = title_match.group(1).strip() if title_match else ""
    return LeafResolution(url=_secure(img_match.group(1)), filename=filename)


def _resolve_imagetwist(client: CrawlHttpClient, viewer_url: str) -> LeafResolution:
    client.get_text(viewer_url, headers={"Cache-Control": "no-store"})
    html = client.get_text(viewer_url, headers={"Cache-Control": "no-cache"})

    pic_match = re.search(
        r"""<img\b[^>]*\bclass=["'][^"']*\bpic\b[^"']*["'][^>]*>""",
        html,
        re.IGNORECASE,
    )
    src = ""
    alt = ""
    if pic_match:
        tag = pic_match.group(0)
        src_match = re.search(r"""\bsrc=["']([^"']+)["']""", tag, re.IGNORECASE)
        alt_match = re.search(r"""\balt=["']([^"']*)["']""", tag, re.IGNORECASE)
        if src_match:
            src = src_match.group(1)
        if alt_match:
            alt = alt_match.group(1).strip()
    if not src:
        og_match = re.search(
            r"""<meta[^>]+property=["']og:image["'][^>]+content=["']([^"']+)["']""",
            html,
            re.IGNORECASE,
        )
        if og_match:
            src = og_match.group(1)
    if not src or src.startswith("/imgs/"):
        raise DatasetPrepError(f"DEAD_LINK: imagetwist image not found — {viewer_url}")
    return LeafResolution(url=_secure(src), filename=alt)


def resolve_leaf(client: CrawlHttpClient, viewer_url: str) -> LeafResolution:
    """Resolve a leaf image-viewer URL to a direct media URL."""
    parsed = urlparse(viewer_url)
    if parsed.scheme.lower() not in {"http", "https"} or not parsed.hostname:
        raise DatasetPrepError(f"Invalid viewer URL: {viewer_url!r}")
    secure_url = (
        "https://" + viewer_url[7:]
        if viewer_url.lower().startswith("http://")
        else viewer_url
    )
    if imx_matches(secure_url):
        return _resolve_imx(client, secure_url)
    if imagevenue_matches(secure_url):
        return _resolve_imagevenue(client, secure_url)
    if imagetwist_matches(secure_url):
        return _resolve_imagetwist(client, secure_url)
    if url_suffix(secure_url) in IMAGE_EXTS | VIDEO_EXTS:
        return LeafResolution(url=secure_url)
    raise DatasetPrepError(
        f"no leaf resolver for host: {url_hostname(secure_url) or parsed.netloc}"
    )


def leaf_resolver_id(url: str) -> str | None:
    if imx_matches(url):
        return "imx"
    if imagevenue_matches(url):
        return "imagevenue"
    if imagetwist_matches(url):
        return "imagetwist"
    return None
