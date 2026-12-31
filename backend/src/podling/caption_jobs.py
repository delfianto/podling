"""Dataset caption jobs, backed by an on-demand llama.rs daemon."""

import asyncio
import contextlib
import json
import os
import sqlite3
import tempfile
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import uuid4

import httpx2 as httpx

from podling.domains.captioning.images import (
    IMAGE_SUFFIXES,
    count_unique_image_stems,
    encode_image_data_url,
    resolve_dataset_folder,
    select_eligible_images,
    source_stamp,
)
from podling.domains.captioning.models import (
    ApplyJob,
    CaptionJobError,
    Preset,
    Settings,
    Stage,
    StartJob,
    StrictModel,
    Variant,
    format_preset_options,
    load_caption_settings,
)
from podling.domains.captioning.repository import CaptionRepository
from podling.integrations.llama.client import generate_completion
from podling.integrations.llama.daemon import open_llama_session

__all__ = [
    "IMAGE_SUFFIXES",
    "ApplyJob",
    "CaptionJobError",
    "CaptionJobs",
    "Preset",
    "Settings",
    "Stage",
    "StartJob",
    "StrictModel",
    "Variant",
]


class CaptionJobs:
    def __init__(
        self,
        config: Path,
        dataset_root: Path,
        state: Path,
        runner: str = "llama",
        caption_url: str | None = None,
    ):
        self.config = config
        self.root = dataset_root.resolve()
        self.state = state
        self.repo = CaptionRepository(state)
        self.runner = runner
        self.caption_url = caption_url.rstrip("/") if caption_url else None
        self.task: asyncio.Task[None] | None = None
        self.active_job: str | None = None

    @contextlib.contextmanager
    def database(self):
        with self.repo.connect() as database:
            yield database

    def recover(self):
        self.repo.recover_interrupted()

    async def close(self):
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
        folder = self.folder(data.folder)
        eligible = select_eligible_images(folder, data.limit)
        if not eligible:
            raise CaptionJobError(
                "No uncaptioned images with unique sidecar names were found"
            )
        job = uuid4().hex
        self.repo.create_job(
            job,
            str(folder.relative_to(self.root)),
            data.preset,
            data.trigger.strip(),
            [(path.name, self.stamp(path)) for path in eligible],
        )
        self.active_job = job
        self.task = asyncio.create_task(self.run(job, folder, preset, registry, url))
        return self.status(job)

    def status(self, job: str):
        return self.repo.get_status(job)

    def latest(self, folder: str):
        path = self.folder(folder).relative_to(self.root)
        return self.repo.get_latest_for_folder(str(path))

    def cancel(self, job: str):
        if self.active_job != job or self.task is None or self.task.done():
            raise CaptionJobError("Caption job is no longer running", 409)
        # Let the task enter its try/finally even if the cancel arrives immediately after start.
        asyncio.get_running_loop().call_soon(self.task.cancel)

    def finish(self, job: str, status: str, error: str | None = None):
        self.repo.finish_job(job, status, error)

    @asynccontextmanager
    async def daemon(self, job: str, registry: Path | None, url: str):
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
    ):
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
        self, job: str, folder: Path, preset: Preset, registry: Path | None, url: str
    ):
        stages = [
            *(
                (f"Witness {number}", "witness", stage)
                for number, stage in enumerate(preset.witnesses, 1)
            ),
            ("Combine observations", "distill", preset.distill),
            ("Check against the image", "validate", preset.validate_image),
            ("Format captions", "format", preset.format_caption),
        ]
        try:
            async with self.daemon(job, registry, url) as client:
                for label, kind, stage in stages:
                    if stage is None:
                        continue
                    rows = self.repo.set_stage_and_list_pending(job, label)
                    for image in rows:
                        await self.process_image(
                            client, job, folder, preset, kind, stage, image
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
        except (OSError, RuntimeError, TimeoutError, httpx.HTTPError) as exc:
            self.finish(job, "failed", str(exc) or type(exc).__name__)
        finally:
            self.active_job = None

    async def process_image(
        self,
        client: httpx.AsyncClient,
        job: str,
        folder: Path,
        preset: Preset,
        kind: str,
        stage: Stage,
        row: sqlite3.Row,
    ):
        name = row["name"]
        try:
            path = folder / name
            if path.is_symlink() or self.stamp(path) != row["stamp"]:
                raise ValueError("Source image changed during captioning")
            evidence = json.loads(row["evidence"])
            image = None
            context = ""
            if kind in {"witness", "validate"}:
                image = await asyncio.to_thread(
                    self.image_url, path, preset.max_image_side
                )
            if kind != "witness":
                details = {"observations": evidence}
                if kind == "validate" and row["draft"]:
                    details["draft"] = row["draft"]
                if kind == "format":
                    details = {"caption": row["long"]}
                context = "\n\n" + json.dumps(details, ensure_ascii=False)
            result = await self.generate(client, stage, context, image)
            if kind == "witness":
                evidence.append(result)
                self.repo.record_witness(job, name, evidence)
            elif kind == "distill":
                self.repo.record_distill(job, name, result)
            elif kind == "validate":
                self.repo.record_validated(job, name, result)
            else:
                variants = json.loads(result)
                short, taggy = variants["short"], variants["taggy"]
                if not all(
                    isinstance(value, str) and value.strip() for value in (short, taggy)
                ):
                    raise ValueError(
                        "Formatter must return nonempty short and taggy strings"
                    )
                self.repo.record_formatted(job, name, short.strip(), taggy.strip())
        except (
            OSError,
            ValueError,
            KeyError,
            TypeError,
            IndexError,
            httpx.HTTPError,
        ) as exc:
            self.repo.record_image_error(job, name, str(exc))

    def apply(self, job: str, variant: Variant):
        status = self.status(job)
        if status["status"] != "complete":
            raise CaptionJobError("Wait for caption generation to complete", 409)
        folder = self.folder(status["folder"])
        stems = count_unique_image_stems(folder)
        rows = self.repo.list_succeeded_images(job)
        written, skipped = 0, 0
        for row in rows:
            path = folder / row["name"]
            caption = row[variant]
            try:
                if (
                    not caption
                    or stems[path.stem.casefold()] != 1
                    or path.is_symlink()
                    or self.stamp(path) != row["stamp"]
                ):
                    skipped += 1
                    continue
                trigger = status["trigger"]
                if (
                    trigger
                    and caption != trigger
                    and not caption.startswith(f"{trigger},")
                ):
                    caption = f"{trigger}, {caption}"
                with tempfile.NamedTemporaryFile(
                    mode="w", encoding="utf-8", dir=folder
                ) as output:
                    output.write(caption + "\n")
                    output.flush()
                    # A hard link publishes a complete file and never replaces existing edits.
                    os.link(output.name, path.with_suffix(".txt"))
                written += 1
            except (FileExistsError, FileNotFoundError):
                skipped += 1
        return {"written": written, "skipped": skipped}
