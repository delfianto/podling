"""Staged intake inbox management for web crawls."""

from __future__ import annotations

import json
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from dataset_core.paths import (
    DatasetPrepError,
    check_allowed_root,
    sanitize_stem,
    unique_dest_path,
)

from .models import CrawlManifestEntry, CrawlMediaItem, CrawlResult, CrawlSkip

BUCKETS = ("stills", "video_raw", "lowres_or_noisy")
META_DIR = "_crawl_meta"


def _now_iso() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


def bucket_for(
    kind: str,
    width: int | None,
    height: int | None,
    lowres_short_side: int,
) -> str:
    """Choose a staging bucket from media kind and known dimensions."""
    if kind == "video":
        return "video_raw"
    if (
        width is not None
        and height is not None
        and min(width, height) < lowres_short_side
    ):
        return "lowres_or_noisy"
    return "stills"


class CrawlStaging:
    """Manage `<intake_root>/<dataset_slug>` buckets and provenance metadata."""

    def __init__(self, intake_root: str | Path, slug: str) -> None:
        raw_slug = str(slug).strip()
        if not raw_slug:
            raise DatasetPrepError("Crawl slug must not be empty")
        self.slug = sanitize_stem(raw_slug)
        self.intake_root = check_allowed_root(Path(intake_root))
        self.root = check_allowed_root(self.intake_root / self.slug)
        self.meta_dir = self.root / META_DIR
        self.manifest_path = self.meta_dir / "manifest.jsonl"
        self.queries_path = self.meta_dir / "queries.jsonl"
        self.skipped_path = self.meta_dir / "skipped.jsonl"
        self.summary_path = self.meta_dir / "summary.md"
        self._reserved: set[Path] = set()

    def ensure_dirs(self) -> None:
        self.root.mkdir(parents=True, exist_ok=True)
        self.meta_dir.mkdir(parents=True, exist_ok=True)
        for bucket in BUCKETS:
            (self.root / bucket).mkdir(exist_ok=True)

    def _read_jsonl(self, path: Path) -> tuple[list[dict[str, Any]], list[str]]:
        if not path.is_file():
            return [], []
        try:
            lines = path.read_text(encoding="utf-8").splitlines()
        except OSError as exc:
            return [], [f"Failed to read {path}: {exc}"]
        entries: list[dict[str, Any]] = []
        warnings: list[str] = []
        for lineno, line in enumerate(lines, start=1):
            stripped = line.strip()
            if not stripped:
                continue
            try:
                parsed: object = json.loads(stripped)
            except json.JSONDecodeError as exc:
                warnings.append(
                    f"Skipped malformed JSONL line in {path.name}:{lineno}: {exc}"
                )
                continue
            if isinstance(parsed, dict):
                entries.append(parsed)
            else:
                warnings.append(
                    f"Skipped non-object JSONL line in {path.name}:{lineno}"
                )
        return entries, warnings

    def read_manifest_entries(self) -> list[dict[str, Any]]:
        entries, _ = self._read_jsonl(self.manifest_path)
        return entries

    def load_known(self) -> tuple[set[str], set[str], list[str]]:
        """Return known source URLs, SHA-256 hashes, and manifest parse warnings."""
        entries, warnings = self._read_jsonl(self.manifest_path)
        urls: set[str] = set()
        hashes: set[str] = set()
        for entry in entries:
            source_url = entry.get("source_url")
            if isinstance(source_url, str) and source_url:
                urls.add(source_url)
            digest = entry.get("sha256")
            if isinstance(digest, str) and digest:
                hashes.add(digest)
        return urls, hashes, warnings

    def plan_destination(
        self,
        item: CrawlMediaItem,
        bucket: str,
        ext: str,
    ) -> Path:
        if bucket not in BUCKETS:
            raise DatasetPrepError(f"Unknown crawl bucket: {bucket!r}")
        bucket_dir = self.root / bucket
        stem = f"{item.platform}_{sanitize_stem(item.post_id)}_{item.index + 1:02d}"
        return unique_dest_path(bucket_dir, f"{stem}{ext}", self._reserved)

    def append_manifest(self, entry: CrawlManifestEntry) -> None:
        self.meta_dir.mkdir(parents=True, exist_ok=True)
        with self.manifest_path.open("a", encoding="utf-8") as stream:
            stream.write(entry.model_dump_json() + "\n")

    def append_query(self, record: dict[str, Any]) -> None:
        self.meta_dir.mkdir(parents=True, exist_ok=True)
        with self.queries_path.open("a", encoding="utf-8") as stream:
            stream.write(json.dumps(record, sort_keys=True) + "\n")

    def append_skipped(self, skips: list[CrawlSkip]) -> None:
        if not skips:
            return
        self.meta_dir.mkdir(parents=True, exist_ok=True)
        with self.skipped_path.open("a", encoding="utf-8") as stream:
            for skip in skips:
                stream.write(skip.model_dump_json() + "\n")

    def record_run(self, result: CrawlResult) -> None:
        self.append_query(
            {
                "timestamp": _now_iso(),
                "platform": result.platform,
                "queries": result.queries,
                "dry_run": result.dry_run,
                "discovered": result.discovered,
                "downloaded": result.downloaded,
                "would_download": result.would_download,
                "buckets": result.buckets,
                "skipped_errors": result.skipped_errors,
            }
        )
        self.append_skipped(result.skipped)
        self.write_summary(result)

    def write_summary(self, result: CrawlResult) -> None:
        self.meta_dir.mkdir(parents=True, exist_ok=True)
        entries = self.read_manifest_entries()
        bucket_counts = Counter(
            str(entry.get("bucket", "unknown")) for entry in entries
        )
        suffix_counts: Counter[str] = Counter()
        for entry in entries:
            suffix = Path(str(entry.get("local_path", ""))).suffix.lower()
            if suffix:
                suffix_counts[suffix] += 1
        queries, _ = self._read_jsonl(self.queries_path)
        skips, _ = self._read_jsonl(self.skipped_path)
        skip_counts = Counter(str(skip.get("reason", "unknown")) for skip in skips)

        lines: list[str] = [
            f"# Crawl summary — `{self.slug}`",
            "",
            f"- Staging root: `{self.root}`",
            (
                f"- Last run: `{result.platform}` — discovered {result.discovered}, "
                f"downloaded {result.downloaded}, skipped duplicates "
                f"{result.skipped_duplicates}, errors {result.skipped_errors}"
            ),
            f"- Updated: {_now_iso()}",
            "",
            "## Sources checked",
        ]
        if queries:
            for record in queries[-25:]:
                query_list = record.get("queries")
                label = (
                    ", ".join(str(q) for q in query_list)
                    if isinstance(query_list, list)
                    else str(query_list or "")
                )
                platform = str(record.get("platform", ""))
                lines.append(f"- `{platform}`: {label}")
        else:
            lines.append("- (none logged yet)")
        lines.extend(["", "## Files collected (manifest)"])
        for bucket in BUCKETS:
            lines.append(f"- `{bucket}/`: {bucket_counts.get(bucket, 0)}")
        lines.extend(["", "## Skipped sources"])
        if skip_counts:
            for reason, count in sorted(skip_counts.items()):
                lines.append(f"- `{reason}`: {count}")
        else:
            lines.append("- (none)")

        lines.extend(["", "## Flags for `dataset-prep`"])
        video_count = bucket_counts.get("video_raw", 0)
        lowres_count = bucket_counts.get("lowres_or_noisy", 0)
        lines.append(
            f"- `video_raw/`: {video_count} file(s) likely need frame extraction, "
            "letterbox trimming, and Fibo2/SeedVR2 triage."
        )
        lines.append(
            f"- `lowres_or_noisy/`: {lowres_count} file(s) should route through "
            "Fibo2 restoration + SeedVR2 upscaling."
        )
        non_fizgig = {
            suffix: count
            for suffix, count in sorted(suffix_counts.items())
            if suffix not in {".png", ".jpg", ".jpeg", ".webp"}
        }
        if non_fizgig:
            rendered = ", ".join(
                f"`{suffix}` x{count}" for suffix, count in non_fizgig.items()
            )
            lines.append(
                f"- Formats not directly accepted by Fizgig (convert before training): "
                f"{rendered}"
            )
        else:
            lines.append("- No unsupported image formats in manifest.")
        self.summary_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
