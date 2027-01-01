"""Hermetic tests for the dataset_crawl harness (Reddit, Pinterest, HTTP, CLI)."""

from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from collections.abc import Callable
from pathlib import Path
from typing import Any
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

from PIL import Image

from dataset_core.config import PrepConfig, load_config
from dataset_crawl.cli import main as crawl_cli_main
from dataset_crawl.hosts.pinterest import crawl_pinterest
from dataset_crawl.hosts.reddit import crawl_reddit, extract_post_media
from dataset_crawl.http import CrawlHttpClient, CrawlHttpError, HttpResponse
from dataset_crawl.models import CrawlItemResult, CrawlResult

_Handler = Callable[[str, dict[str, list[str]]], HttpResponse]


def _png_bytes(
    size: tuple[int, int] = (800, 600),
    color: tuple[int, int, int] = (40, 120, 180),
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


def _media_response(
    url: str,
    body: bytes,
    content_type: str = "image/png",
    status: int = 200,
) -> HttpResponse:
    return HttpResponse(
        url=url,
        status=status,
        headers={"content-type": content_type},
        body=body,
    )


def _html_response(url: str, status: int = 403) -> HttpResponse:
    return HttpResponse(
        url=url,
        status=status,
        headers={"content-type": "text/html"},
        body=b"<html>blocked by anti-bot</html>",
    )


class _FakeTransport:
    def __init__(self, handler: _Handler) -> None:
        self.handler = handler
        self.requests: list[tuple[str, dict[str, list[str]], dict[str, str]]] = []

    def fetch(
        self,
        url: str,
        *,
        headers: dict[str, str] | Any,
        timeout: float,
        max_bytes: int,
        method: str = "GET",
        body: bytes | None = None,
    ) -> HttpResponse:
        parsed = urlparse(url)
        params = {key: list(values) for key, values in parse_qs(parsed.query).items()}
        lowered = {str(k).lower(): str(v) for k, v in headers.items()}
        self.requests.append((url, params, lowered))
        return self.handler(url, params)


def _crawl_config(tmp: Path) -> PrepConfig:
    cfg_path = tmp / "config.toml"
    cfg_path.write_text(
        "[crawl]\nrequest_delay_seconds = 0\nmax_retries = 0\n",
        encoding="utf-8",
    )
    return load_config(cfg_path)


def _reddit_listing_payload() -> dict[str, Any]:
    return {
        "data": {
            "children": [
                {
                    "data": {
                        "id": "gal1",
                        "title": "Gallery post",
                        "author": "some_author",
                        "created_utc": 1700000000,
                        "permalink": "/r/nsfwsub/comments/gal1/gallery/",
                        "is_gallery": True,
                        "over_18": True,
                        "gallery_data": {
                            "items": [
                                {"media_id": "mediaA"},
                                {"media_id": "mediaB"},
                            ]
                        },
                        "media_metadata": {
                            "mediaA": {
                                "status": "valid",
                                "m": "image/jpg",
                                "s": {
                                    "x": 800,
                                    "y": 600,
                                    "u": "https://preview.redd.it/mediaA.jpg?width=800",
                                },
                            },
                            "mediaB": {
                                "status": "valid",
                                "m": "image/png",
                                "s": {
                                    "x": 400,
                                    "y": 400,
                                    "u": "https://preview.redd.it/mediaB.png?width=400",
                                },
                            },
                        },
                    }
                },
                {
                    "data": {
                        "id": "vid1",
                        "title": "Clip post",
                        "author": "clip_author",
                        "created_utc": 1700000100,
                        "permalink": "/r/nsfwsub/comments/vid1/clip/",
                        "is_video": True,
                        "over_18": True,
                        "secure_media": {
                            "reddit_video": {
                                "fallback_url": (
                                    "https://v.redd.it/vid1/DASH_720.mp4"
                                    "?source=fallback"
                                ),
                                "width": 1280,
                                "height": 720,
                            }
                        },
                    }
                },
                {
                    "data": {
                        "id": "self1",
                        "title": "Text only",
                        "author": "texter",
                        "created_utc": 1700000200,
                        "permalink": "/r/nsfwsub/comments/self1/text/",
                        "is_self": True,
                        "url": (
                            "https://www.reddit.com/r/nsfwsub/comments/self1/text/"
                        ),
                    }
                },
            ],
            "after": None,
        }
    }


def _reddit_handler(url: str, params: dict[str, list[str]]) -> HttpResponse:
    parsed = urlparse(url)
    if parsed.netloc == "www.reddit.com" and parsed.path == "/r/nsfwsub/top.json":
        return _json_response(url, _reddit_listing_payload())
    if url.startswith("https://i.redd.it/mediaA.jpg"):
        return _media_response(url, _png_bytes((800, 600)))
    if url.startswith("https://i.redd.it/mediaB.png"):
        return _media_response(url, _png_bytes((400, 400)))
    if url.startswith("https://v.redd.it/vid1/"):
        return _media_response(url, b"fake-mp4-data", "video/mp4")
    return _media_response(url, b"not found", "text/plain", 404)


class CrawlRedditTests(unittest.TestCase):
    def test_extract_post_media_handles_gallery_video_direct_and_crosspost(
        self,
    ) -> None:
        gallery_post = _reddit_listing_payload()["data"]["children"][0]["data"]
        items = extract_post_media(gallery_post)
        self.assertEqual(len(items), 2)
        self.assertEqual(items[0].source_url, "https://i.redd.it/mediaA.jpg")
        self.assertEqual(items[0].width, 800)
        self.assertEqual(items[0].height, 600)
        self.assertEqual(items[0].platform, "reddit")
        self.assertTrue(items[1].page_url.endswith("/gallery/"))

        video_post = _reddit_listing_payload()["data"]["children"][1]["data"]
        video_items = extract_post_media(video_post)
        self.assertEqual(len(video_items), 1)
        self.assertEqual(video_items[0].kind, "video")
        self.assertEqual(video_items[0].ext, ".mp4")
        self.assertEqual(video_items[0].width, 1280)

        direct_post = {
            "id": "direct1",
            "title": "Direct",
            "author": "direct_author",
            "created_utc": 1700000300,
            "permalink": "/r/pics/comments/direct1/direct/",
            "url_overridden_by_dest": "https://i.redd.it/direct1.jpeg",
            "preview": {
                "images": [
                    {
                        "source": {
                            "url": "https://preview.redd.it/direct1.jpeg?width=960",
                            "width": 960,
                            "height": 1200,
                        }
                    }
                ]
            },
        }
        direct_items = extract_post_media(direct_post)
        self.assertEqual(len(direct_items), 1)
        self.assertEqual(direct_items[0].source_url, "https://i.redd.it/direct1.jpeg")
        self.assertEqual(direct_items[0].width, 960)
        self.assertEqual(direct_items[0].height, 1200)

        crosspost = {
            "id": "child1",
            "title": "Crosspost",
            "author": "child_author",
            "permalink": "/r/pics/comments/child1/crosspost/",
            "url": "https://www.reddit.com/gallery/child1",
            "crosspost_parent_list": [direct_post],
        }
        cross_items = extract_post_media(crosspost)
        self.assertEqual(len(cross_items), 1)
        self.assertEqual(cross_items[0].source_url, "https://i.redd.it/direct1.jpeg")

        self_post = _reddit_listing_payload()["data"]["children"][2]["data"]
        self.assertEqual(extract_post_media(self_post), [])

    def test_dry_run_apply_stages_buckets_manifest_and_dedupes(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            cfg = _crawl_config(base)
            intake = base / "intake"
            transport = _FakeTransport(_reddit_handler)

            dry = crawl_reddit(
                intake,
                "my_slug",
                subreddit="nsfwsub",
                sort="top",
                dry_run=True,
                config=cfg,
                transport=transport,
            )
            self.assertTrue(dry.dry_run)
            self.assertEqual(dry.discovered, 3)
            self.assertEqual(dry.would_download, 3)
            self.assertEqual(dry.downloaded, 0)
            self.assertEqual(
                dry.buckets,
                {"stills": 1, "lowres_or_noisy": 1, "video_raw": 1},
            )
            self.assertFalse((intake / "my_slug").exists())

            applied = crawl_reddit(
                intake,
                "my_slug",
                subreddit="nsfwsub",
                sort="top",
                dry_run=False,
                config=cfg,
                transport=_FakeTransport(_reddit_handler),
            )
            self.assertEqual(applied.downloaded, 3)
            self.assertEqual(applied.skipped_errors, 0)
            root = intake / "my_slug"
            self.assertTrue((root / "stills" / "reddit_gal1_01.jpg").is_file())
            self.assertTrue((root / "lowres_or_noisy" / "reddit_gal1_02.png").is_file())
            self.assertTrue((root / "video_raw" / "reddit_vid1_01.mp4").is_file())

            manifest_lines = (
                (root / "_crawl_meta" / "manifest.jsonl")
                .read_text(encoding="utf-8")
                .strip()
                .splitlines()
            )
            self.assertEqual(len(manifest_lines), 3)
            entries = [json.loads(line) for line in manifest_lines]
            first = entries[0]
            self.assertEqual(first["platform"], "reddit")
            self.assertEqual(first["post_id"], "gal1")
            self.assertEqual(first["source_url"], "https://i.redd.it/mediaA.jpg")
            self.assertEqual(
                first["page_url"],
                "https://www.reddit.com/r/nsfwsub/comments/gal1/gallery/",
            )
            self.assertEqual(first["original_size"], "800x600")
            self.assertEqual(first["bucket"], "stills")
            self.assertEqual(len(first["sha256"]), 64)
            self.assertIn("2023-11-14", first["date"])
            # NSFW post is not filtered out.
            self.assertIn("gal1", {entry["post_id"] for entry in entries})

            meta = root / "_crawl_meta"
            self.assertTrue((meta / "queries.jsonl").is_file())
            summary = (meta / "summary.md").read_text(encoding="utf-8")
            self.assertIn("stills/", summary)
            self.assertIn("video_raw/", summary)

            rerun = crawl_reddit(
                intake,
                "my_slug",
                subreddit="nsfwsub",
                sort="top",
                dry_run=False,
                config=cfg,
                transport=_FakeTransport(_reddit_handler),
            )
            self.assertEqual(rerun.downloaded, 0)
            self.assertEqual(rerun.skipped_duplicates, 3)
            manifest_after = (
                (root / "_crawl_meta" / "manifest.jsonl")
                .read_text(encoding="utf-8")
                .strip()
                .splitlines()
            )
            self.assertEqual(len(manifest_after), 3)

    def test_search_includes_over_18_and_auto_falls_back_to_pullpush(self) -> None:
        pullpush_payload = {
            "data": [
                {
                    "id": "pp1",
                    "title": "Pulled post",
                    "author": "pp_author",
                    "created_utc": 1700000500,
                    "permalink": "/r/demo/comments/pp1/pulled/",
                    "url_overridden_by_dest": "https://i.redd.it/pp1.jpeg",
                    "url": "https://i.redd.it/pp1.jpeg",
                    "over_18": True,
                    "preview": {
                        "images": [
                            {
                                "source": {
                                    "url": "https://preview.redd.it/pp1.jpeg?width=900",
                                    "width": 900,
                                    "height": 1200,
                                }
                            }
                        ]
                    },
                }
            ]
        }

        def handler(url: str, params: dict[str, list[str]]) -> HttpResponse:
            parsed = urlparse(url)
            if parsed.netloc == "www.reddit.com":
                return _html_response(url, 403)
            if parsed.netloc == "api.pullpush.io":
                return _json_response(url, pullpush_payload)
            return _media_response(url, b"not found", "text/plain", 404)

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            cfg = _crawl_config(base)
            transport = _FakeTransport(handler)
            result = crawl_reddit(
                base / "intake",
                "pull_slug",
                query="portrait",
                dry_run=True,
                config=cfg,
                transport=transport,
            )
            self.assertEqual(result.would_download, 1)
            self.assertEqual(result.items[0].post_id, "pp1")
            self.assertEqual(result.skipped_errors, 0)
            self.assertTrue(
                any(
                    "falling back to PullPush" in warning for warning in result.warnings
                )
            )
            reddit_requests = [
                (url, params)
                for url, params, _headers in transport.requests
                if urlparse(url).netloc == "www.reddit.com"
            ]
            self.assertEqual(len(reddit_requests), 1)
            reddit_params = reddit_requests[0][1]
            self.assertEqual(reddit_params["q"], ["portrait"])
            self.assertEqual(reddit_params["include_over_18"], ["on"])

            explicit = crawl_reddit(
                base / "intake2",
                "pull_slug",
                query="portrait",
                backend="reddit",
                dry_run=True,
                config=cfg,
                transport=_FakeTransport(handler),
            )
            self.assertEqual(explicit.skipped_errors, 1)
            self.assertEqual(explicit.skipped[0].reason, "discovery_error")
            self.assertTrue(
                any("Discovery stopped" in warning for warning in explicit.warnings)
            )

    def test_title_contains_filters_unrelated_posts(self) -> None:
        payload = {
            "data": [
                {
                    "id": "match1",
                    "title": "Nicola Cavanis",
                    "author": "a",
                    "created_utc": 1700000000,
                    "permalink": "/r/demo/comments/match1/nicola_cavanis/",
                    "url_overridden_by_dest": "https://i.redd.it/match1.jpeg",
                },
                {
                    "id": "other1",
                    "title": "[F4M] My Top 10 crushes",
                    "author": "b",
                    "created_utc": 1700000100,
                    "permalink": "/r/demo/comments/other1/crushes/",
                    "url_overridden_by_dest": "https://i.redd.it/other1.jpeg",
                },
            ]
        }

        def handler(url: str, params: dict[str, list[str]]) -> HttpResponse:
            if urlparse(url).netloc == "api.pullpush.io":
                return _json_response(url, payload)
            return _json_response(url, {}, status=404)

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            cfg = _crawl_config(base)
            result = crawl_reddit(
                base / "intake",
                "filtered",
                query="Nicola Cavanis",
                title_contains="Nicola Cavanis",
                backend="pullpush",
                dry_run=True,
                config=cfg,
                transport=_FakeTransport(handler),
            )
            self.assertEqual(result.discovered, 1)
            self.assertEqual(result.items[0].post_id, "match1")
            self.assertEqual(
                result.items[0].source_url, "https://i.redd.it/match1.jpeg"
            )


def _pinterest_pin(
    pin_id: str,
    *,
    width: int = 600,
    height: int = 800,
    promoted: bool = False,
) -> dict[str, Any]:
    slug = f"{pin_id}hash"
    return {
        "id": pin_id,
        "type": "pin",
        "title": f"Pin {pin_id}",
        "created_at": "Fri, 13 Jun 2025 17:18:23 +0000",
        "is_promoted": promoted,
        "pinner": {"username": "pin_author"},
        "images": {
            "236x": {
                "url": f"https://i.pinimg.com/236x/{slug}.jpg",
                "width": 236,
                "height": 300,
            },
            "orig": {
                "url": f"https://i.pinimg.com/originals/{slug}.jpg",
                "width": width,
                "height": height,
            },
        },
        "videos": None,
    }


class CrawlPinterestTests(unittest.TestCase):
    def test_search_selects_original_stages_buckets_and_dedupes(self) -> None:
        video_pin = {
            "id": "vidpin1",
            "type": "pin",
            "title": "Video pin",
            "created_at": "Fri, 13 Jun 2025 17:18:23 +0000",
            "images": {
                "orig": {
                    "url": "https://i.pinimg.com/originals/vidpin1.jpg",
                    "width": 720,
                    "height": 1280,
                }
            },
            "videos": {
                "video_list": {
                    "V_720P": {
                        "url": "https://v1.pinimg.com/videos/iht/exp/vidpin1.mp4",
                        "width": 720,
                        "height": 1280,
                    },
                    "V_HLSV4": {
                        "url": "https://v1.pinimg.com/videos/iht/hls/vidpin1.m3u8",
                        "width": 720,
                        "height": 1280,
                    },
                }
            },
        }
        search_payload = {
            "resource_response": {
                "status": "success",
                "data": {
                    "results": [
                        _pinterest_pin("pinmain1", width=600, height=800),
                        _pinterest_pin("pinsmall1", width=300, height=300),
                        video_pin,
                        _pinterest_pin("promo1", promoted=True),
                    ]
                },
                "bookmark": None,
            }
        }

        def handler(url: str, params: dict[str, list[str]]) -> HttpResponse:
            parsed = urlparse(url)
            if parsed.path == "/resource/BaseSearchResource/get/":
                return _json_response(url, search_payload)
            if url == "https://i.pinimg.com/originals/pinmain1hash.jpg":
                return _media_response(url, _png_bytes((600, 800)))
            if url == "https://i.pinimg.com/originals/pinsmall1hash.jpg":
                return _media_response(url, _png_bytes((300, 300)))
            if url == "https://v1.pinimg.com/videos/iht/exp/vidpin1.mp4":
                return _media_response(url, b"video-bytes", "video/mp4")
            return _media_response(url, b"not found", "text/plain", 404)

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            cfg = _crawl_config(base)
            intake = base / "intake"
            transport = _FakeTransport(handler)
            dry = crawl_pinterest(
                intake,
                "pin_slug",
                query="portrait",
                dry_run=True,
                config=cfg,
                transport=transport,
            )
            self.assertEqual(dry.discovered, 3)
            self.assertEqual(dry.would_download, 3)
            self.assertEqual(
                dry.buckets,
                {"stills": 1, "lowres_or_noisy": 1, "video_raw": 1},
            )
            self.assertNotIn("promo1", {item.post_id for item in dry.items})
            search_requests = [
                (url, params, headers)
                for url, params, headers in transport.requests
                if urlparse(url).path == "/resource/BaseSearchResource/get/"
            ]
            self.assertEqual(len(search_requests), 1)
            _url, params, headers = search_requests[0]
            sent_data = json.loads(params["data"][0])
            self.assertEqual(sent_data["options"]["query"], "portrait")
            self.assertEqual(headers["x-pinterest-appstate"], "active")
            self.assertIn("podling-prep", headers["user-agent"])

            applied = crawl_pinterest(
                intake,
                "pin_slug",
                query="portrait",
                dry_run=False,
                config=cfg,
                transport=_FakeTransport(handler),
            )
            self.assertEqual(applied.downloaded, 3)
            self.assertEqual(applied.skipped_errors, 0)
            root = intake / "pin_slug"
            still = root / "stills" / "pinterest_pinmain1_01.jpg"
            lowres = root / "lowres_or_noisy" / "pinterest_pinsmall1_01.jpg"
            video = root / "video_raw" / "pinterest_vidpin1_01.mp4"
            self.assertTrue(still.is_file())
            self.assertTrue(lowres.is_file())
            self.assertTrue(video.is_file())

            entries = [
                json.loads(line)
                for line in (
                    (root / "_crawl_meta" / "manifest.jsonl")
                    .read_text(encoding="utf-8")
                    .strip()
                    .splitlines()
                )
            ]
            by_id = {entry["post_id"]: entry for entry in entries}
            self.assertEqual(
                by_id["pinmain1"]["source_url"],
                "https://i.pinimg.com/originals/pinmain1hash.jpg",
            )
            self.assertEqual(
                by_id["pinmain1"]["page_url"],
                "https://www.pinterest.com/pin/pinmain1/",
            )
            self.assertEqual(by_id["pinmain1"]["original_size"], "600x800")
            self.assertEqual(by_id["pinmain1"]["date"], "2025-06-13T17:18:23+00:00")
            self.assertEqual(by_id["vidpin1"]["bucket"], "video_raw")

            rerun = crawl_pinterest(
                intake,
                "pin_slug",
                query="portrait",
                dry_run=False,
                config=cfg,
                transport=_FakeTransport(handler),
            )
            self.assertEqual(rerun.downloaded, 0)
            self.assertEqual(rerun.skipped_duplicates, 3)

    def test_board_resolution_and_bookmark_pagination(self) -> None:
        pin_one = _pinterest_pin("boardpin1")
        pin_two = _pinterest_pin("boardpin2")

        def handler(url: str, params: dict[str, list[str]]) -> HttpResponse:
            parsed = urlparse(url)
            if parsed.path == "/resource/BoardResource/get/":
                return _json_response(
                    url, {"resource_response": {"data": {"id": "493003559148778649"}}}
                )
            if parsed.path == "/resource/BoardFeedResource/get/":
                options = json.loads(params["data"][0])["options"]
                if options.get("bookmarks") == ["next-page"]:
                    return _json_response(
                        url,
                        {
                            "resource_response": {
                                "data": [pin_two],
                                "bookmark": None,
                            }
                        },
                    )
                return _json_response(
                    url,
                    {
                        "resource_response": {
                            "data": [pin_one],
                            "bookmark": "next-page",
                        }
                    },
                )
            return _media_response(url, b"not found", "text/plain", 404)

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            cfg = _crawl_config(base)
            transport = _FakeTransport(handler)
            result = crawl_pinterest(
                base / "intake",
                "board_slug",
                board="https://www.pinterest.com/someone/cool-board/",
                dry_run=True,
                config=cfg,
                transport=transport,
            )
            self.assertEqual(result.would_download, 2)
            self.assertEqual(
                [item.post_id for item in result.items], ["boardpin1", "boardpin2"]
            )
            board_requests = [
                (url, params)
                for url, params, _headers in transport.requests
                if urlparse(url).path == "/resource/BoardResource/get/"
            ]
            self.assertEqual(len(board_requests), 1)
            board_options = json.loads(board_requests[0][1]["data"][0])["options"]
            self.assertEqual(board_options["username"], "someone")
            self.assertEqual(board_options["slug"], "cool-board")
            feed_requests = [
                params
                for url, params, _headers in transport.requests
                if urlparse(url).path == "/resource/BoardFeedResource/get/"
            ]
            self.assertEqual(len(feed_requests), 2)
            first_options = json.loads(feed_requests[0]["data"][0])["options"]
            second_options = json.loads(feed_requests[1]["data"][0])["options"]
            self.assertEqual(first_options["board_id"], "493003559148778649")
            self.assertEqual(second_options["bookmarks"], ["next-page"])


class CrawlHttpAndCliTests(unittest.TestCase):
    def test_http_client_retries_and_rejects_html(self) -> None:
        calls: list[str] = []

        def retry_handler(url: str, params: dict[str, list[str]]) -> HttpResponse:
            calls.append(url)
            if len(calls) == 1:
                return HttpResponse(
                    url=url,
                    status=429,
                    headers={"retry-after": "0"},
                    body=b"slow down",
                )
            return _json_response(url, {"ok": True})

        sleeps: list[float] = []
        client = CrawlHttpClient(
            transport=_FakeTransport(retry_handler),
            user_agent="test-agent",
            request_delay_seconds=0,
            max_retries=1,
            sleep=sleeps.append,
            clock=lambda: 0.0,
        )
        self.assertEqual(client.get_json("https://example.test/api"), {"ok": True})
        self.assertEqual(len(calls), 2)
        self.assertEqual(sleeps, [0.0])

        html_client = CrawlHttpClient(
            transport=_FakeTransport(lambda url, params: _html_response(url, 200)),
            user_agent="test-agent",
            request_delay_seconds=0,
            max_retries=0,
        )
        with self.assertRaises(CrawlHttpError):
            html_client.get_json("https://example.test/api")
        with self.assertRaises(CrawlHttpError):
            html_client.get_bytes("https://example.test/image.jpg")

    def test_cli_prints_json_and_validates_missing_reddit_source(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            cfg_path = base / "config.toml"
            cfg_path.write_text(
                "[crawl]\nrequest_delay_seconds = 0\n", encoding="utf-8"
            )
            captured: dict[str, Any] = {}

            def fake_crawl_reddit(
                intake_root: str, slug: str, **kwargs: Any
            ) -> CrawlResult:
                captured["intake_root"] = intake_root
                captured["slug"] = slug
                captured.update(kwargs)
                return CrawlResult(
                    dry_run=bool(kwargs.get("dry_run", True)),
                    platform="reddit",
                    staging_root=str(Path(intake_root) / slug),
                    dataset=slug,
                    discovered=1,
                    downloaded=0,
                    would_download=1,
                    skipped_duplicates=0,
                    skipped_unsupported=0,
                    skipped_errors=0,
                    queries=["reddit r/demo"],
                    items=[
                        CrawlItemResult(
                            platform="reddit",
                            post_id="demo1",
                            source_url="https://i.redd.it/demo1.jpg",
                            kind="image",
                            status="would_download",
                        )
                    ],
                )

            buf = io.StringIO()
            with (
                patch("dataset_crawl.cli.crawl_reddit", side_effect=fake_crawl_reddit),
                contextlib.redirect_stdout(buf),
            ):
                rc = crawl_cli_main(
                    [
                        "--config",
                        str(cfg_path),
                        "reddit",
                        "--intake-root",
                        str(base / "intake"),
                        "--slug",
                        "demo",
                        "--subreddit",
                        "demo",
                        "--apply",
                    ]
                )
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["would_download"], 1)
            self.assertEqual(payload["items"][0]["post_id"], "demo1")
            self.assertEqual(captured["slug"], "demo")
            self.assertFalse(captured["dry_run"])
            self.assertEqual(captured["subreddit"], "demo")

            err_buf = io.StringIO()
            with contextlib.redirect_stdout(err_buf):
                rc_bad = crawl_cli_main(
                    [
                        "--config",
                        str(cfg_path),
                        "reddit",
                        "--intake-root",
                        str(base / "intake"),
                        "--slug",
                        "demo",
                    ]
                )
            self.assertEqual(rc_bad, 2)
            self.assertIn("error", json.loads(err_buf.getvalue()))


if __name__ == "__main__":
    unittest.main()
