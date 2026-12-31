"""Non-blocking cached multi-GPU and host CPU telemetry enricher (split in P4.5)."""

from __future__ import annotations

import asyncio
import contextlib
import re
import time
from pathlib import Path
from typing import Any

GPU_PREFIX_RE = re.compile(r"^NVIDIA\s+(?:GeForce\s+)?", re.IGNORECASE)


class TelemetryCollector:
    """Non-blocking cached multi-GPU and host CPU telemetry enricher for /api/stats."""

    def __init__(self) -> None:
        self.gpu_cache: list[dict[str, Any]] = []
        self.last_gpu_time = 0.0
        self.gpu_lock = asyncio.Lock()
        self.prev_cpu_tick: tuple[int, int] | None = None
        self.cpu_cache: dict[str, int | None] = {"util": 0, "temp": None}
        self.last_cpu_time = 0.0
        self.active_cuda_device = 0

    async def get_gpus(self) -> list[dict[str, Any]]:
        now = time.monotonic()
        if now - self.last_gpu_time < 1.2 and self.gpu_cache:
            return self.gpu_cache
        async with self.gpu_lock:
            now = time.monotonic()
            if now - self.last_gpu_time < 1.2 and self.gpu_cache:
                return self.gpu_cache
            try:
                proc = await asyncio.create_subprocess_exec(
                    "nvidia-smi",
                    "--query-gpu=index,name,memory.total,memory.used,utilization.gpu,temperature.gpu,power.draw,power.limit",
                    "--format=csv,noheader,nounits",
                    stdout=asyncio.subprocess.PIPE,
                    stderr=asyncio.subprocess.DEVNULL,
                )
                stdout_bytes, _ = await asyncio.wait_for(
                    proc.communicate(), timeout=1.5
                )
                if proc.returncode == 0:
                    parsed: list[dict[str, Any]] = []
                    for line in (
                        stdout_bytes.decode("utf-8", errors="ignore")
                        .strip()
                        .splitlines()
                    ):
                        parts = [s.strip() for s in line.split(",")]
                        if len(parts) >= 6:
                            parsed.append(
                                {
                                    "index": int(parts[0] or 0),
                                    "name": GPU_PREFIX_RE.sub("", parts[1] or "GPU"),
                                    "vram": [
                                        int(float(parts[3] or 0)) * 1024 * 1024,
                                        int(float(parts[2] or 0)) * 1024 * 1024,
                                    ],
                                    "util": round(float(parts[4] or 0)),
                                    "temp": round(float(parts[5] or 0)),
                                    "power": round(float(parts[6] or 0))
                                    if len(parts) > 6 and parts[6] not in {"", "[N/A]"}
                                    else 0,
                                    "power_limit": round(float(parts[7] or 0))
                                    if len(parts) > 7 and parts[7] not in {"", "[N/A]"}
                                    else 0,
                                }
                            )
                    if parsed:
                        self.gpu_cache = parsed
                        self.last_gpu_time = time.monotonic()
            except (OSError, ValueError, TimeoutError):
                pass
            return self.gpu_cache

    def get_cpu(self) -> dict[str, int | None]:
        now = time.monotonic()
        if now - self.last_cpu_time < 1.2 and self.prev_cpu_tick is not None:
            return self.cpu_cache
        with contextlib.suppress(OSError, ValueError):
            first_line = Path("/proc/stat").read_text(encoding="utf-8").splitlines()[0]
            nums = [int(x) for x in first_line.split()[1:]]
            idle = (nums[3] if len(nums) > 3 else 0) + (nums[4] if len(nums) > 4 else 0)
            total = sum(nums)
            util = self.cpu_cache["util"] or 0
            if self.prev_cpu_tick is not None:
                prev_idle, prev_total = self.prev_cpu_tick
                delta_total = total - prev_total
                delta_idle = idle - prev_idle
                if delta_total > 0:
                    util = max(0, min(100, round(100 * (1 - delta_idle / delta_total))))
            self.prev_cpu_tick = (idle, total)

            temp: int | None = None
            hwmon_root = Path("/sys/class/hwmon")
            if hwmon_root.is_dir():
                for hwmon_dir in hwmon_root.iterdir():
                    name_file = hwmon_dir / "name"
                    if not name_file.is_file():
                        continue
                    chip = name_file.read_text(encoding="utf-8").strip()
                    if chip in {"k10temp", "coretemp"}:
                        for idx in range(1, 9):
                            t_input = hwmon_dir / f"temp{idx}_input"
                            t_label = hwmon_dir / f"temp{idx}_label"
                            if t_input.is_file():
                                label = (
                                    t_label.read_text(encoding="utf-8").strip()
                                    if t_label.is_file()
                                    else f"temp{idx}"
                                )
                                val = round(
                                    int(t_input.read_text(encoding="utf-8").strip())
                                    / 1000
                                )
                                if label in {"Tctl", "Package id 0"} or temp is None:
                                    temp = val
            self.cpu_cache = {"util": util, "temp": temp}
            self.last_cpu_time = now
        return self.cpu_cache
