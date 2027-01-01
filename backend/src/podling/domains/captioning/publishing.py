"""Explicit no-clobber sidecar publication for batch caption jobs."""

from __future__ import annotations

import os
import sqlite3
import tempfile
from collections.abc import Callable, Sequence
from pathlib import Path

from .images import count_unique_image_stems, resolve_dataset_folder, source_stamp
from .models import CaptionJobError, Variant
from .repository import CaptionRepository


def apply_trigger_prefix(caption: str, trigger: str) -> str:
    """Prepend ``trigger, `` unless the caption already equals or starts with ``trigger,``."""
    if trigger and caption != trigger and not caption.startswith(f"{trigger},"):
        return f"{trigger}, {caption}"
    return caption


def _publish_rows(
    *,
    rows: Sequence[sqlite3.Row],
    folder: Path,
    trigger: str,
    variant: Variant,
    stamp_fn: Callable[[Path], str],
) -> dict[str, int]:
    stems = count_unique_image_stems(folder)
    written, skipped = 0, 0
    for row in rows:
        path = folder / row["name"]
        caption = row[variant]
        try:
            if (
                not caption
                or stems[path.stem.casefold()] != 1
                or path.is_symlink()
                or stamp_fn(path) != row["stamp"]
            ):
                skipped += 1
                continue
            final_caption = apply_trigger_prefix(caption, trigger)
            with tempfile.NamedTemporaryFile(
                mode="w", encoding="utf-8", dir=folder
            ) as output:
                output.write(final_caption + "\n")
                output.flush()
                # A hard link publishes a complete file and never replaces existing edits.
                os.link(output.name, path.with_suffix(".txt"))
            written += 1
        except (FileExistsError, FileNotFoundError):
            skipped += 1
    return {"written": written, "skipped": skipped}


def publish_job_captions(
    *,
    repo: CaptionRepository,
    dataset_root: Path,
    job_id: str,
    variant: Variant,
    stamp_fn: Callable[[Path], str] = source_stamp,
) -> dict[str, int]:
    """Publish a completed job's variant via exclusive hard-link creation (never overwrites)."""
    status = repo.get_status(job_id)
    if status["status"] != "complete":
        raise CaptionJobError("Wait for caption generation to complete", 409)
    folder = resolve_dataset_folder(dataset_root, status["folder"])
    rows = repo.list_succeeded_images(job_id)
    result = _publish_rows(
        rows=rows,
        folder=folder,
        trigger=status["trigger"],
        variant=variant,
        stamp_fn=stamp_fn,
    )
    if result["written"] > 0:
        repo.add_published_counts(job_id, result["written"], 0)
    return result


def publish_batch_captions(
    *,
    repo: CaptionRepository,
    dataset_root: Path,
    job_id: str,
    variant: Variant,
    names: Sequence[str],
    stamp_fn: Callable[[Path], str] = source_stamp,
) -> dict[str, int]:
    """Publish newly completed batch rows immediately via exclusive no-clobber hard-links."""
    if not names:
        return {"written": 0, "skipped": 0}
    job_row = repo.get_job_row(job_id)
    folder = resolve_dataset_folder(dataset_root, job_row["folder"])
    rows = [row for row in repo.get_batch_rows(job_id, names) if row["error"] is None]
    result = _publish_rows(
        rows=rows,
        folder=folder,
        trigger=str(job_row.get("trigger") or ""),
        variant=variant,
        stamp_fn=stamp_fn,
    )
    repo.add_published_counts(job_id, result["written"], result["skipped"])
    return result
