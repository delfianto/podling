"""Parallel SCRFD face-crop & resize batch preparation service with coalesced SSE events."""

from __future__ import annotations

import asyncio
import concurrent.futures
import math
import os
import queue
import shutil
import threading
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal

import numpy as np
from PIL import Image, ImageOps
from pydantic import BaseModel, ConfigDict, Field

from podling.domains.datasets.paths import (
    TRAINING_IMAGE_SUFFIXES,
    normalize_dataset_input,
    resolve_dataset_dir,
)

JobStatus = Literal["queued", "running", "complete", "cancelled", "error"]
DatasetItemStatus = Literal["pending", "running", "complete", "error", "cancelled"]

DEFAULT_DETECTOR_PATH = Path(
    "/srv/appdata/fizgig/.insightface/models/buffalo_l/det_10g.onnx"
)
SSE_COALESCE_SECONDS = 0.1


class PrepDomainError(ValueError):
    """Raised when a batch prep request is invalid or conflicts with active work."""


class StartPrepBatch(BaseModel):
    model_config = ConfigDict(extra="forbid")

    folders: list[str] = Field(min_length=1, max_length=64)
    target_mp: float = Field(default=1.0, ge=0.25, le=4.0)
    face_crops: bool = True
    min_face_px: int = Field(default=400, ge=128, le=2048)
    workers: int = Field(default=8, ge=1, le=32)
    move_originals: bool = True
    backup_originals: bool = True


@dataclass
class PrepDatasetStatus:
    folder: str
    status: DatasetItemStatus = "pending"
    total: int = 0
    done: int = 0
    crops: int = 0
    errors: int = 0
    rate_ips: float = 0.0
    elapsed_s: float = 0.0
    message: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "folder": self.folder,
            "status": self.status,
            "total": self.total,
            "done": self.done,
            "crops": self.crops,
            "errors": self.errors,
            "rate_ips": round(self.rate_ips, 1),
            "elapsed_s": round(self.elapsed_s, 1),
            "message": self.message,
        }


@dataclass
class PrepJobSnapshot:
    id: str
    status: JobStatus
    target_mp: float
    face_crops: bool
    workers: int
    total: int
    done: int
    crops: int
    errors: int
    current_folder: str
    current_file: str
    rate_ips: float
    eta_s: float | None
    started_at: float
    finished_at: float | None
    items: list[PrepDatasetStatus]
    error: str = ""

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "status": self.status,
            "target_mp": self.target_mp,
            "face_crops": self.face_crops,
            "workers": self.workers,
            "total": self.total,
            "done": self.done,
            "crops": self.crops,
            "errors": self.errors,
            "current_folder": self.current_folder,
            "current_file": self.current_file,
            "rate_ips": round(self.rate_ips, 1),
            "eta_s": round(self.eta_s, 1) if self.eta_s is not None else None,
            "started_at": self.started_at,
            "finished_at": self.finished_at,
            "items": [item.to_dict() for item in self.items],
            "error": self.error,
        }


def _resize_to_mp(im: Image.Image, target_mp: float) -> Image.Image:
    w, h = im.size
    cur = w * h
    target = target_mp * 1_000_000
    if cur <= target * 1.02:
        nw = max(16, (w // 16) * 16)
        nh = max(16, (h // 16) * 16)
        return (
            im if (nw, nh) == (w, h) else im.resize((nw, nh), Image.Resampling.LANCZOS)
        )
    ratio = math.sqrt(target / cur)
    nw = max(16, round(w * ratio / 16) * 16)
    nh = max(16, round(h * ratio / 16) * 16)
    return im.resize((nw, nh), Image.Resampling.LANCZOS)


def _scrfd_detect(
    sess: Any, img: Image.Image, det_size: int = 640, thresh: float = 0.5
) -> tuple[Any, float] | None:
    w, h = img.size
    if w <= 0 or h <= 0:
        return None
    im_ratio = h / w
    if im_ratio > 1.0:
        nh = det_size
        nw = max(1, int(nh / im_ratio))
    else:
        nw = det_size
        nh = max(1, int(nw * im_ratio))
    scale = nw / w
    resized = img.resize((nw, nh), Image.Resampling.BILINEAR)
    canvas = np.zeros((det_size, det_size, 3), dtype=np.float32)
    canvas[:nh, :nw, :] = np.asarray(resized, dtype=np.float32)
    blob = ((canvas - 127.5) / 128.0).transpose(2, 0, 1)[None, ...]
    outputs = sess.run(None, {"input.1": blob})
    boxes: list[Any] = []
    scores: list[Any] = []
    for idx, stride in enumerate((8, 16, 32)):
        s_scores = outputs[idx].reshape(-1)
        bbox_preds = outputs[idx + 3].reshape(-1, 4) * stride
        fm_h, fm_w = det_size // stride, det_size // stride
        grid_y, grid_x = np.mgrid[:fm_h, :fm_w]
        centers = np.stack((grid_x, grid_y), axis=-1).reshape(-1, 2) * stride
        centers = np.repeat(centers, 2, axis=0)
        pos = np.where(s_scores >= thresh)[0]
        if pos.size == 0:
            continue
        c = centers[pos]
        b = bbox_preds[pos]
        x1 = (c[:, 0] - b[:, 0]) / scale
        y1 = (c[:, 1] - b[:, 1]) / scale
        x2 = (c[:, 0] + b[:, 2]) / scale
        y2 = (c[:, 1] + b[:, 3]) / scale
        boxes.append(np.stack((x1, y1, x2, y2), axis=-1))
        scores.append(s_scores[pos])
    if not boxes:
        return None
    all_b = np.concatenate(boxes, axis=0)
    all_s = np.concatenate(scores, axis=0)
    best = int(np.argmax(all_s))
    return all_b[best], float(all_s[best])


@dataclass
class _ActiveJob:
    snapshot: PrepJobSnapshot
    cancel_event: threading.Event = field(default_factory=threading.Event)
    subscribers: set[asyncio.Queue[dict[str, Any]]] = field(default_factory=set)
    last_emit: float = 0.0
    lock: threading.Lock = field(default_factory=threading.Lock)


class BatchPrepJobs:
    """In-process batch image preparation runner with coalesced SSE updates."""

    def __init__(
        self,
        datasets_root: Path | None = None,
        detector_path: Path | None = None,
        originals_root: Path | None = None,
    ) -> None:
        self._datasets_root = datasets_root
        self._detector_path = detector_path
        self._originals_root = originals_root
        self._jobs: dict[str, _ActiveJob] = {}
        self._latest_id: str | None = None
        self._active_id: str | None = None
        self._lock = threading.Lock()
        self._loop: asyncio.AbstractEventLoop | None = None

    def _resolve_datasets_root(self) -> Path:
        if self._datasets_root is not None:
            return self._datasets_root
        return Path(os.environ.get("FIZGIG_DATASETS_ROOT", "/datasets"))

    def _resolve_detector_path(self) -> Path:
        if self._detector_path is not None:
            return self._detector_path
        env_path = os.environ.get("FIZGIG_PREP_DETECTOR_MODEL")
        if env_path:
            return Path(env_path)
        return DEFAULT_DETECTOR_PATH

    def _resolve_originals_root(self, datasets_root: Path) -> Path:
        if self._originals_root is not None:
            return self._originals_root
        env_path = os.environ.get("FIZGIG_ORIGINALS_ROOT")
        if env_path:
            return Path(env_path)
        return datasets_root.parent / "originals"

    def detector_available(self) -> bool:
        return self._resolve_detector_path().is_file()

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return None
        with job.lock:
            return job.snapshot.to_dict()

    def get_latest(self) -> dict[str, Any] | None:
        with self._lock:
            jid = self._latest_id
        return self.get_job(jid) if jid else None

    def subscribe(self, job_id: str) -> asyncio.Queue[dict[str, Any]] | None:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return None
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=64)
        with job.lock:
            job.subscribers.add(q)
            q.put_nowait(job.snapshot.to_dict())
        return q

    def unsubscribe(self, job_id: str, q: asyncio.Queue[dict[str, Any]]) -> None:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return
        with job.lock:
            job.subscribers.discard(q)

    def cancel(self, job_id: str) -> bool:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return False
        with job.lock:
            if job.snapshot.status in {"complete", "cancelled", "error"}:
                return False
            job.cancel_event.set()
            return True

    def _emit(self, job: _ActiveJob, *, force: bool = False) -> None:
        now = time.monotonic()
        with job.lock:
            if not force and (now - job.last_emit) < SSE_COALESCE_SECONDS:
                return
            job.last_emit = now
            payload = job.snapshot.to_dict()
            subs = list(job.subscribers)
        loop = self._loop
        if loop is None or loop.is_closed() or not subs:
            return

        def _push() -> None:
            for sub in subs:
                if sub.full():
                    try:
                        sub.get_nowait()
                    except asyncio.QueueEmpty:
                        pass
                try:
                    sub.put_nowait(payload)
                except asyncio.QueueFull:
                    pass

        loop.call_soon_threadsafe(_push)

    def start_batch(self, req: StartPrepBatch) -> dict[str, Any]:
        datasets_root = self._resolve_datasets_root()
        normalized: list[str] = []
        seen: set[str] = set()
        for raw in req.folders:
            rel = normalize_dataset_input(datasets_root, raw)
            # Validate directory exists before accepting job
            resolve_dataset_dir(datasets_root, rel)
            if rel not in seen:
                seen.add(rel)
                normalized.append(rel)

        with self._lock:
            if self._active_id is not None:
                active = self._jobs.get(self._active_id)
                if active is not None and active.snapshot.status in {
                    "queued",
                    "running",
                }:
                    raise PrepDomainError("A batch preparation job is already running")

            job_id = uuid.uuid4().hex
            items = [PrepDatasetStatus(folder=rel) for rel in normalized]
            snap = PrepJobSnapshot(
                id=job_id,
                status="running",
                target_mp=req.target_mp,
                face_crops=req.face_crops,
                workers=req.workers,
                total=0,
                done=0,
                crops=0,
                errors=0,
                current_folder=normalized[0] if normalized else "",
                current_file="",
                rate_ips=0.0,
                eta_s=None,
                started_at=time.time(),
                finished_at=None,
                items=items,
            )
            job = _ActiveJob(snapshot=snap)
            self._jobs[job_id] = job
            self._latest_id = job_id
            self._active_id = job_id
            try:
                self._loop = asyncio.get_running_loop()
            except RuntimeError:
                self._loop = None

        thread = threading.Thread(
            target=self._run_batch,
            args=(job, datasets_root, req),
            name=f"podling-prep-{job_id[:8]}",
            daemon=True,
        )
        thread.start()
        return snap.to_dict()

    def _run_batch(
        self, job: _ActiveJob, datasets_root: Path, req: StartPrepBatch
    ) -> None:
        pool: queue.Queue[Any] = queue.Queue()
        use_detector = False
        detector_path = self._resolve_detector_path()
        if req.face_crops and detector_path.is_file():
            try:
                import onnxruntime as ort  # type: ignore[import-untyped]

                opts = ort.SessionOptions()
                opts.intra_op_num_threads = 2
                opts.inter_op_num_threads = 1
                for _ in range(req.workers):
                    pool.put(
                        ort.InferenceSession(
                            str(detector_path),
                            sess_options=opts,
                            providers=["CPUExecutionProvider"],
                        )
                    )
                use_detector = True
            except (ImportError, OSError, RuntimeError, ValueError):
                use_detector = False

        originals_root = self._resolve_originals_root(datasets_root)
        # Pre-scan totals for accurate global progress bar & ETA
        dataset_sources: list[tuple[PrepDatasetStatus, Path, list[Path]]] = []
        global_total = 0
        for item in job.snapshot.items:
            ds_dir = datasets_root / item.folder
            sources = sorted(
                p
                for p in ds_dir.iterdir()
                if p.is_file()
                and not p.is_symlink()
                and p.suffix.lower() in TRAINING_IMAGE_SUFFIXES
                and not p.name.startswith("FaceCrop_")
            )
            item.total = len(sources)
            global_total += len(sources)
            dataset_sources.append((item, ds_dir, sources))

        with job.lock:
            job.snapshot.total = global_total
        self._emit(job, force=True)

        batch_start = time.monotonic()
        try:
            for item, ds_dir, sources in dataset_sources:
                if job.cancel_event.is_set():
                    with job.lock:
                        item.status = "cancelled"
                    continue

                with job.lock:
                    item.status = "running"
                    job.snapshot.current_folder = item.folder
                    job.snapshot.current_file = ""
                self._emit(job, force=True)

                if not sources:
                    with job.lock:
                        item.status = "complete"
                        item.message = "No source images"
                    self._emit(job, force=True)
                    continue

                orig_dir: Path | None = None
                if req.backup_originals:
                    orig_dir = (
                        originals_root / item.folder
                        if req.move_originals
                        else ds_dir / "originals"
                    )
                    orig_dir.mkdir(parents=True, exist_ok=True)

                # Avoid colliding with any existing FaceCrop_NNNN files
                fc_offset = 0
                for existing in ds_dir.iterdir():
                    if existing.is_file() and existing.name.startswith("FaceCrop_"):
                        tail = existing.stem.rsplit("_", 1)[-1]
                        if tail.isdigit():
                            fc_offset = max(fc_offset, int(tail))

                ds_start = time.monotonic()

                def process_one(
                    pair: tuple[int, Path],
                    _ds_dir: Path = ds_dir,
                    _orig_dir: Path | None = orig_dir,
                    _fc_offset: int = fc_offset,
                    _item: PrepDatasetStatus = item,
                ) -> tuple[bool, bool, str]:
                    idx, src = pair
                    if job.cancel_event.is_set():
                        return (False, False, src.name)
                    sess = pool.get() if use_detector else None
                    try:
                        with Image.open(src) as im:
                            im = ImageOps.exif_transpose(im).convert("RGB")
                            w, h = im.size
                            det = (
                                _scrfd_detect(sess, im)
                                if (use_detector and sess is not None)
                                else None
                            )
                            resized = _resize_to_mp(im, req.target_mp)
                            out_png = _ds_dir / f"{src.stem}.png"
                            tmp_png = _ds_dir / f".tmp_{src.stem}.png"
                            resized.save(tmp_png, format="PNG", compress_level=1)
                            if _orig_dir is not None:
                                orig_dst = _orig_dir / src.name
                                if not orig_dst.exists():
                                    shutil.move(str(src), str(orig_dst))
                                elif src != out_png:
                                    src.unlink(missing_ok=True)
                            tmp_png.replace(out_png)
                            if _orig_dir is None and src != out_png:
                                src.unlink(missing_ok=True)
                            cropped = False
                            if det is not None:
                                (x1, y1, x2, y2), _score = det
                                fw = float(x2 - x1)
                                fh = float(y2 - y1)
                                if fw >= req.min_face_px:
                                    cx = float(x1 + x2) / 2.0
                                    cy = float(y1 + y2) / 2.0
                                    side = max(fw, fh) * 1.9
                                    half = side / 2.0
                                    lx1 = max(0, int(cx - half))
                                    ly1 = max(0, int(cy - half * 1.05))
                                    lx2 = min(w, int(cx + half))
                                    ly2 = min(h, int(cy + half * 0.95))
                                    if (
                                        lx2 - lx1 >= req.min_face_px
                                        and ly2 - ly1 >= req.min_face_px
                                    ):
                                        fc = _resize_to_mp(
                                            im.crop((lx1, ly1, lx2, ly2)), req.target_mp
                                        )
                                        fc.save(
                                            _ds_dir
                                            / f"FaceCrop_{_fc_offset + idx:04d}.png",
                                            format="PNG",
                                            compress_level=1,
                                        )
                                        cropped = True
                        return (True, cropped, src.name)
                    except (OSError, RuntimeError, ValueError):
                        return (False, False, src.name)
                    finally:
                        if use_detector and sess is not None:
                            pool.put(sess)

                with concurrent.futures.ThreadPoolExecutor(
                    max_workers=req.workers
                ) as ex:
                    for ok, cropped, fname in ex.map(
                        process_one, enumerate(sources, 1)
                    ):
                        if job.cancel_event.is_set():
                            break
                        elapsed_batch = max(0.001, time.monotonic() - batch_start)
                        elapsed_ds = max(0.001, time.monotonic() - ds_start)
                        with job.lock:
                            item.done += 1
                            job.snapshot.done += 1
                            if ok:
                                if cropped:
                                    item.crops += 1
                                    job.snapshot.crops += 1
                            else:
                                item.errors += 1
                                job.snapshot.errors += 1
                            item.elapsed_s = elapsed_ds
                            item.rate_ips = item.done / elapsed_ds
                            job.snapshot.current_file = fname
                            job.snapshot.rate_ips = job.snapshot.done / elapsed_batch
                            remaining = max(0, job.snapshot.total - job.snapshot.done)
                            job.snapshot.eta_s = (
                                remaining / job.snapshot.rate_ips
                                if job.snapshot.rate_ips > 0
                                else None
                            )
                        self._emit(job, force=False)

                with job.lock:
                    if job.cancel_event.is_set():
                        item.status = "cancelled"
                    elif item.errors == item.total and item.total > 0:
                        item.status = "error"
                        item.message = "All images failed"
                    else:
                        item.status = "complete"
                self._emit(job, force=True)

            with job.lock:
                job.snapshot.status = (
                    "cancelled" if job.cancel_event.is_set() else "complete"
                )
                job.snapshot.current_file = ""
                job.snapshot.eta_s = 0.0 if job.snapshot.status == "complete" else None
                job.snapshot.finished_at = time.time()
            self._emit(job, force=True)
        except (OSError, RuntimeError, ValueError) as exc:
            with job.lock:
                job.snapshot.status = "error"
                job.snapshot.error = str(exc)
                job.snapshot.finished_at = time.time()
            self._emit(job, force=True)
        finally:
            with self._lock:
                if self._active_id == job.snapshot.id:
                    self._active_id = None
