"""Multi-stage captioning pipeline execution with parallel witnesses and ONNX taggers."""

from __future__ import annotations

import asyncio
import json
import sqlite3
from collections.abc import Awaitable, Callable, Mapping
from pathlib import Path
from typing import Literal

import httpx2 as httpx

from podling.integrations.llama.client import DaemonProfileInfo

from .images import encode_image_data_url, source_stamp
from .models import Preset, Stage
from .repository import CaptionRepository

StageKind = Literal["witness", "distill", "validate", "format"]
GenerateFn = Callable[[httpx.AsyncClient, Stage, str, str | None], Awaitable[str]]
TagImageFn = Callable[[Path], str]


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


def collect_preset_models(preset: Preset) -> list[str]:
    """Return unique model profile IDs referenced across all configured stages."""
    stages: list[Stage | None] = [
        *preset.witnesses,
        preset.distill,
        preset.validate_image,
        preset.format_caption,
    ]
    seen: dict[str, None] = {}
    for stage in stages:
        if stage is not None:
            seen[stage.model] = None
    return list(seen)


def validate_preset_against_daemon_profiles(
    preset: Preset, profiles: Mapping[str, DaemonProfileInfo]
) -> None:
    """Validate that preset models exist on the daemon and support required modalities."""
    for kind, stage in (
        *(("witness", w) for w in preset.witnesses),
        ("distill", preset.distill),
        ("validate", preset.validate_image),
        ("format", preset.format_caption),
    ):
        if stage is None:
            continue
        info = profiles.get(stage.model)
        if info is None:
            raise RuntimeError(
                f"Profile {stage.model!r} is not registered on the llama daemon"
            )
        if kind in {"witness", "validate"} and "vision" not in info.capabilities:
            raise RuntimeError(
                f"Profile {stage.model!r} does not support vision inputs"
            )


async def execute_onnx_tagger_stage(
    *,
    repo: CaptionRepository,
    job_id: str,
    folder: Path,
    preset: Preset,
    tag_image_fn: TagImageFn,
    stamp_fn: Callable[[Path], str] = source_stamp,
    on_progress: Callable[[], None] | None = None,
) -> None:
    """Run ONNX Danbooru tagging across pending images with per-image error isolation."""
    label = "Tag images (ONNX)" if not preset.witnesses else "Extract booru tags (ONNX)"
    rows = repo.set_stage_and_list_pending(job_id, label)
    if on_progress:
        on_progress()
    pure_tagger = not preset.witnesses
    for row in rows:
        name = row["name"]
        try:
            path = folder / name
            if path.is_symlink() or stamp_fn(path) != row["stamp"]:
                raise ValueError("Source image changed during captioning")
            tags_text = await asyncio.to_thread(tag_image_fn, path)
            repo.record_tagger(
                job_id,
                name,
                tags_text,
                set_long_if_empty=pure_tagger,
            )
        except (OSError, ValueError, KeyError, TypeError, RuntimeError) as exc:
            repo.record_image_error(job_id, name, str(exc))
        if on_progress:
            on_progress()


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
    on_progress: Callable[[], None] | None = None,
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
            if kind in {"distill", "validate"} and preset.onnx_tagger and row["taggy"]:
                details["booru_tags"] = row["taggy"]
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
            repo.record_formatted(
                job_id,
                name,
                short.strip(),
                taggy.strip(),
                preserve_existing_taggy=bool(preset.onnx_tagger),
            )
    except (
        OSError,
        ValueError,
        KeyError,
        TypeError,
        IndexError,
        httpx.HTTPError,
    ) as exc:
        repo.record_image_error(job_id, name, str(exc))
    if on_progress:
        on_progress()


async def _execute_parallel_witnesses(
    *,
    client: httpx.AsyncClient,
    repo: CaptionRepository,
    job_id: str,
    folder: Path,
    preset: Preset,
    rows: list[sqlite3.Row],
    max_concurrent_models: int,
    generate_fn: GenerateFn,
    encode_image_fn: Callable[[Path, int], str],
    stamp_fn: Callable[[Path], str],
    on_progress: Callable[[], None] | None = None,
) -> None:
    witness_count = len(preset.witnesses)
    distinct_models = list(dict.fromkeys(stage.model for stage in preset.witnesses))
    concurrency = min(max_concurrent_models, len(distinct_models))
    semaphore = asyncio.Semaphore(concurrency)
    model_locks = {model: asyncio.Lock() for model in distinct_models}
    slots_by_image: dict[str, list[str | None]] = {
        row["name"]: [None] * witness_count for row in rows
    }
    failed_images: set[str] = set()
    image_cache: dict[str, str] = {}
    encode_locks: dict[str, asyncio.Lock] = {
        row["name"]: asyncio.Lock() for row in rows
    }

    async def get_encoded_image(name: str, expected_stamp: str) -> str:
        async with encode_locks[name]:
            path = folder / name
            if path.is_symlink() or stamp_fn(path) != expected_stamp:
                raise ValueError("Source image changed during captioning")
            cached = image_cache.get(name)
            if cached is not None:
                return cached
            encoded = await asyncio.to_thread(
                encode_image_fn, path, preset.max_image_side
            )
            image_cache[name] = encoded
            return encoded

    async def run_witness_worker(witness_idx: int, stage: Stage) -> None:
        async with model_locks[stage.model], semaphore:
            for row in rows:
                name = row["name"]
                if name in failed_images:
                    continue
                try:
                    image = await get_encoded_image(name, row["stamp"])
                    result = await generate_fn(client, stage, "", image)
                except (
                    OSError,
                    ValueError,
                    KeyError,
                    TypeError,
                    IndexError,
                    httpx.HTTPError,
                ) as exc:
                    if name not in failed_images:
                        failed_images.add(name)
                        repo.record_image_error(job_id, name, str(exc))
                        if on_progress:
                            on_progress()
                    continue

                if name in failed_images:
                    continue
                slots = slots_by_image[name]
                slots[witness_idx] = result
                if all(item is not None for item in slots):
                    repo.record_witness(
                        job_id, name, [item for item in slots if item is not None]
                    )
                    if on_progress:
                        on_progress()

    await asyncio.gather(
        *(run_witness_worker(idx, stage) for idx, stage in enumerate(preset.witnesses))
    )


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
    max_concurrent_models: int = 1,
    tag_image_fn: TagImageFn | None = None,
    on_progress: Callable[[], None] | None = None,
) -> None:
    """Run all configured stages in order, supporting ONNX taggers and parallel witnesses."""
    if preset.onnx_tagger is not None and tag_image_fn is not None:
        await execute_onnx_tagger_stage(
            repo=repo,
            job_id=job_id,
            folder=folder,
            preset=preset,
            tag_image_fn=tag_image_fn,
            stamp_fn=stamp_fn,
            on_progress=on_progress,
        )

    distinct_witness_models = {stage.model for stage in preset.witnesses}
    run_parallel_witnesses = (
        max_concurrent_models >= 2
        and len(preset.witnesses) >= 2
        and len(distinct_witness_models) >= 2
    )

    plan_stages: list[tuple[str, StageKind, Stage]] = [
        (label, kind, stage)
        for label, kind, stage in build_stage_plan(preset)
        if stage is not None and not (run_parallel_witnesses and kind == "witness")
    ]
    has_tagger_stage = preset.onnx_tagger is not None and tag_image_fn is not None
    stage_count = (
        (1 if has_tagger_stage else 0)
        + (1 if run_parallel_witnesses else 0)
        + len(plan_stages)
    )
    stage_index = 1 if has_tagger_stage else 0

    if run_parallel_witnesses:
        stage_index += 1
        label = f"Witnesses 1–{len(preset.witnesses)}"
        rows = repo.set_stage_and_list_pending(job_id, label)
        repo.set_stage_meta(job_id, stage_index, max(1, stage_count), len(rows))
        if on_progress:
            on_progress()

        def _on_parallel_progress() -> None:
            repo.increment_stage_done(job_id)
            if on_progress:
                on_progress()

        await _execute_parallel_witnesses(
            client=client,
            repo=repo,
            job_id=job_id,
            folder=folder,
            preset=preset,
            rows=rows,
            max_concurrent_models=max_concurrent_models,
            generate_fn=generate_fn,
            encode_image_fn=encode_image_fn,
            stamp_fn=stamp_fn,
            on_progress=_on_parallel_progress,
        )

    for label, kind, stage in plan_stages:
        stage_index += 1
        rows = repo.set_stage_and_list_pending(job_id, label)
        repo.set_stage_meta(job_id, stage_index, max(1, stage_count), len(rows))
        if on_progress:
            on_progress()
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
                on_progress=None,
            )
            repo.increment_stage_done(job_id)
            if on_progress:
                on_progress()
