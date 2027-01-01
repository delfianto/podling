"""Zero-swap multi-slot captioning pipeline with per-slot witness persistence and streaming output."""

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

_MAX_IMAGE_CACHE_ENTRIES = 64
_SHORT_STAGE_LABELS: dict[str, str] = {
    "Combine observations": "Combine",
    "Check against the image": "Check",
    "Format captions": "Format",
}


def _parse_evidence(raw: object) -> list[str]:
    if not isinstance(raw, str):
        return []
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        return []
    return (
        [item for item in parsed if isinstance(item, str)]
        if isinstance(parsed, list)
        else []
    )


def _parse_evidence_slots(raw: object, witness_count: int) -> list[str | None]:
    slots: list[str | None] = [None] * witness_count
    if not isinstance(raw, str):
        return slots
    try:
        parsed = json.loads(raw)
    except (TypeError, ValueError):
        return slots
    if isinstance(parsed, list):
        for idx in range(min(len(parsed), witness_count)):
            item = parsed[idx]
            if isinstance(item, str):
                slots[idx] = item
    return slots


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


def _group_contiguous_stages(
    raw_plan: list[tuple[str, StageKind, Stage, int]],
) -> list[tuple[str, str, list[tuple[str, StageKind, Stage, int]]]]:
    """Fuse consecutive stages sharing the exact same model profile into one resident group."""
    groups: list[tuple[str, str, list[tuple[str, StageKind, Stage, int]]]] = []
    for entry in raw_plan:
        model = entry[2].model
        if groups and groups[-1][0] == model:
            groups[-1][2].append(entry)
        else:
            groups.append((model, "", [entry]))
    labeled: list[tuple[str, str, list[tuple[str, StageKind, Stage, int]]]] = []
    for model, _, entries in groups:
        if len(entries) == 1:
            label = entries[0][0]
        else:
            label = " · ".join(
                _SHORT_STAGE_LABELS.get(item[0], item[0]) for item in entries
            )
        labeled.append((model, label, entries))
    return labeled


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
        evidence = _parse_evidence(row["evidence"])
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


def _is_stage_done(kind: StageKind, row: sqlite3.Row, witness_number: int) -> bool:
    if kind == "witness":
        return len(_parse_evidence(row["evidence"])) >= witness_number
    if kind == "distill":
        return row["draft"] is not None
    if kind == "validate":
        return bool(row["validated"])
    return row["short"] is not None


async def _execute_parallel_witnesses(
    *,
    client: httpx.AsyncClient,
    repo: CaptionRepository,
    job_id: str,
    folder: Path,
    preset: Preset,
    rows: list[sqlite3.Row],
    max_concurrent_models: int,
    parallel_requests: int = 1,
    generate_fn: GenerateFn,
    encode_image_fn: Callable[[Path, int], str],
    stamp_fn: Callable[[Path], str],
    on_progress: Callable[[], None] | None = None,
) -> None:
    witness_count = len(preset.witnesses)
    per_model_slots = max(1, parallel_requests)
    distinct_models = list(dict.fromkeys(stage.model for stage in preset.witnesses))
    model_cap = asyncio.Semaphore(min(max_concurrent_models, len(distinct_models)))
    model_semaphores = {
        model: asyncio.Semaphore(per_model_slots) for model in distinct_models
    }
    slots_by_image: dict[str, list[str | None]] = {}
    pending_readers: dict[str, int] = {}
    for row in rows:
        slots = _parse_evidence_slots(row["evidence"], witness_count)
        slots_by_image[row["name"]] = slots
        pending_readers[row["name"]] = sum(1 for item in slots if item is None)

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
                remaining = pending_readers.get(name, 1) - 1
                pending_readers[name] = remaining
                if remaining <= 0:
                    image_cache.pop(name, None)
                return cached
            encoded = await asyncio.to_thread(
                encode_image_fn, path, preset.max_image_side
            )
            remaining = pending_readers.get(name, 1) - 1
            pending_readers[name] = remaining
            if remaining > 0:
                if len(image_cache) >= _MAX_IMAGE_CACHE_ENTRIES:
                    image_cache.pop(next(iter(image_cache)), None)
                image_cache[name] = encoded
            return encoded

    async def run_witness_stage(witness_idx: int, stage: Stage) -> None:
        missing_rows = [
            row for row in rows if slots_by_image[row["name"]][witness_idx] is None
        ]
        if not missing_rows:
            return
        cursor = 0
        worker_count = min(per_model_slots, len(missing_rows))

        async def worker() -> None:
            nonlocal cursor
            while True:
                if cursor >= len(missing_rows):
                    return
                row = missing_rows[cursor]
                cursor += 1
                name = row["name"]
                if name in failed_images:
                    continue
                try:
                    image = await get_encoded_image(name, row["stamp"])
                    async with model_semaphores[stage.model]:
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
                        image_cache.pop(name, None)
                        repo.record_image_error(job_id, name, str(exc))
                        if on_progress:
                            on_progress()
                    continue

                if name in failed_images:
                    continue
                slots_by_image[name][witness_idx] = result
                all_done = repo.record_witness_slot(
                    job_id, name, witness_idx, witness_count, result
                )
                if all_done and on_progress:
                    on_progress()

        async with model_cap:
            await asyncio.gather(*(worker() for _ in range(worker_count)))

    await asyncio.gather(
        *(run_witness_stage(idx, stage) for idx, stage in enumerate(preset.witnesses))
    )


async def execute_caption_pipeline(
    *,
    client: httpx.AsyncClient | None,
    repo: CaptionRepository,
    job_id: str,
    folder: Path,
    preset: Preset,
    generate_fn: GenerateFn,
    encode_image_fn: Callable[[Path, int], str] = encode_image_data_url,
    stamp_fn: Callable[[Path], str] = source_stamp,
    max_concurrent_models: int = 1,
    parallel_requests: int = 1,
    tag_image_fn: TagImageFn | None = None,
    batch_size: int = 0,
    on_batch_complete: Callable[[list[str]], None] | None = None,
    on_models_transition: Callable[[list[str]], Awaitable[None]] | None = None,
    on_progress: Callable[[], None] | None = None,
) -> None:
    """Run resident model groups with multi-slot concurrency, per-slot witness persistence, and streaming .txt output."""
    all_rows = repo.list_job_image_rows(job_id)
    if not all_rows:
        return

    chunk_size = batch_size if batch_size > 0 else len(all_rows)
    batches = [
        all_rows[i : i + chunk_size] for i in range(0, len(all_rows), chunk_size)
    ]
    batch_count = len(batches)
    slots_per_worker = max(1, parallel_requests)

    has_tagger_stage = preset.onnx_tagger is not None and tag_image_fn is not None
    pure_tagger = has_tagger_stage and not preset.witnesses
    distinct_witness_models = {stage.model for stage in preset.witnesses}
    run_parallel_witnesses = (
        max_concurrent_models >= 2
        and len(preset.witnesses) >= 2
        and len(distinct_witness_models) >= 2
    )

    raw_plan: list[tuple[str, StageKind, Stage, int]] = []
    witness_counter = 0
    for label, kind, stage in build_stage_plan(preset):
        if kind == "witness":
            witness_counter += 1
        if stage is None or (run_parallel_witnesses and kind == "witness"):
            continue
        raw_plan.append(
            (label, kind, stage, witness_counter if kind == "witness" else 0)
        )

    model_groups = _group_contiguous_stages(raw_plan)
    stage_count = max(
        1,
        (1 if has_tagger_stage else 0)
        + (1 if run_parallel_witnesses else 0)
        + len(model_groups),
    )

    for batch_index, initial_batch in enumerate(batches, 1):
        if all(bool(row["completed"]) for row in initial_batch):
            continue
        batch_names = [row["name"] for row in initial_batch]
        stage_index = 0
        loaded_models: set[str] = set()

        if has_tagger_stage and tag_image_fn is not None:
            stage_index += 1
            label = "Tag images (ONNX)" if pure_tagger else "Extract booru tags (ONNX)"
            batch_rows = [
                row
                for row in repo.get_batch_rows(job_id, batch_names)
                if not row["completed"] and row["error"] is None
            ]
            already_done = [row for row in batch_rows if row["taggy"] is not None]
            todo = [row for row in batch_rows if row["taggy"] is None]
            repo.set_batch_stage(
                job_id,
                label,
                batch_index=batch_index,
                batch_count=batch_count,
                stage_index=stage_index,
                stage_count=stage_count,
                stage_done=len(already_done),
                stage_total=len(batch_rows),
            )
            if on_progress:
                on_progress()
            for row in todo:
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
                repo.increment_stage_done(job_id)
                if pure_tagger:
                    done_names = repo.mark_batch_completed(job_id, [name])
                    if done_names and on_batch_complete:
                        on_batch_complete(done_names)
                if on_progress:
                    on_progress()

        if run_parallel_witnesses:
            if client is None:
                raise RuntimeError("HTTP client is required for witness stages")
            stage_index += 1
            label = f"Witnesses 1–{len(preset.witnesses)}"
            witness_count = len(preset.witnesses)
            batch_rows = [
                row
                for row in repo.get_batch_rows(job_id, batch_names)
                if not row["completed"] and row["error"] is None
            ]
            already_done = [
                row
                for row in batch_rows
                if all(
                    item is not None
                    for item in _parse_evidence_slots(row["evidence"], witness_count)
                )
            ]
            todo = [
                row
                for row in batch_rows
                if not all(
                    item is not None
                    for item in _parse_evidence_slots(row["evidence"], witness_count)
                )
            ]
            repo.set_batch_stage(
                job_id,
                label,
                batch_index=batch_index,
                batch_count=batch_count,
                stage_index=stage_index,
                stage_count=stage_count,
                stage_done=len(already_done),
                stage_total=len(batch_rows),
            )
            if on_progress:
                on_progress()

            if todo:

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
                    rows=todo,
                    max_concurrent_models=max_concurrent_models,
                    parallel_requests=slots_per_worker,
                    generate_fn=generate_fn,
                    encode_image_fn=encode_image_fn,
                    stamp_fn=stamp_fn,
                    on_progress=_on_parallel_progress,
                )
                loaded_models.update(distinct_witness_models)

        for group_idx, (group_model, group_label, group_stages) in enumerate(
            model_groups
        ):
            if client is None:
                raise RuntimeError("HTTP client is required for LLM caption stages")

            remaining_models = {m for m, _, _ in model_groups[group_idx:]}
            finished_models = sorted(loaded_models - remaining_models)
            if finished_models and on_models_transition is not None:
                await on_models_transition(finished_models)
                loaded_models -= set(finished_models)

            stage_index += 1
            is_final_group = group_idx == len(model_groups) - 1
            batch_rows = [
                row
                for row in repo.get_batch_rows(job_id, batch_names)
                if not row["completed"] and row["error"] is None
            ]
            already_done = [
                row
                for row in batch_rows
                if all(
                    _is_stage_done(kind, row, w_num)
                    for _, kind, _, w_num in group_stages
                )
            ]
            todo = [
                row
                for row in batch_rows
                if not all(
                    _is_stage_done(kind, row, w_num)
                    for _, kind, _, w_num in group_stages
                )
            ]
            repo.set_batch_stage(
                job_id,
                group_label,
                batch_index=batch_index,
                batch_count=batch_count,
                stage_index=stage_index,
                stage_count=stage_count,
                stage_done=len(already_done),
                stage_total=len(batch_rows),
            )
            if on_progress:
                on_progress()

            if todo:
                loaded_models.add(group_model)
                cursor = 0
                worker_count = min(slots_per_worker, len(todo))
                batch_todo = todo
                stages_for_group = group_stages
                publish_on_done = is_final_group

                async def group_worker(
                    _todo: list[sqlite3.Row] = batch_todo,
                    _stages: list[tuple[str, StageKind, Stage, int]] = stages_for_group,
                    _is_final: bool = publish_on_done,
                ) -> None:
                    nonlocal cursor
                    while True:
                        if cursor >= len(_todo):
                            return
                        image = _todo[cursor]
                        cursor += 1
                        name = image["name"]
                        for _, kind, stage, w_num in _stages:
                            fresh = repo.get_image_row(job_id, name)
                            if fresh is None or fresh["error"] is not None:
                                break
                            if _is_stage_done(kind, fresh, w_num):
                                continue
                            await process_image_stage(
                                client=client,
                                repo=repo,
                                job_id=job_id,
                                folder=folder,
                                preset=preset,
                                kind=kind,
                                stage=stage,
                                row=fresh,
                                generate_fn=generate_fn,
                                encode_image_fn=encode_image_fn,
                                stamp_fn=stamp_fn,
                                on_progress=None,
                            )
                        repo.increment_stage_done(job_id)
                        if _is_final:
                            done_names = repo.mark_batch_completed(job_id, [name])
                            if done_names and on_batch_complete:
                                on_batch_complete(done_names)
                        if on_progress:
                            on_progress()

                await asyncio.gather(*(group_worker() for _ in range(worker_count)))

        newly_completed = repo.mark_batch_completed(job_id, batch_names)
        if on_batch_complete and newly_completed:
            on_batch_complete(newly_completed)
        if on_progress:
            on_progress()
