"""CaptionJobs orchestration service coordinating repository, images, pipeline, and publishing."""

from __future__ import annotations

import asyncio
import contextlib
import sqlite3
from collections.abc import AsyncGenerator, Generator
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from uuid import uuid4

import httpx2 as httpx

from podling.core.settings import derive_trigger
from podling.integrations.llama.client import (
    fetch_daemon_profiles,
    fetch_daemon_runtime,
    generate_completion,
    unload_daemon_profiles,
)
from podling.integrations.llama.daemon import open_llama_session
from podling.integrations.onnx_tagger import OnnxTaggerCache, OnnxTaggerSpec

from .images import (
    encode_image_data_url,
    resolve_dataset_folder,
    select_eligible_images,
    source_stamp,
)
from .models import (
    CaptionJobError,
    OnnxTaggerConfig,
    Preset,
    ResumeJob,
    Settings,
    Stage,
    StartJob,
    Variant,
    format_preset_options,
    load_caption_settings,
    preset_variants,
)
from .pipeline import (
    StageKind,
    collect_preset_models,
    execute_caption_pipeline,
    process_image_stage,
    validate_preset_against_daemon_profiles,
)
from .publishing import publish_batch_captions, publish_job_captions
from .repository import CaptionRepository


def _resolve_tagger_spec(tagger_root: Path, cfg: OnnxTaggerConfig) -> OnnxTaggerSpec:
    resolved_root = tagger_root.resolve()
    model_path = (
        Path(cfg.model) if Path(cfg.model).is_absolute() else resolved_root / cfg.model
    )
    tags_path = (
        Path(cfg.tags) if Path(cfg.tags).is_absolute() else resolved_root / cfg.tags
    )
    return OnnxTaggerSpec(
        kind=cfg.kind,
        model_path=model_path,
        tags_path=tags_path,
        threshold=cfg.threshold,
        max_tags=cfg.max_tags,
        include_character_tags=cfg.include_character_tags,
        replace_underscores=cfg.replace_underscores,
    )


class CaptionJobs:
    def __init__(
        self,
        config: Path,
        dataset_root: Path,
        state: Path,
        runner: str = "llama",
        caption_url: str | None = None,
        unload_on_finish: bool = True,
        tagger_root: Path = Path("/srv/models/captioner"),
        tagger_cache: OnnxTaggerCache | None = None,
    ):
        self.config = config
        self.root = dataset_root.resolve()
        self.state = state
        self.repo = CaptionRepository(state)
        self.runner = runner
        self.caption_url = caption_url.rstrip("/") if caption_url else None
        self.unload_on_finish = unload_on_finish
        self.tagger_root = tagger_root
        self.tagger_cache = tagger_cache or OnnxTaggerCache()
        self.task: asyncio.Task[None] | None = None
        self.active_job: str | None = None
        self._subscribers: dict[str, set[asyncio.Queue[dict[str, Any]]]] = {}

    def _notify(self, job: str) -> None:
        subs = self._subscribers.get(job)
        if not subs:
            return
        with contextlib.suppress(CaptionJobError):
            snap = self.status(job)
            for queue in list(subs):
                while queue.full():
                    with contextlib.suppress(asyncio.QueueEmpty):
                        queue.get_nowait()
                with contextlib.suppress(asyncio.QueueFull):
                    queue.put_nowait(snap)

    async def subscribe(self, job: str) -> AsyncGenerator[dict[str, Any]]:
        terminal = frozenset({"complete", "failed", "cancelled"})
        initial = self.status(job)
        queue: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=1)
        subs = self._subscribers.setdefault(job, set())
        subs.add(queue)
        try:
            yield initial
            if initial["status"] in terminal:
                return
            latest = self.status(job)
            if latest != initial:
                yield latest
            if latest["status"] in terminal:
                return
            while True:
                snap = await queue.get()
                yield snap
                if snap["status"] in terminal:
                    return
        finally:
            subs.discard(queue)
            if not subs:
                self._subscribers.pop(job, None)

    @contextlib.contextmanager
    def database(self) -> Generator[sqlite3.Connection]:
        with self.repo.connect() as database:
            yield database

    def recover(self) -> None:
        self.repo.recover_interrupted()

    async def close(self) -> None:
        if self.task and not self.task.done():
            # Cancellation before the first coroutine step would skip run's cleanup.
            asyncio.get_running_loop().call_soon(self.task.cancel)
            with contextlib.suppress(asyncio.CancelledError):
                await self.task

    def settings(self) -> tuple[Settings, Path | None, str]:
        return load_caption_settings(self.config, self.caption_url)

    def options(self):
        settings, _, _ = self.settings()
        return format_preset_options(settings)

    def folder(self, name: str) -> Path:
        return resolve_dataset_folder(self.root, name)

    @staticmethod
    def stamp(path: Path) -> str:
        return source_stamp(path)

    def start(self, data: StartJob):
        if self.task and not self.task.done():
            raise CaptionJobError("A caption job is already running", 409)
        settings, registry, url = self.settings()
        preset = settings.presets.get(data.preset)
        if preset is None:
            raise CaptionJobError("Unknown caption preset")
        allowed_variants = preset_variants(preset)
        if (
            data.auto_apply_variant is not None
            and data.auto_apply_variant not in allowed_variants
        ):
            raise CaptionJobError(
                f"Preset {data.preset!r} does not produce variant {data.auto_apply_variant!r}"
            )
        folder = self.folder(data.folder)
        eligible = select_eligible_images(folder, data.limit)
        if not eligible:
            raise CaptionJobError(
                "No uncaptioned images with unique sidecar names were found"
            )
        tagger_spec = (
            _resolve_tagger_spec(self.tagger_root, settings.taggers[preset.onnx_tagger])
            if preset.onnx_tagger is not None
            else None
        )
        job = uuid4().hex
        trigger = (
            derive_trigger(folder.name)
            if data.trigger is None
            else data.trigger.strip()
        )
        self.repo.create_job(
            job,
            str(folder.relative_to(self.root)),
            data.preset,
            trigger,
            [(path.name, self.stamp(path)) for path in eligible],
            batch_size=data.batch_size,
            parallel_requests=data.parallel_requests,
            auto_apply_variant=data.auto_apply_variant,
        )
        self.active_job = job
        self.task = asyncio.create_task(
            self.run(
                job,
                folder,
                preset,
                registry,
                url,
                tagger_spec=tagger_spec,
                batch_size=data.batch_size,
                parallel_requests=data.parallel_requests,
                auto_apply_variant=data.auto_apply_variant,
            )
        )
        self._notify(job)
        return self.status(job)

    def resume(self, job: str, data: ResumeJob | None = None) -> dict[str, Any]:
        if self.task and not self.task.done():
            raise CaptionJobError("A caption job is already running", 409)
        row = self.repo.get_job_row(job)
        if row["status"] not in {"interrupted", "cancelled", "failed"}:
            raise CaptionJobError(
                "Only interrupted, cancelled, or failed caption jobs can be resumed",
                409,
            )
        settings, registry, url = self.settings()
        preset = settings.presets.get(row["preset"])
        if preset is None:
            raise CaptionJobError("Unknown caption preset")
        auto_apply_variant: Variant | None = (
            data.auto_apply_variant
            if data is not None and data.auto_apply_variant is not None
            else row.get("auto_apply_variant")
        )
        if auto_apply_variant is not None and auto_apply_variant not in preset_variants(
            preset
        ):
            raise CaptionJobError(
                f"Preset {row['preset']!r} does not produce variant {auto_apply_variant!r}"
            )
        folder = self.folder(row["folder"])
        batch_size = int(row.get("batch_size") or 0)
        parallel_requests = (
            data.parallel_requests
            if data is not None and data.parallel_requests is not None
            else int(row.get("parallel_requests") or 2)
        )
        tagger_spec = (
            _resolve_tagger_spec(self.tagger_root, settings.taggers[preset.onnx_tagger])
            if preset.onnx_tagger is not None
            else None
        )
        self.repo.prepare_for_resume(
            job,
            parallel_requests=parallel_requests,
            auto_apply_variant=auto_apply_variant,
        )
        self.active_job = job
        self.task = asyncio.create_task(
            self.run(
                job,
                folder,
                preset,
                registry,
                url,
                tagger_spec=tagger_spec,
                batch_size=batch_size,
                parallel_requests=parallel_requests,
                auto_apply_variant=auto_apply_variant,
            )
        )
        self._notify(job)
        return self.status(job)

    def status(self, job: str):
        return self.repo.get_status(job)

    def images(
        self,
        job: str,
        *,
        filter_mode: str = "all",
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        if filter_mode not in {"all", "latest", "failed"}:
            raise CaptionJobError("filter must be one of: all, latest, failed")
        return self.repo.list_job_images(
            job, filter_mode=filter_mode, limit=limit, offset=offset
        )

    def latest(self, folder: str):
        path = self.folder(folder).relative_to(self.root)
        return self.repo.get_latest_for_folder(str(path))

    def cancel(self, job: str) -> None:
        if self.active_job != job or self.task is None or self.task.done():
            raise CaptionJobError("Caption job is no longer running", 409)
        # Let the task enter its try/finally even if the cancel arrives immediately after start.
        asyncio.get_running_loop().call_soon(self.task.cancel)

    def finish(self, job: str, status: str, error: str | None = None) -> None:
        self.repo.finish_job(job, status, error)
        self._notify(job)

    @asynccontextmanager
    async def daemon(
        self, job: str, registry: Path | None, url: str
    ) -> AsyncGenerator[httpx.AsyncClient]:
        async with open_llama_session(
            url=url,
            registry=registry,
            runner=self.runner,
            log_path=self.state / f"{job}.log",
        ) as client:
            yield client

    @staticmethod
    def image_url(path: Path, max_side: int) -> str:
        return encode_image_data_url(path, max_side)

    async def generate(
        self, client: httpx.AsyncClient, stage: Stage, context: str, image: str | None
    ) -> str:
        return await generate_completion(
            client,
            model=stage.model,
            prompt=stage.prompt,
            context=context,
            image_data_url=image,
            max_tokens=stage.max_tokens,
            temperature=stage.temperature,
        )

    async def run(
        self,
        job: str,
        folder: Path,
        preset: Preset,
        registry: Path | None,
        url: str,
        *,
        tagger_spec: OnnxTaggerSpec | None = None,
        batch_size: int = 0,
        parallel_requests: int = 2,
        auto_apply_variant: Variant | None = None,
    ) -> None:
        preset_models = collect_preset_models(preset)
        tag_fn = (
            (lambda img_path: self.tagger_cache.tag_image(img_path, tagger_spec))
            if tagger_spec is not None
            else None
        )

        def _on_batch_complete(completed_names: list[str]) -> None:
            if auto_apply_variant is not None:
                publish_batch_captions(
                    repo=self.repo,
                    dataset_root=self.root,
                    job_id=job,
                    variant=auto_apply_variant,
                    names=completed_names,
                    stamp_fn=self.stamp,
                )

        try:
            if not preset_models:
                if tag_fn is None:
                    raise RuntimeError("ONNX tagger configuration is missing")
                await execute_caption_pipeline(
                    client=None,
                    repo=self.repo,
                    job_id=job,
                    folder=folder,
                    preset=preset,
                    generate_fn=self.generate,
                    encode_image_fn=self.image_url,
                    stamp_fn=self.stamp,
                    tag_image_fn=tag_fn,
                    batch_size=batch_size,
                    on_batch_complete=_on_batch_complete,
                    on_progress=lambda: self._notify(job),
                )
            else:
                async with self.daemon(job, registry, url) as client:
                    try:
                        profiles = await fetch_daemon_profiles(client)
                        if profiles is not None:
                            validate_preset_against_daemon_profiles(preset, profiles)
                        runtime = await fetch_daemon_runtime(client)
                        max_concurrent = runtime.max_loaded_models if runtime else 1
                        effective_parallel = (
                            max(1, parallel_requests) if runtime is not None else 1
                        )

                        async def _on_models_transition(
                            finished_models: list[str],
                        ) -> None:
                            if profiles is not None and self.unload_on_finish:
                                with contextlib.suppress(Exception):
                                    await unload_daemon_profiles(
                                        client, finished_models
                                    )

                        await execute_caption_pipeline(
                            client=client,
                            repo=self.repo,
                            job_id=job,
                            folder=folder,
                            preset=preset,
                            generate_fn=self.generate,
                            encode_image_fn=self.image_url,
                            stamp_fn=self.stamp,
                            max_concurrent_models=max_concurrent,
                            parallel_requests=effective_parallel,
                            tag_image_fn=tag_fn,
                            batch_size=batch_size,
                            on_batch_complete=_on_batch_complete,
                            on_models_transition=_on_models_transition,
                            on_progress=lambda: self._notify(job),
                        )
                    finally:
                        if registry is None and self.unload_on_finish:
                            with contextlib.suppress(Exception):
                                await asyncio.shield(
                                    unload_daemon_profiles(client, preset_models)
                                )
            if self.status(job)["generated"]:
                self.finish(job, "complete")
            else:
                self.finish(
                    job, "failed", "No captions were generated. See the image errors."
                )
        except asyncio.CancelledError:
            self.finish(job, "cancelled")
            raise
        except (OSError, RuntimeError, TypeError, TimeoutError, httpx.HTTPError) as exc:
            self.finish(job, "failed", str(exc) or type(exc).__name__)
        finally:
            if tagger_spec is not None and self.unload_on_finish:
                self.tagger_cache.unload_all()
            self.active_job = None

    async def process_image(
        self,
        client: httpx.AsyncClient,
        job: str,
        folder: Path,
        preset: Preset,
        kind: StageKind,
        stage: Stage,
        row: sqlite3.Row,
    ) -> None:
        await process_image_stage(
            client=client,
            repo=self.repo,
            job_id=job,
            folder=folder,
            preset=preset,
            kind=kind,
            stage=stage,
            row=row,
            generate_fn=self.generate,
            encode_image_fn=self.image_url,
            stamp_fn=self.stamp,
        )

    def apply(self, job: str, variant: Variant) -> dict[str, int]:
        return publish_job_captions(
            repo=self.repo,
            dataset_root=self.root,
            job_id=job,
            variant=variant,
            stamp_fn=self.stamp,
        )
