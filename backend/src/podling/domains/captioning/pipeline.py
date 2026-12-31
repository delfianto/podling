"""Multi-stage captioning pipeline execution with per-image error isolation."""

from __future__ import annotations

import asyncio
import json
import sqlite3
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Literal

import httpx2 as httpx

from .images import encode_image_data_url, source_stamp
from .models import Preset, Stage
from .repository import CaptionRepository

StageKind = Literal["witness", "distill", "validate", "format"]
GenerateFn = Callable[[httpx.AsyncClient, Stage, str, str | None], Awaitable[str]]


def build_stage_plan(preset: Preset) -> list[tuple[str, StageKind, Stage | None]]:
    """Return ordered ``(label, kind, stage)`` entries for a captioning preset."""
    return [
        *(
            (f"Witness {number}", "witness", stage)
            for number, stage in enumerate(preset.witnesses, 1)
        ),
        ("Combine observations", "distill", preset.distill),
        ("Check against the image", "validate", preset.validate_image),
        ("Format captions", "format", preset.format_caption),
    ]


async def process_image_stage(
    *,
    client: httpx.AsyncClient,
    repo: CaptionRepository,
    job_id: str,
    folder: Path,
    preset: Preset,
    kind: StageKind,
    stage: Stage,
    row: sqlite3.Row,
    generate_fn: GenerateFn,
    encode_image_fn: Callable[[Path, int], str] = encode_image_data_url,
    stamp_fn: Callable[[Path], str] = source_stamp,
) -> None:
    """Execute one pipeline stage for one image, recording failures without halting the job."""
    name = row["name"]
    try:
        path = folder / name
        if path.is_symlink() or stamp_fn(path) != row["stamp"]:
            raise ValueError("Source image changed during captioning")
        evidence: list[str] = json.loads(row["evidence"])
        image: str | None = None
        context = ""
        if kind in {"witness", "validate"}:
            image = await asyncio.to_thread(
                encode_image_fn, path, preset.max_image_side
            )
        if kind != "witness":
            details: dict[str, object] = {"observations": evidence}
            if kind == "validate" and row["draft"]:
                details["draft"] = row["draft"]
            if kind == "format":
                details = {"caption": row["long"]}
            context = "\n\n" + json.dumps(details, ensure_ascii=False)
        result = await generate_fn(client, stage, context, image)
        if kind == "witness":
            evidence.append(result)
            repo.record_witness(job_id, name, evidence)
        elif kind == "distill":
            repo.record_distill(job_id, name, result)
        elif kind == "validate":
            repo.record_validated(job_id, name, result)
        else:
            variants = json.loads(result)
            short, taggy = variants["short"], variants["taggy"]
            if not all(
                isinstance(value, str) and value.strip() for value in (short, taggy)
            ):
                raise ValueError(
                    "Formatter must return nonempty short and taggy strings"
                )
            repo.record_formatted(job_id, name, short.strip(), taggy.strip())
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        IndexError,
        httpx.HTTPError,
    ) as exc:
        repo.record_image_error(job_id, name, str(exc))


async def execute_caption_pipeline(
    *,
    client: httpx.AsyncClient,
    repo: CaptionRepository,
    job_id: str,
    folder: Path,
    preset: Preset,
    generate_fn: GenerateFn,
    encode_image_fn: Callable[[Path, int], str] = encode_image_data_url,
    stamp_fn: Callable[[Path], str] = source_stamp,
) -> None:
    """Run all configured stages in order across remaining error-free images."""
    for label, kind, stage in build_stage_plan(preset):
        if stage is None:
            continue
        rows = repo.set_stage_and_list_pending(job_id, label)
        for image in rows:
            await process_image_stage(
                client=client,
                repo=repo,
                job_id=job_id,
                folder=folder,
                preset=preset,
                kind=kind,
                stage=stage,
                row=image,
                generate_fn=generate_fn,
                encode_image_fn=encode_image_fn,
                stamp_fn=stamp_fn,
            )
