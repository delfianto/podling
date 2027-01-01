"""Hermetic tests for the Instagram crawl provider."""

from __future__ import annotations

import contextlib
import io
import json
import tempfile
import unittest
from collections.abc import Callable, Mapping
from pathlib import Path
from typing import Any
from unittest.mock import patch
from urllib.parse import parse_qs, urlparse

from PIL import Image

from dataset_core.config import PrepConfig, load_config
from dataset_core.paths import DatasetPrepError
from dataset_crawl.cli import main as crawl_cli_main
from dataset_crawl.hosts.instagram import (
    crawl_instagram,
    parse_instagram_node,
    parse_instagram_target,
)
from dataset_crawl.http import HttpResponse

_Handler = Callable[[str, dict[str, list[str]], str, bytes | None], HttpResponse]


def _png_bytes(
    size: tuple[int, int] = (640, 640),
    color: tuple[int, int, int] = (50, 100, 150),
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
        headers={"content-type": "text/html"},
        body=body.encode("utf-8"),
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


def _crawl_config(tmp: Path) -> PrepConfig:
    cfg_path = tmp / "config.toml"
    cfg_path.write_text(
        (
            "[crawl]\n"
            "request_delay_seconds = 0\n"
            "max_retries = 0\n"
            'instagram_sessionid = "sess123"\n'
            'instagram_csrftoken = "csrf456"\n'
            'instagram_ds_user_id = "99"\n'
        ),
        encoding="utf-8",
    )
    return load_config(cfg_path)


def _profile_payload() -> dict[str, Any]:
    return {
        "data": {
            "user": {
                "id": "12345",
                "username": "NiCola",
                "edge_owner_to_timeline_media": {
                    "edges": [
                        {
                            "node": {
                                "id": "1",
                                "shortcode": "IMG1",
                                "media_type": 1,
                                "product_type": "feed",
                                "taken_at": 1700000000,
                                "user": {"username": "NiCola"},
                                "caption": {"text": "First caption"},
                                "image_versions2": {
                                    "candidates": [
                                        {
                                            "url": "https://scontent.cdninstagram.com/small.jpg",
                                            "width": 320,
                                            "height": 320,
                                        },
                                        {
                                            "url": "https://scontent.cdninstagram.com/large.jpg",
                                            "width": 1080,
                                            "height": 1350,
                                        },
                                    ]
                                },
                            }
                        },
                        {
                            "node": {
                                "id": "2",
                                "code": "CAR2",
                                "media_type": 8,
                                "product_type": "feed",
                                "taken_at": 1700000100,
                                "user": {"username": "NiCola"},
                                "caption": {"text": "Carousel"},
                                "carousel_media": [
                                    {
                                        "media_type": 1,
                                        "image_versions2": {
                                            "candidates": [
                                                {
                                                    "url": "https://scontent.cdninstagram.com/car1.jpg",
                                                    "width": 1080,
                                                    "height": 1080,
                                                }
                                            ]
                                        },
                                    },
                                    {
                                        "media_type": 2,
                                        "video_versions": [
                                            {
                                                "url": "https://scontent.cdninstagram.com/car2.mp4",
                                                "width": 720,
                                                "height": 1280,
                                            }
                                        ],
                                    },
                                ],
                            }
                        },
                        {
                            "node": {
                                "id": "3",
                                "code": "REEL3",
                                "media_type": 2,
                                "product_type": "clips",
                                "taken_at": 1700000200,
                                "user": {"username": "NiCola"},
                                "caption": {"text": "Reel"},
                                "video_versions": [
                                    {
                                        "url": "https://scontent.cdninstagram.com/small.mp4",
                                        "width": 480,
                                        "height": 854,
                                    },
                                    {
                                        "url": "https://scontent.cdninstagram.com/large.mp4",
                                        "width": 1080,
                                        "height": 1920,
                                    },
                                ],
                            }
                        },
                    ],
                    "page_info": {
                        "has_next_page": True,
                        "end_cursor": "CURSOR1",
                    },
                },
            }
        }
    }


def _feed_payload() -> dict[str, Any]:
    return {
        "items": [
            {
                "id": "4",
                "code": "IMG4",
                "media_type": 1,
                "product_type": "feed",
                "taken_at": 1700000300,
                "user": {"username": "NiCola"},
                "caption": {"text": "Feed item"},
                "image_versions2": {
                    "candidates": [
                        {
                            "url": "https://scontent.cdninstagram.com/feed4.jpg",
                            "width": 800,
                            "height": 800,
                        }
                    ]
                },
            }
        ],
        "more_available": False,
        "next_max_id": None,
    }


class InstagramTargetTests(unittest.TestCase):
    def test_parse_target_variants(self) -> None:
        profile = parse_instagram_target("https://www.instagram.com/NiCola/")
        self.assertEqual(profile.kind, "profile")
        self.assertEqual(profile.username, "NiCola")
        self.assertEqual(parse_instagram_target("@Nicola").username, "Nicola")
        self.assertEqual(parse_instagram_target("nicolacavanis").kind, "profile")
        post = parse_instagram_target("https://www.instagram.com/p/ABC123/?utm=1")
        self.assertEqual(post.kind, "post")
        self.assertEqual(post.shortcode, "ABC123")
        reel = parse_instagram_target("https://www.instagram.com/reel/XYZ789/")
        self.assertEqual(reel.shortcode, "XYZ789")
        with self.assertRaises(DatasetPrepError):
            parse_instagram_target("https://example.com/foo")
        with self.assertRaises(DatasetPrepError):
            parse_instagram_target("https://www.instagram.com/explore/")


class InstagramCrawlTests(unittest.TestCase):
    def test_parse_node_carousel_video_and_headers(self) -> None:
        nodes = parse_instagram_node(
            _profile_payload()["data"]["user"]["edge_owner_to_timeline_media"]["edges"][
                1
            ]["node"],
            default_username="fallback",
        )
        self.assertEqual(len(nodes), 2)
        self.assertEqual(
            nodes[0].source_url, "https://scontent.cdninstagram.com/car1.jpg"
        )
        self.assertEqual(nodes[0].index, 0)
        self.assertEqual(nodes[1].kind, "video")
        self.assertEqual(
            nodes[1].source_url, "https://scontent.cdninstagram.com/car2.mp4"
        )
        self.assertEqual(nodes[1].index, 1)
        self.assertEqual(
            nodes[0].headers, {"Referer": "https://www.instagram.com/p/CAR2/"}
        )

    def test_profile_crawl_paginates_selects_best_and_sends_auth_headers(self) -> None:
        def handler(
            url: str,
            params: dict[str, list[str]],
            method: str,
            body: bytes | None,
        ) -> HttpResponse:
            parsed = urlparse(url)
            if parsed.path == "/api/v1/users/web_profile_info/":
                return _json_response(url, _profile_payload())
            if parsed.path == "/api/v1/feed/user/12345/":
                return _json_response(url, _feed_payload())
            return _html_response(url, "not found", 404)

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            cfg = _crawl_config(base)
            transport = _Transport(handler)
            result = crawl_instagram(
                base / "intake",
                "ig",
                username="NiCola",
                dry_run=True,
                config=cfg,
                transport=transport,
            )
            self.assertEqual(result.platform, "instagram")
            self.assertEqual(result.discovered, 5)
            self.assertEqual(result.would_download, 5)
            self.assertEqual(result.buckets, {"stills": 3, "video_raw": 2})
            by_post = {}
            for item in result.items:
                by_post.setdefault(item.post_id, []).append(item)
            img1 = by_post["IMG1"][0]
            self.assertEqual(
                img1.source_url, "https://scontent.cdninstagram.com/large.jpg"
            )
            self.assertEqual(img1.page_url, "https://www.instagram.com/p/IMG1/")
            self.assertEqual(img1.title, "First caption")
            self.assertEqual(img1.width, 1080)
            self.assertEqual(img1.height, 1350)
            self.assertIn("2023-11-14", img1.date)
            car2 = by_post["CAR2"]
            self.assertEqual(
                [Path(item.local_path).name for item in car2],
                ["instagram_CAR2_01.jpg", "instagram_CAR2_02.mp4"],
            )
            reel = by_post["REEL3"][0]
            self.assertEqual(reel.kind, "video")
            self.assertEqual(
                reel.source_url, "https://scontent.cdninstagram.com/large.mp4"
            )
            self.assertEqual(reel.page_url, "https://www.instagram.com/reel/REEL3/")
            self.assertEqual(reel.width, 1080)
            self.assertEqual(by_post["IMG4"][0].title, "Feed item")

            profile_requests = [
                r
                for r in transport.requests
                if urlparse(r["url"]).path == "/api/v1/users/web_profile_info/"
            ]
            self.assertEqual(len(profile_requests), 1)
            profile_req = profile_requests[0]
            self.assertEqual(profile_req["params"]["username"], ["NiCola"])
            self.assertEqual(profile_req["headers"]["x-ig-app-id"], "936619743392459")
            self.assertIn("sessionid=sess123", profile_req["headers"]["cookie"])
            self.assertIn("csrftoken=csrf456", profile_req["headers"]["cookie"])
            self.assertIn("ds_user_id=99", profile_req["headers"]["cookie"])
            self.assertEqual(profile_req["headers"]["x-csrftoken"], "csrf456")
            self.assertEqual(
                profile_req["headers"]["referer"],
                "https://www.instagram.com/NiCola/",
            )
            feed_requests = [
                r
                for r in transport.requests
                if urlparse(r["url"]).path == "/api/v1/feed/user/12345/"
            ]
            self.assertEqual(len(feed_requests), 1)
            self.assertEqual(feed_requests[0]["params"]["max_id"], ["CURSOR1"])
            self.assertEqual(feed_requests[0]["params"]["count"], ["12"])

            limited_transport = _Transport(handler)
            limited = crawl_instagram(
                base / "intake",
                "ig_limit",
                username="NiCola",
                limit=2,
                dry_run=True,
                config=cfg,
                transport=limited_transport,
            )
            self.assertEqual(limited.discovered, 2)
            self.assertFalse(
                any(
                    urlparse(r["url"]).path == "/api/v1/feed/user/12345/"
                    for r in limited_transport.requests
                )
            )

    def test_apply_stages_media_with_referer_headers(self) -> None:
        def handler(
            url: str,
            params: dict[str, list[str]],
            method: str,
            body: bytes | None,
        ) -> HttpResponse:
            parsed = urlparse(url)
            if parsed.path == "/api/v1/users/web_profile_info/":
                return _json_response(url, _profile_payload())
            if parsed.path == "/api/v1/feed/user/12345/":
                return _json_response(
                    url,
                    {"items": [], "more_available": False, "next_max_id": None},
                )
            if parsed.netloc == "scontent.cdninstagram.com":
                if parsed.path.endswith(".mp4"):
                    return HttpResponse(
                        url=url,
                        status=200,
                        headers={"content-type": "video/mp4"},
                        body=f"video-{parsed.path}".encode(),
                    )
                color = (
                    len(parsed.path) * 7 % 256,
                    len(parsed.path) * 13 % 256,
                    len(parsed.path) * 19 % 256,
                )
                return HttpResponse(
                    url=url,
                    status=200,
                    headers={"content-type": "image/png"},
                    body=_png_bytes((720, 900), color),
                )
            return _html_response(url, "not found", 404)

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            cfg = _crawl_config(base)
            transport = _Transport(handler)
            result = crawl_instagram(
                base / "intake",
                "ig",
                url="https://www.instagram.com/NiCola/",
                dry_run=False,
                config=cfg,
                transport=transport,
            )
            self.assertEqual(result.downloaded, 4)
            self.assertEqual(result.skipped_errors, 0)
            root = base / "intake" / "ig"
            self.assertTrue((root / "stills" / "instagram_IMG1_01.jpg").is_file())
            self.assertTrue((root / "stills" / "instagram_CAR2_01.jpg").is_file())
            self.assertTrue((root / "video_raw" / "instagram_CAR2_02.mp4").is_file())
            self.assertTrue((root / "video_raw" / "instagram_REEL3_01.mp4").is_file())
            media_requests = [
                r
                for r in transport.requests
                if urlparse(r["url"]).netloc == "scontent.cdninstagram.com"
            ]
            self.assertEqual(len(media_requests), 4)
            self.assertTrue(
                all(
                    "instagram.com" in r["headers"].get("referer", "")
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
            self.assertEqual({entry["platform"] for entry in entries}, {"instagram"})
            self.assertIn("IMG1", {entry["post_id"] for entry in entries})

    def test_single_post_and_login_wall_warning(self) -> None:
        def post_handler(
            url: str,
            params: dict[str, list[str]],
            method: str,
            body: bytes | None,
        ) -> HttpResponse:
            if urlparse(url).path == "/p/POST1/":
                return _json_response(
                    url,
                    {
                        "items": [
                            {
                                "media_or_ad": {
                                    "id": "99",
                                    "code": "POST1",
                                    "media_type": 1,
                                    "image_versions2": {
                                        "candidates": [
                                            {
                                                "url": "https://scontent.cdninstagram.com/post1.jpg",
                                                "width": 1080,
                                                "height": 1080,
                                            }
                                        ]
                                    },
                                }
                            }
                        ]
                    },
                )
            return _html_response(url, "not found", 404)

        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            cfg = _crawl_config(base)
            result = crawl_instagram(
                base / "intake",
                "post",
                url="https://www.instagram.com/p/POST1/",
                dry_run=True,
                config=cfg,
                transport=_Transport(post_handler),
            )
            self.assertEqual(result.discovered, 1)
            self.assertEqual(result.items[0].post_id, "POST1")
            self.assertEqual(
                result.items[0].source_url,
                "https://scontent.cdninstagram.com/post1.jpg",
            )

            def wall_handler(
                url: str,
                params: dict[str, list[str]],
                method: str,
                body: bytes | None,
            ) -> HttpResponse:
                return _html_response(url, "<html>login required</html>", 404)

            wall_result = crawl_instagram(
                base / "intake",
                "wall",
                username="NiCola",
                dry_run=True,
                config=cfg,
                transport=_Transport(wall_handler),
            )
            self.assertEqual(wall_result.skipped_errors, 1)
            self.assertIn(
                "Instagram API returned no JSON",
                wall_result.skipped[0].detail,
            )

    def test_cli_instagram_dispatches(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            base = Path(tmp)
            cfg_path = base / "config.toml"
            cfg_path.write_text(
                "[crawl]\nrequest_delay_seconds = 0\n", encoding="utf-8"
            )
            captured: dict[str, Any] = {}

            def fake_crawl_instagram(intake_root: str, slug: str, **kwargs: Any) -> Any:
                captured.update(kwargs)
                captured["slug"] = slug
                from dataset_crawl.models import CrawlResult

                return CrawlResult(
                    dry_run=True,
                    platform="instagram",
                    staging_root=str(Path(intake_root) / slug),
                    dataset=slug,
                    discovered=1,
                    downloaded=0,
                    would_download=1,
                    skipped_duplicates=0,
                    skipped_unsupported=0,
                    skipped_errors=0,
                    queries=["instagram @NiCola"],
                )

            buf = io.StringIO()
            with (
                patch(
                    "dataset_crawl.cli.crawl_instagram",
                    side_effect=fake_crawl_instagram,
                ),
                contextlib.redirect_stdout(buf),
            ):
                rc = crawl_cli_main(
                    [
                        "--config",
                        str(cfg_path),
                        "instagram",
                        "--intake-root",
                        str(base / "intake"),
                        "--slug",
                        "ig",
                        "--username",
                        "NiCola",
                    ]
                )
            self.assertEqual(rc, 0)
            payload = json.loads(buf.getvalue())
            self.assertEqual(payload["platform"], "instagram")
            self.assertEqual(captured["username"], "NiCola")


if __name__ == "__main__":
    unittest.main()
