"""Hermetic tests for ported hoster adapters, resolvers, and gallery crawling."""

from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, quote, urlparse

from PIL import Image

from dataset_core.config import PrepConfig, load_config
from dataset_core.paths import DatasetPrepError
from dataset_crawl.cli import main as crawl_cli_main
from dataset_crawl.gallery import crawl_gallery
from dataset_crawl.hosts.girlsreleased import (
    derive_gallery_name,
    parse_posted_at,
    parse_set,
)
from dataset_crawl.hosts.resolvers import (
    resolve_leaf,
    thumbnail_to_full,
)
from dataset_crawl.http import CrawlHttpClient, HttpResponse

_Handler = Callable[[str, dict[str, list[str]], str, bytes | None], HttpResponse]


def _png_bytes(
    size: tuple[int, int] = (640, 640),
    color: tuple[int, int, int] = (30, 110, 170),
) -> bytes:
    buf = io.BytesIO()
    Image.new("RGB", size, color).save(buf, format="PNG")
    return buf.getvalue()


def _json_response(url: str, payload: object, status: int = 200) -> HttpResponse:
    return HttpResponse(
        url=url,
        status=status,
        headers={"content-type": "application/json"},
        body=json.dumps(payload).encode("utf-8"),
    )


def _html_response(url: str, body: str, status: int = 200) -> HttpResponse:
    return HttpResponse(
        url=url,
        status=status,
        headers={"content-type": "text/html; charset=utf-8"},
        body=body.encode("utf-8"),
    )


def _media_response(
    url: str,
    body: bytes,
    content_type: str = "image/png",
) -> HttpResponse:
    return HttpResponse(
        url=url,
        status=200,
        headers={"content-type": content_type},
        body=body,
    )


class _Transport:
    def __init__(self, handler: _Handler) -> None:
        self.handler = handler
        self.requests: list[dict[str, Any]] = []

    def fetch(
        self,
        url: str,
        *,
        headers: Mapping[str, str],
        timeout: float,
        max_bytes: int,
        method: str = "GET",
        body: bytes | None = None,
    ) -> HttpResponse:
        parsed = urlparse(url)
        params = {key: list(values) for key, values in parse_qs(parsed.query).items()}
        lowered = {str(k).lower(): str(v) for k, v in headers.items()}
        self.requests.append(
            {
                "url": url,
                "params": params,
                "headers": lowered,
                "method": method,
                "body": body,
            }
        )
        return self.handler(url, params, method, body)


def _crawl_config(tmp: Path, extra: str = "") -> PrepConfig:
    cfg_path = tmp / "config.toml"
    cfg_path.write_text(
        f"[crawl]\nrequest_delay_seconds = 0\nmax_retries = 0\n{extra}",
        encoding="utf-8",
    )
    return load_config(cfg_path)


def _list_item_html(image_url: str, filename: str, viewer_url: str) -> str:
    payload = quote(
        json.dumps(
            {
                "image": {"url": image_url, "filename": filename},
                "url_viewer": viewer_url,
            }
        ),
        safe="",
    )
    return f'<div class="list-item" data-object="{payload}"></div>'


class ResolverTests(unittest.TestCase):
    def _client(self, handler: _Handler) -> tuple[CrawlHttpClient, _Transport]:
        transport = _Transport(handler)
        return (
            CrawlHttpClient(
                transport=transport,
                user_agent="test-agent",
                request_delay_seconds=0,
                max_retries=0,
            ),
            transport,
        )

    def test_thumbnail_transform_and_leaf_resolvers(self) -> None:
        self.assertEqual(
            thumbnail_to_full("https://imx.to/u/t/2026/04/27/abc.jpg"),
            "https://imx.to/u/i/2026/04/27/abc.jpg",
        )
        self.assertIsNone(thumbnail_to_full("https://imagevenue.com/u/t/x.jpg"))

        def imx_handler(
            url: str,
            params: dict[str, list[str]],
            method: str,
            body: bytes | None,
        ) -> HttpResponse:
            if url.startswith("https://imx.to/i/"):
                return _html_response(
                    url,
                    (
                        "<html><head><title>IMX.to / 17944566_tyg186_002.jpg"
                        "</title></head><body>"
                        '<img src="https://image.imx.to/u/i/x.jpg"></body></html>'
                    ),
                )
            if url == "https://imagevenue.com/photo":
                return _html_response(
                    url,
                    (
                        "<html><head><title>ImageVenue - photo.jpg</title></head>"
                        '<body><img class="img-fluid" '
                        'src="https://cdn-1.imagevenue.com/a.jpg"></body></html>'
                    ),
                )
            if url == "https://imagetwist.com/abc":
                return _html_response(
                    url,
                    (
                        '<img class="pic" src="https://cdn.imagetwist.com/x.jpg" '
                        'alt="pic name.jpg">'
                    ),
                )
            if url == "https://imagetwist.com/dead":
                return _html_response(url, "<html><body>removed</body></html>")
            return _json_response(url, {}, status=404)

        client, transport = self._client(imx_handler)
        res = resolve_leaf(client, "https://imx.to/i/abc")
        self.assertEqual(res.url, "https://image.imx.to/u/i/x.jpg")
        self.assertEqual(res.filename, "17944566_tyg186_002.jpg")
        post_requests = [r for r in transport.requests if r["method"] == "POST"]
        self.assertEqual(len(post_requests), 1)
        self.assertIn(b"imgContinue=", post_requests[0]["body"])

        transport.requests.clear()
        venue = resolve_leaf(client, "https://imagevenue.com/photo")
        self.assertEqual(venue.url, "https://cdn-1.imagevenue.com/a.jpg")
        self.assertEqual(venue.filename, "photo.jpg")
        venue_requests = [
            r for r in transport.requests if r["url"] == "https://imagevenue.com/photo"
        ]
        self.assertEqual(len(venue_requests), 2)
        self.assertEqual(venue_requests[0]["headers"]["cache-control"], "no-store")
        self.assertEqual(venue_requests[1]["headers"]["cache-control"], "no-cache")

        tw = resolve_leaf(client, "https://imagetwist.com/abc")
        self.assertEqual(tw.url, "https://cdn.imagetwist.com/x.jpg")
        self.assertEqual(tw.filename, "pic name.jpg")
        with self.assertRaises(DatasetPrepError):
            resolve_leaf(client, "https://imagetwist.com/dead")

        direct = resolve_leaf(client, "https://example.com/a.jpg")
        self.assertEqual(direct.url, "https://example.com/a.jpg")
        with self.assertRaises(DatasetPrepError):
            resolve_leaf(client, "https://example.com/unknown")


class HosterGalleryTests(unittest.TestCase):
    def test_imagebam_gallery_and_viewer(self) -> None:
        def handler(
            url: str,
            params: dict[str, list[str]],
            method: str,
            body: bytes | None,
        ) -> HttpResponse:
            if url == "https://www.imagebam.com/view/GAL123":
                return _html_response(
                    url,
                    (
                        '<h1 id="gallery-name">Album Name</h1>'
                        '<a class="thumbnail" href="/view/ABC1234">'
                        '<span class="title">pic1.jpg</span></a>'
                        '<a class="thumbnail" href="/view/DEF5678">'
                        '<span class="title">pic2.jpg</span></a>'
                    ),
                )
            if url == "https://www.imagebam.com/view/ABC1234":
                return _html_response(
                    url,
                    '<img class="main-image" '
                    'src="https://images2.imagebam.com/aa/bb/cc/ABC1234_o.jpg">',
                )
            if url == "https://www.imagebam.com/view/DEF5678":
                return _html_response(
                    url,
                    '<img class="main-image" '
                    'src="https://images2.imagebam.com/aa/bb/cc/DEF5678_o.jpg">',
                )
            if url == "https://www.imagebam.com/view/SINGLE1":
                return _html_response(
                    url,
                    '<img class="main-image" '
                    'src="https://images2.imagebam.com/aa/bb/cc/SINGLE1_o.jpg">',
                )
            return _html_response(url, "not found", 404)

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            cfg = _crawl_config(base)
            transport = _Transport(handler)
            result = crawl_gallery(
                base / "intake",
                "bam",
                "https://www.imagebam.com/view/GAL123",
                dry_run=True,
                config=cfg,
                transport=transport,
            )
            self.assertEqual(result.platform, "imagebam")
            self.assertEqual(result.discovered, 2)
            self.assertEqual(
                [item.source_url for item in result.items],
                [
                    "https://images2.imagebam.com/aa/bb/cc/ABC1234_o.jpg",
                    "https://images2.imagebam.com/aa/bb/cc/DEF5678_o.jpg",
                ],
            )
            self.assertEqual(
                [item.post_id for item in result.items],
                ["ABC1234", "DEF5678"],
            )
            self.assertEqual(result.items[0].title, "pic1.jpg")
            self.assertTrue(
                all(
                    r["headers"].get("cookie") == "nsfw_inter=1"
                    for r in transport.requests
                )
            )

            single = crawl_gallery(
                base / "intake",
                "bam_single",
                "https://www.imagebam.com/view/SINGLE1",
                dry_run=True,
                config=cfg,
                transport=_Transport(handler),
            )
            self.assertEqual(single.discovered, 1)
            self.assertEqual(single.items[0].post_id, "SINGLE1")

    def test_imgbox_gallery_transform_and_viewer(self) -> None:
        def handler(
            url: str,
            params: dict[str, list[str]],
            method: str,
            body: bytes | None,
        ) -> HttpResponse:
            if url == "https://imgbox.com/g/abc123":
                return _html_response(
                    url,
                    (
                        "<h1>Album - 2 images</h1>"
                        '<div id="gallery-view-content">'
                        '<img src="https://thumbs2.imgbox.com/bc/a4/z9X7y5W_b.jpg">'
                        '<img src="https://thumbs2.imgbox.com/aa/bb/otherid_t.png">'
                        "</div>"
                    ),
                )
            if url == "https://imgbox.com/z9X7y5W":
                return _html_response(
                    url,
                    (
                        '<div class="image-content" title="My Photo"></div>'
                        '<img id="img" '
                        'src="https://images2.imgbox.com/bc/a4/z9X7y5W_o.jpg">'
                    ),
                )
            return _html_response(url, "not found", 404)

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            cfg = _crawl_config(base)
            result = crawl_gallery(
                base / "intake",
                "box",
                "https://imgbox.com/g/abc123",
                dry_run=True,
                config=cfg,
                transport=_Transport(handler),
            )
            self.assertEqual(result.platform, "imgbox")
            self.assertEqual(
                [item.source_url for item in result.items],
                [
                    "https://images2.imgbox.com/bc/a4/z9X7y5W_o.jpg",
                    "https://images2.imgbox.com/aa/bb/otherid_o.png",
                ],
            )
            self.assertEqual(
                [item.post_id for item in result.items], ["z9X7y5W", "otherid"]
            )
            self.assertEqual(result.items[0].title, "Album")

            viewer = crawl_gallery(
                base / "intake",
                "box_single",
                "https://imgbox.com/z9X7y5W",
                dry_run=True,
                config=cfg,
                transport=_Transport(handler),
            )
            self.assertEqual(viewer.discovered, 1)
            self.assertEqual(viewer.items[0].title, "My Photo")

    def test_imgbb_pagination_and_jpg6_data_object(self) -> None:
        page1 = (
            "<h1>Album</h1>"
            + _list_item_html(
                "https://i.ibb.co/abc/pic1.jpg",
                "pic1.jpg",
                "https://ibb.co/abc",
            )
            + _list_item_html(
                "https://i.ibb.co/def/pic2.jpg",
                "pic2.jpg",
                "https://ibb.co/def",
            )
            + '<div class="content-listing-pagination">'
            '<div class="pagination-next"><a href="/album/xyz?page=2">next</a>'
            "</div></div>"
        )
        page2 = _list_item_html(
            "https://i.ibb.co/ghi/pic3.jpg",
            "pic3.jpg",
            "https://ibb.co/ghi",
        )
        jpg6_album = "<h1>JPG6 Album</h1>" + _list_item_html(
            "https://simp6.cuckcapital.cr/images4/IMG_49747.jpg",
            "IMG_49747.jpg",
            "https://jpg6.su/img/abc123",
        )

        def handler(
            url: str,
            params: dict[str, list[str]],
            method: str,
            body: bytes | None,
        ) -> HttpResponse:
            if url == "https://ibb.co/album/xyz":
                return _html_response(url, page1)
            if url == "https://ibb.co/album/xyz?page=2":
                return _html_response(url, page2)
            if url == "https://ibb.co/abc":
                return _html_response(
                    url,
                    '<a class="btn-download" '
                    'href="https://i.ibb.co/abc/pic1.jpg" '
                    'download="pic1.jpg">Download</a>',
                )
            if url == "https://jpg6.su/album/xyz":
                return _html_response(url, jpg6_album)
            return _html_response(url, "not found", 404)

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            cfg = _crawl_config(base)
            album = crawl_gallery(
                base / "intake",
                "ibb",
                "https://ibb.co/album/xyz",
                dry_run=True,
                config=cfg,
                transport=_Transport(handler),
            )
            self.assertEqual(album.platform, "imgbb")
            self.assertEqual(album.discovered, 3)
            self.assertEqual(
                [item.post_id for item in album.items], ["abc", "def", "ghi"]
            )
            self.assertEqual(album.items[0].title, "pic1.jpg")

            viewer = crawl_gallery(
                base / "intake",
                "ibb_viewer",
                "https://ibb.co/abc",
                dry_run=True,
                config=cfg,
                transport=_Transport(handler),
            )
            self.assertEqual(viewer.discovered, 1)
            self.assertEqual(
                viewer.items[0].source_url, "https://i.ibb.co/abc/pic1.jpg"
            )
            self.assertEqual(viewer.items[0].post_id, "abc")

            jpg6 = crawl_gallery(
                base / "intake",
                "jpg6",
                "https://jpg6.su/album/xyz",
                dry_run=True,
                config=cfg,
                transport=_Transport(handler),
            )
            self.assertEqual(jpg6.platform, "jpg6")
            self.assertEqual(jpg6.discovered, 1)
            self.assertEqual(
                jpg6.items[0].source_url,
                "https://simp6.cuckcapital.cr/images4/IMG_49747.jpg",
            )
            self.assertEqual(jpg6.items[0].post_id, "abc123")

    def test_erome_album_apply_sends_referer(self) -> None:
        album_html = (
            '<h1 class="album-title-page">Test Album</h1>'
            '<div class="media-group"><div class="img" '
            'data-src="https://s11.erome.com/713/5Dm0diFU/img.jpeg"></div></div>'
            '<div class="media-group"><video>'
            '<source src="https://v11.erome.com/713/5Dm0diFU/clip.mp4">'
            "</video></div>"
            '<div class="media-group"><img class="img-front" '
            'src="https://s11.erome.com/713/5Dm0diFU/fallback.jpg"></div>'
        )

        def handler(
            url: str,
            params: dict[str, list[str]],
            method: str,
            body: bytes | None,
        ) -> HttpResponse:
            if url == "https://www.erome.com/a/abc123":
                return _html_response(url, album_html)
            if url == "https://s11.erome.com/713/5Dm0diFU/img.jpeg":
                return _media_response(url, _png_bytes((640, 640)))
            if url == "https://v11.erome.com/713/5Dm0diFU/clip.mp4":
                return _media_response(url, b"video-bytes", "video/mp4")
            if url == "https://s11.erome.com/713/5Dm0diFU/fallback.jpg":
                return _media_response(url, _png_bytes((600, 600)))
            return _html_response(url, "not found", 404)

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            cfg = _crawl_config(base)
            dry = crawl_gallery(
                base / "intake",
                "erome",
                "https://www.erome.com/a/abc123",
                dry_run=True,
                config=cfg,
                transport=_Transport(handler),
            )
            self.assertEqual(dry.platform, "erome")
            self.assertEqual(dry.discovered, 3)
            self.assertEqual(
                [item.kind for item in dry.items], ["image", "video", "image"]
            )
            self.assertEqual(dry.buckets, {"stills": 2, "video_raw": 1})

            transport = _Transport(handler)
            applied = crawl_gallery(
                base / "intake",
                "erome",
                "https://www.erome.com/a/abc123",
                dry_run=False,
                config=cfg,
                transport=transport,
            )
            self.assertEqual(applied.downloaded, 3)
            self.assertEqual(applied.skipped_errors, 0)
            root = base / "intake" / "erome"
            self.assertTrue((root / "stills" / "erome_abc123_01.jpeg").is_file())
            self.assertTrue((root / "video_raw" / "erome_abc123_02.mp4").is_file())
            self.assertTrue((root / "stills" / "erome_abc123_03.jpg").is_file())
            media_requests = [
                r for r in transport.requests if "/713/5Dm0diFU/" in r["url"]
            ]
            self.assertEqual(len(media_requests), 3)
            self.assertTrue(
                all(
                    r["headers"].get("referer") == "https://www.erome.com/"
                    for r in media_requests
                )
            )
            entries = [
                json.loads(line)
                for line in (
                    (root / "_crawl_meta" / "manifest.jsonl")
                    .read_text(encoding="utf-8")
                    .strip()
                    .splitlines()
                )
            ]
            self.assertEqual({entry["platform"] for entry in entries}, {"erome"})

    def test_bunkr_album_signing_and_viewer_extraction(self) -> None:
        album_html = (
            "<script>window.albumFiles = "
            '[{"slug":"file1","name":"First.jpg"},'
            '{"slug":"file2","name":"Second.mp4"}];</script>'
        )

        def handler(
            url: str,
            params: dict[str, list[str]],
            method: str,
            body: bytes | None,
        ) -> HttpResponse:
            parsed = urlparse(url)
            if url == "https://bunkr.si/a/alb1":
                return _html_response(url, album_html)
            if url == "https://bunkr.si/f/file1":
                return _html_response(
                    url,
                    (
                        '<script>var jsCDN = "https:\\/\\/cdn.bunkr.si\\/file1.jpg";'
                        "</script>"
                        '<span class="name text-ellipsis">First.jpg</span>'
                    ),
                )
            if url == "https://bunkr.si/f/file2":
                return _html_response(
                    url,
                    ('<video><source src="https://cdn.bunkr.si/file2.mp4"></video>'),
                )
            if parsed.netloc == "glb-apisign.cdn.cr":
                return _json_response(url, {"token": "tok1", "ex": "123"})
            if url.startswith("https://cdn.bunkr.si/file1.jpg"):
                return _media_response(url, _png_bytes((640, 640)))
            if url.startswith("https://cdn.bunkr.si/file2.mp4"):
                return _media_response(url, b"video-bytes", "video/mp4")
            return _html_response(url, "not found", 404)

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            cfg = _crawl_config(base)
            transport = _Transport(handler)
            dry = crawl_gallery(
                base / "intake",
                "bunkr",
                "https://bunkr.si/a/alb1",
                dry_run=True,
                config=cfg,
                transport=transport,
            )
            self.assertEqual(dry.platform, "bunkr")
            self.assertEqual(dry.discovered, 2)
            self.assertEqual(
                [item.source_url for item in dry.items],
                [
                    "https://cdn.bunkr.si/file1.jpg?token=tok1&ex=123",
                    "https://cdn.bunkr.si/file2.mp4?token=tok1&ex=123",
                ],
            )
            self.assertEqual([item.kind for item in dry.items], ["image", "video"])
            self.assertEqual(dry.items[0].title, "First.jpg")
            sign_requests = [
                r for r in transport.requests if "glb-apisign.cdn.cr" in r["url"]
            ]
            self.assertEqual(len(sign_requests), 2)
            self.assertEqual(sign_requests[0]["params"]["path"], ["/file1.jpg"])

    def test_girlsreleased_site_pagination_and_thumbs(self) -> None:
        parsed_array = parse_set(
            {
                "set": [
                    147671,
                    "Stranden",
                    1577836800,
                    "errotica-archives.com",
                    [
                        [
                            0,
                            0,
                            0,
                            "https://imx.to/i/abc",
                            "https://imx.to/u/t/x/abc.jpg",
                            "img_001.jpg",
                        ]
                    ],
                    [[5208, "Deni"]],
                ]
            }
        )
        self.assertIsNotNone(parsed_array)
        assert parsed_array is not None
        self.assertEqual(parsed_array.name, "Stranden")
        self.assertEqual(parsed_array.model, "Deni")
        self.assertEqual(parsed_array.posted_at, 1577836800)
        self.assertEqual(parsed_array.files[0].filename, "img_001.jpg")

        parsed_object = parse_set(
            {
                "set": {
                    "name": "Stranden",
                    "date": 1577836800,
                    "site": "erotica.com",
                    "models": [[1, "Model"]],
                    "images": [
                        [
                            0,
                            0,
                            0,
                            "https://imagevenue.com/xyz",
                            "https://imagevenue.com/t/xyz.jpg",
                        ]
                    ],
                }
            }
        )
        self.assertIsNotNone(parsed_object)
        assert parsed_object is not None
        self.assertEqual(parsed_object.files[0].filename, "xyz")
        self.assertIsNone(parse_set({"set": [1, "name", None]}))
        self.assertIsNone(parse_set({"set": "bad"}))
        self.assertIsNone(parse_set(42))

        self.assertIsNone(parse_posted_at(5))
        self.assertEqual(parse_posted_at("1577836800"), 1577836800)
        self.assertEqual(parse_posted_at(1577836800 * 1000), 1577836800)
        self.assertEqual(
            derive_gallery_name("femjoy.com", "Ariel A", "Sway", 1577836800),
            "Femjoy/2020.01.01_00.00.00_Ariel.A_Sway",
        )

        sets_page1 = [[index, f"Set{index}"] for index in range(1, 101)]
        sets_page1.append([999, "Peek"])
        sets_page2 = [[999, "Peek"], [101, "Last"]]

        def handler(
            url: str,
            params: dict[str, list[str]],
            method: str,
            body: bytes | None,
        ) -> HttpResponse:
            if url.endswith("/page/1"):
                return _json_response(url, {"sets": sets_page1})
            if url.endswith("/page/2"):
                return _json_response(url, {"sets": sets_page2})
            if url == "https://girlsreleased.com/api/0.2/set/999":
                return _json_response(
                    url,
                    {
                        "set": [
                            999,
                            "Peek",
                            1760617539,
                            "sexart.com",
                            [
                                [
                                    0,
                                    0,
                                    0,
                                    "https://imx.to/i/abc",
                                    "https://image.imx.to/u/t/2026/04/27/abc.jpg",
                                    "img_001.jpg",
                                ],
                                [
                                    0,
                                    0,
                                    0,
                                    "https://imagevenue.com/xyz",
                                    "https://imagevenue.com/t/xyz.jpg",
                                    "img_002.jpg",
                                ],
                            ],
                            [[10571, "Foxy Alissa"]],
                        ]
                    },
                )
            if url.startswith("https://girlsreleased.com/api/0.2/set/"):
                return _json_response(
                    url,
                    {
                        "set": [
                            1,
                            "Empty",
                            None,
                            "sexart.com",
                            [],
                            [],
                        ]
                    },
                )
            if url == "https://imagevenue.com/xyz":
                return _html_response(
                    url,
                    '<img class="img-fluid" '
                    'src="https://cdn-1.imagevenue.com/full.jpg">',
                )
            return _html_response(url, "not found", 404)

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            cfg = _crawl_config(base)
            transport = _Transport(handler)
            result = crawl_gallery(
                base / "intake",
                "gr",
                "https://girlsreleased.com/site/femjoy.com",
                dry_run=True,
                config=cfg,
                transport=transport,
            )
            self.assertEqual(result.platform, "girlsreleased")
            self.assertEqual(result.discovered, 2)
            self.assertEqual(
                [item.source_url for item in result.items],
                [
                    "https://image.imx.to/u/i/2026/04/27/abc.jpg",
                    "https://cdn-1.imagevenue.com/full.jpg",
                ],
            )
            self.assertEqual([item.post_id for item in result.items], ["999", "999"])
            self.assertEqual(result.items[0].title, "Peek")
            self.assertEqual(result.items[0].author, "Foxy Alissa")
            self.assertEqual(
                [Path(item.local_path).name for item in result.items],
                ["girlsreleased_999_01.jpg", "girlsreleased_999_02.jpg"],
            )
            fetched_urls = [r["url"] for r in transport.requests]
            self.assertIn(
                "https://girlsreleased.com/api/0.3/sets/site/femjoy.com/sort/date/page/1",
                fetched_urls,
            )
            self.assertIn(
                "https://girlsreleased.com/api/0.3/sets/site/femjoy.com/sort/date/page/2",
                fetched_urls,
            )
            self.assertEqual(
                sum(1 for url in fetched_urls if url.endswith("/api/0.2/set/999")),
                1,
            )

    def test_civitai_model_version_rewrites_original_url(self) -> None:
        image_payload = {
            "images": [
                {
                    "id": 789,
                    "url": (
                        "https://image.civitai.com/xG1nkqKTMzGDvpLrqFT7WA/"
                        "uuid/width=450/My%20Pic.jpeg"
                    ),
                    "width": 1024,
                    "height": 1536,
                    "username": "civuser",
                    "createdAt": "2025-01-02T03:04:05.000Z",
                    "type": "image",
                }
            ]
        }

        def handler(
            url: str,
            params: dict[str, list[str]],
            method: str,
            body: bytes | None,
        ) -> HttpResponse:
            if url == "https://civitai.com/api/v1/model-versions/456":
                return _json_response(url, image_payload)
            if url == "https://civitai.com/api/v1/models/123":
                return _json_response(
                    url,
                    {"modelVersions": [{"id": 456, "images": image_payload["images"]}]},
                )
            return _json_response(url, {}, status=404)

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            cfg = _crawl_config(base)
            result = crawl_gallery(
                base / "intake",
                "civ",
                "https://civitai.com/models/123?modelVersionId=456",
                dry_run=True,
                config=cfg,
                transport=_Transport(handler),
            )
            self.assertEqual(result.platform, "civitai")
            self.assertEqual(result.discovered, 1)
            item = result.items[0]
            self.assertEqual(item.post_id, "789")
            self.assertEqual(
                item.source_url,
                (
                    "https://image.civitai.com/xG1nkqKTMzGDvpLrqFT7WA/"
                    "uuid/original=true,metadata=keep/My%20Pic.jpeg"
                ),
            )
            self.assertEqual(item.page_url, "https://civitai.com/images/789")
            self.assertEqual(item.author, "civuser")
            self.assertEqual(item.width, 1024)

            model_only = crawl_gallery(
                base / "intake",
                "civ_model",
                "https://civitai.com/models/123",
                dry_run=True,
                config=cfg,
                transport=_Transport(handler),
            )
            self.assertEqual(model_only.discovered, 1)
            self.assertEqual(model_only.items[0].post_id, "789")

    def test_gallery_cli_direct_media_dry_run(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            cfg_path = base / "config.toml"
            cfg_path.write_text(
                "[crawl]\nrequest_delay_seconds = 0\n", encoding="utf-8"
            )
            buf = io.StringIO()
            with contextlib.redirect_stdout(buf):
                rc = crawl_cli_main(
                    [
                        "--config",
                        str(cfg_path),
                        "gallery",
                        "--intake-root",
                        str(base / "intake"),
                        "--slug",
                        "direct",
                        "--url",
                        "https://example.com/photo.jpg",
                    ]
                )
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["platform"], "leaf")
            self.assertEqual(
                payload["items"][0]["source_url"], "https://example.com/photo.jpg"
            )
            self.assertEqual(payload["would_download"], 1)


if __name__ == "__main__":
    unittest.main()
