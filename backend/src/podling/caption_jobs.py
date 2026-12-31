"""Dataset caption jobs, backed by an on-demand llama.rs daemon."""

import asyncio
import base64
import contextlib
import io
import json
import os
import sqlite3
import tempfile
from collections import Counter
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import uuid4

import httpx2 as httpx
from PIL import Image, ImageOps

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

IMAGE_SUFFIXES = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"}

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
        path = Path(name)
        if path.is_absolute():
            # Fizgig's API uses container-visible paths even when the dev gateway runs on the host.
            if path.is_relative_to("/datasets"):
                path = path.relative_to("/datasets")
            elif path.is_relative_to(self.root):
                path = path.relative_to(self.root)
            else:
                raise CaptionJobError("Select a folder inside the dataset root")
        folder = (self.root / path).resolve()
        if (
            folder == self.root
            or not folder.is_relative_to(self.root)
            or not folder.is_dir()
        ):
            raise CaptionJobError("Select a folder inside the dataset root")
        return folder

    @staticmethod
    def stamp(path: Path) -> str:
        stat = path.stat()
        return f"{stat.st_dev}:{stat.st_ino}:{stat.st_size}:{stat.st_mtime_ns}:{stat.st_ctime_ns}"

    def start(self, data: StartJob):
        if self.task and not self.task.done():
            raise CaptionJobError("A caption job is already running", 409)
        settings, registry, url = self.settings()
        preset = settings.presets.get(data.preset)
        if preset is None:
            raise CaptionJobError("Unknown caption preset")
        folder = self.folder(data.folder)
        images = sorted(
            path
            for path in folder.iterdir()
            if not path.name.startswith(".")
            and path.suffix.lower() in IMAGE_SUFFIXES
            and not path.is_symlink()
            and path.is_file()
        )
        stems = Counter(path.stem.casefold() for path in images)
        eligible = [
            path
            for path in images
            if stems[path.stem.casefold()] == 1
            and not os.path.lexists(path.with_suffix(".txt"))
        ]
        if data.limit:
            eligible = eligible[: data.limit]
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
        async with httpx.AsyncClient(
            base_url=url, timeout=httpx.Timeout(180, connect=3), trust_env=False
        ) as client:
            if registry is None:
                try:
                    response = await client.get("/health")
                    response.raise_for_status()
                except (httpx.ConnectError, httpx.HTTPStatusError) as exc:
                    raise RuntimeError("Caption service is unavailable") from exc
                yield client
                return

            # The registry is private to Fizgig. Never attach to an existing listener.
            try:
                await client.get("/health")
            except httpx.ConnectError:
                pass
            else:
                raise RuntimeError(
                    "The configured caption daemon port is already in use"
                )
            with (self.state / f"{job}.log").open("wb") as log:
                process = await asyncio.create_subprocess_exec(
                    self.runner,
                    "daemon",
                    "--config",
                    str(registry),
                    stdout=log,
                    stderr=asyncio.subprocess.STDOUT,
                )
                try:
                    async with asyncio.timeout(15):
                        while True:
                            if process.returncode is not None:
                                raise RuntimeError(
                                    "llama daemon exited during startup. Check the job log."
                                )
                            try:
                                response = await client.get("/health")
                                if response.is_success:
                                    # A conflicting listener can answer before our child reports bind failure.
                                    await asyncio.sleep(0.2)
                                    if process.returncode is None:
                                        break
                            except httpx.ConnectError:
                                pass
                            await asyncio.sleep(0.1)
                    yield client
                finally:
                    with contextlib.suppress(ProcessLookupError):
                        process.terminate()
                    try:
                        await asyncio.wait_for(process.wait(), timeout=15)
                    except TimeoutError:
                        with contextlib.suppress(ProcessLookupError):
                            process.kill()
                        await process.wait()

    @staticmethod
    def image_url(path: Path, max_side: int) -> str:
        with Image.open(path) as source, io.BytesIO() as output:
            image = ImageOps.exif_transpose(source).convert("RGB")
            image.thumbnail((max_side, max_side))
            image.save(output, "JPEG", quality=90)
            return "data:image/jpeg;base64," + base64.b64encode(
                output.getvalue()
            ).decode("ascii")

    async def generate(
        self, client: httpx.AsyncClient, stage: Stage, context: str, image: str | None
    ):
        content: list[dict[str, str | dict[str, str]]] = [
            {"type": "text", "text": stage.prompt + context}
        ]
        if image:
            content.append({"type": "image_url", "image_url": {"url": image}})
        response = await client.post(
            "/v1/chat/completions",
            json={
                "model": stage.model,
                "messages": [{"role": "user", "content": content}],
                "stream": False,
                "max_tokens": stage.max_tokens,
                "temperature": stage.temperature,
            },
        )
        response.raise_for_status()
        data = response.json()
        choices = data.get("choices") if isinstance(data, dict) else None
        choice = choices[0] if isinstance(choices, list) and choices else None
        if not isinstance(choice, dict) or not isinstance(choice.get("message"), dict):
            raise TypeError("Model returned an invalid completion")
        text = choice["message"].get("content")
        if (
            choice.get("finish_reason") != "stop"
            or not isinstance(text, str)
            or not text.strip()
        ):
            raise ValueError("Model returned an empty or unfinished caption")
        return text.strip()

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
        stems = Counter(
            path.stem.casefold()
            for path in folder.iterdir()
            if path.suffix.lower() in IMAGE_SUFFIXES
            and not path.name.startswith(".")
            and not path.is_symlink()
            and path.is_file()
        )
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
