"""Video probing and lossless PNG frame extraction via ffprobe and ffmpeg."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Literal

from PIL import Image, ImageStat

from dataset_core.models import VideoExtractResult, VideoInfo
from dataset_core.paths import (
    DatasetPrepError,
    ensure_output_dir,
    require_existing_file,
    sanitize_stem,
    unique_dest_path,
)


def _require_binary(name: str) -> str:
    found = shutil.which(name)
    if not found:
        raise DatasetPrepError(f"Required binary not found on PATH: {name}")
    return found


def _parse_fps(raw: str | None) -> float:
    if not raw:
        return 0.0
    if "/" in raw:
        num_s, den_s = raw.split("/", 1)
        try:
            num = float(num_s)
            den = float(den_s)
        except ValueError:
            return 0.0
        return round(num / den, 4) if den > 0 else 0.0
    try:
        return round(float(raw), 4)
    except ValueError:
        return 0.0


def probe_video(video_path: str | Path) -> VideoInfo:
    """Read basic video stream metadata with ffprobe."""
    target = require_existing_file(video_path, label="video")
    ffprobe = _require_binary("ffprobe")
    proc = subprocess.run(
        [
            ffprobe,
            "-v",
            "error",
            "-select_streams",
            "v:0",
            "-show_entries",
            "stream=width,height,avg_frame_rate,nb_frames:format=duration",
            "-of",
            "json",
            str(target),
        ],
        capture_output=True,
        text=True,
        check=False,
        timeout=30,
    )
    if proc.returncode != 0:
        raise DatasetPrepError(
            f"ffprobe failed for {target.name}: {proc.stderr.strip() or proc.returncode}"
        )
    data = json.loads(proc.stdout or "{}")
    streams = data.get("streams") or []
    if not streams:
        raise DatasetPrepError(f"No video stream found in {target.name}")
    stream = streams[0]
    fmt = data.get("format") or {}
    raw_frames = stream.get("nb_frames")
    frame_count = (
        int(raw_frames)
        if isinstance(raw_frames, str) and raw_frames.isdigit()
        else (raw_frames if isinstance(raw_frames, int) else None)
    )
    try:
        duration = float(fmt.get("duration") or 0.0)
    except (TypeError, ValueError):
        duration = 0.0
    return VideoInfo(
        path=str(target),
        width=int(stream.get("width") or 0),
        height=int(stream.get("height") or 0),
        fps=_parse_fps(stream.get("avg_frame_rate")),
        duration_seconds=round(duration, 3),
        frame_count=frame_count,
    )


def _is_black_frame(frame_path: Path, threshold: float) -> bool:
    with Image.open(frame_path) as image:
        gray = image.convert("L")
        stat = ImageStat.Stat(gray)
        mean = stat.mean[0]
        stddev = stat.stddev[0]
        return mean <= threshold and stddev <= 12.0


def extract_video_frames(
    video_path: str | Path,
    output_dir: str | Path,
    *,
    dry_run: bool = True,
    mode: Literal["interval", "scene"] = "interval",
    interval_seconds: float = 1.0,
    scene_threshold: float = 0.35,
    max_frames: int = 200,
    skip_black_frames: bool = True,
    black_luma_threshold: float = 16.0,
    prefix: str | None = None,
) -> VideoExtractResult:
    """Extract lossless PNG frames from a video using ffmpeg (dry-run by default)."""
    if mode == "interval" and interval_seconds <= 0:
        raise DatasetPrepError("interval_seconds must be positive")
    if mode == "scene" and not (0.0 < scene_threshold < 1.0):
        raise DatasetPrepError("scene_threshold must be between 0 and 1")
    if max_frames <= 0 or max_frames > 5000:
        raise DatasetPrepError("max_frames must be between 1 and 5000")

    video = require_existing_file(video_path, label="video")
    out_dir = ensure_output_dir(output_dir, create=not dry_run)
    info = probe_video(video)
    stem_prefix = sanitize_stem(prefix or video.stem)

    if dry_run:
        estimated = (
            min(max_frames, max(1, int(info.duration_seconds / interval_seconds)))
            if mode == "interval" and info.duration_seconds > 0
            else max_frames
        )
        return VideoExtractResult(
            dry_run=True,
            video=str(video),
            output_dir=str(out_dir),
            mode=mode,
            info=info,
            extracted=0,
            skipped_black=0,
            files=[],
            warnings=[
                f"Dry run: would extract up to {estimated} PNG frames with prefix '{stem_prefix}_f'"
            ],
        )

    ffmpeg = _require_binary("ffmpeg")
    if mode == "interval":
        vf = f"fps=1/{interval_seconds:g}"
    else:
        vf = f"select='gt(scene,{scene_threshold:g})'"

    saved: list[str] = []
    skipped_black = 0
    reserved: set[Path] = set()

    with tempfile.TemporaryDirectory(prefix="podling_video_") as tmp:
        stage_dir = Path(tmp)
        cmd = [
            ffmpeg,
            "-nostdin",
            "-hide_banner",
            "-loglevel",
            "error",
            "-i",
            str(video),
            "-vf",
            vf,
        ]
        if mode == "scene":
            cmd.extend(["-vsync", "vfr"])
        cmd.extend(
            [
                "-frames:v",
                str(max_frames),
                str(stage_dir / "frame_%05d.png"),
            ]
        )
        proc = subprocess.run(
            cmd,
            capture_output=True,
            text=True,
            check=False,
            timeout=600,
        )
        if proc.returncode != 0:
            raise DatasetPrepError(
                f"ffmpeg failed for {video.name}: {proc.stderr.strip() or proc.returncode}"
            )

        staged_frames = sorted(stage_dir.glob("frame_*.png"))
        for idx, frame in enumerate(staged_frames, start=1):
            if skip_black_frames and _is_black_frame(frame, black_luma_threshold):
                skipped_black += 1
                continue
            dest = unique_dest_path(out_dir, f"{stem_prefix}_f{idx:04d}.png", reserved)
            # Atomic move across filesystems via temp copy + link when needed.
            if frame.stat().st_dev == out_dir.stat().st_dev:
                os.chmod(frame, 0o644)
                os.replace(frame, dest)
            else:
                fd, tmp_name = tempfile.mkstemp(
                    prefix=f".{dest.stem}.", suffix=".png", dir=out_dir
                )
                os.close(fd)
                tmp_path = Path(tmp_name)
                try:
                    shutil.copy2(frame, tmp_path)
                    os.chmod(tmp_path, 0o644)
                    os.link(tmp_path, dest)
                finally:
                    if tmp_path.exists():
                        tmp_path.unlink()
            saved.append(str(dest))

    return VideoExtractResult(
        dry_run=False,
        video=str(video),
        output_dir=str(out_dir),
        mode=mode,
        info=info,
        extracted=len(saved),
        skipped_black=skipped_black,
        files=saved,
    )
