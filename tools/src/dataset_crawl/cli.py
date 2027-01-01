"""JSON-output CLI (`podling-crawl`) for public web crawling into a staging inbox."""

from __future__ import annotations

import argparse
import json
import sys
from collections.abc import Sequence

from dataset_core.config import load_config
from dataset_core.paths import DatasetPrepError, allowed_roots_scope

from .gallery import crawl_gallery
from .hosts.instagram import crawl_instagram
from .hosts.pinterest import crawl_pinterest
from .hosts.reddit import crawl_reddit


def _print_json(data: object) -> None:
    json.dump(data, sys.stdout, indent=2)
    sys.stdout.write("\n")


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="podling-crawl",
        description=(
            "Discover and stage public Reddit/Pinterest/Instagram/gallery media into "
            "a crawl intake inbox (dry-run by default; pass --apply to download and "
            "write manifests)."
        ),
    )
    parser.add_argument(
        "--config",
        default=None,
        help="Path to TOML config file (overrides PODLING_PREP_CONFIG and search paths).",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("show-config", help="Print the active resolved configuration.")

    p_reddit = sub.add_parser(
        "reddit", help="Discover public Reddit media and stage it."
    )
    p_reddit.add_argument(
        "--intake-root",
        required=True,
        help="Crawl intake root; files stage under <intake-root>/<slug>/.",
    )
    p_reddit.add_argument("--slug", required=True, help="Dataset slug for staging.")
    p_reddit.add_argument("--query", default=None, help="Search query.")
    p_reddit.add_argument("--subreddit", default=None, help="Subreddit to search/list.")
    p_reddit.add_argument("--user", default=None, help="Reddit username/author.")
    p_reddit.add_argument(
        "--sort",
        choices=["relevance", "hot", "new", "top", "rising", "comments"],
        default="top",
    )
    p_reddit.add_argument(
        "--timeframe",
        choices=["hour", "day", "week", "month", "year", "all"],
        default="all",
    )
    p_reddit.add_argument("--limit", type=int, default=None)
    p_reddit.add_argument(
        "--title-contains",
        default=None,
        help="Only keep posts whose title contains this phrase (case-insensitive).",
    )
    p_reddit.add_argument(
        "--backend",
        choices=["auto", "reddit", "pullpush"],
        default=None,
        help="Discovery backend (default from config: auto).",
    )
    p_reddit.add_argument(
        "--apply", action="store_true", help="Download files and write manifests."
    )

    p_pinterest = sub.add_parser(
        "pinterest", help="Discover public Pinterest pins and stage them."
    )
    p_pinterest.add_argument(
        "--intake-root",
        required=True,
        help="Crawl intake root; files stage under <intake-root>/<slug>/.",
    )
    p_pinterest.add_argument("--slug", required=True, help="Dataset slug for staging.")
    p_pinterest.add_argument("--query", default=None, help="Search query.")
    p_pinterest.add_argument(
        "--board",
        default=None,
        help="Public board URL or 'username/board-slug'.",
    )
    p_pinterest.add_argument("--limit", type=int, default=None)
    p_pinterest.add_argument(
        "--apply", action="store_true", help="Download files and write manifests."
    )

    p_gallery = sub.add_parser(
        "gallery",
        help=(
            "Discover media from a supported gallery/album/viewer URL "
            "(ImageBam, ImgBox, ImgBB, JPG6, EroMe, Bunkr, GirlsReleased, "
            "Civitai, imx/imagevenue/imagetwist, or direct media)."
        ),
    )
    p_gallery.add_argument(
        "--intake-root",
        required=True,
        help="Crawl intake root; files stage under <intake-root>/<slug>/.",
    )
    p_gallery.add_argument("--slug", required=True, help="Dataset slug for staging.")
    p_gallery.add_argument("--url", required=True, help="Gallery/album/viewer URL.")
    p_gallery.add_argument("--limit", type=int, default=None)
    p_gallery.add_argument(
        "--apply", action="store_true", help="Download files and write manifests."
    )

    p_instagram = sub.add_parser(
        "instagram",
        help=(
            "Discover media from an Instagram profile or post/reel URL "
            "(requires authenticated cookies via [crawl] or PODLING_INSTAGRAM_* env)."
        ),
    )
    p_instagram.add_argument(
        "--intake-root",
        required=True,
        help="Crawl intake root; files stage under <intake-root>/<slug>/.",
    )
    p_instagram.add_argument("--slug", required=True, help="Dataset slug for staging.")
    p_instagram.add_argument(
        "--username",
        default=None,
        help="Instagram username (e.g. NiCola) or omit and pass --url.",
    )
    p_instagram.add_argument(
        "--url",
        default=None,
        help="Instagram profile or /p/ /reel/ post URL.",
    )
    p_instagram.add_argument("--limit", type=int, default=None)
    p_instagram.add_argument(
        "--apply", action="store_true", help="Download files and write manifests."
    )

    return parser


def main(argv: Sequence[str] | None = None) -> int:
    parser = _build_parser()
    args = parser.parse_args(argv)
    try:
        cfg = load_config(args.config)
        if args.command == "show-config":
            _print_json(cfg.model_dump(mode="json"))
            return 0
        with allowed_roots_scope(cfg.paths.allowed_roots):
            if args.command == "reddit":
                reddit_res = crawl_reddit(
                    args.intake_root,
                    args.slug,
                    query=args.query,
                    subreddit=args.subreddit,
                    user=args.user,
                    sort=args.sort,
                    timeframe=args.timeframe,
                    limit=args.limit,
                    title_contains=args.title_contains,
                    backend=args.backend,
                    dry_run=not args.apply,
                    config=cfg,
                )
                _print_json(reddit_res.model_dump(mode="json"))
                return 1 if reddit_res.skipped_errors else 0
            if args.command == "pinterest":
                pinterest_res = crawl_pinterest(
                    args.intake_root,
                    args.slug,
                    query=args.query,
                    board=args.board,
                    limit=args.limit,
                    dry_run=not args.apply,
                    config=cfg,
                )
                _print_json(pinterest_res.model_dump(mode="json"))
                return 1 if pinterest_res.skipped_errors else 0
            if args.command == "gallery":
                gallery_res = crawl_gallery(
                    args.intake_root,
                    args.slug,
                    args.url,
                    limit=args.limit,
                    dry_run=not args.apply,
                    config=cfg,
                )
                _print_json(gallery_res.model_dump(mode="json"))
                return 1 if gallery_res.skipped_errors else 0
            if args.command == "instagram":
                instagram_res = crawl_instagram(
                    args.intake_root,
                    args.slug,
                    username=args.username,
                    url=args.url,
                    limit=args.limit,
                    dry_run=not args.apply,
                    config=cfg,
                )
                _print_json(instagram_res.model_dump(mode="json"))
                return 1 if instagram_res.skipped_errors else 0
        parser.error(f"Unknown command: {args.command}")
        return 2
    except DatasetPrepError as exc:
        _print_json({"error": str(exc)})
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
