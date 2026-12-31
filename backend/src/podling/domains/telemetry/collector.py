"""Single-flight cached telemetry collection and active GPU selection."""

from __future__ import annotations

import asyncio
import contextlib
import json
import time
from collections.abc import Awaitable, Callable
from typing import Any

from podling.integrations.hardware.linux_cpu import (
    read_hwmon_cpu_temp,
    read_proc_stat_ticks,
)
from podling.integrations.hardware.nvidia_smi import probe_nvidia_gpus

GpuProbe = Callable[[], Awaitable[list[dict[str, Any]]]]
CpuTicksProbe = Callable[[], tuple[int, int] | None]
CpuTempProbe = Callable[[], int | None]


def extract_accepted_cuda_device(
    content_bytes: bytes,
    request_body: bytes,
    method: str,
) -> int | None:
    """Return non-negative cuda_device only when a /api/prefs response is accepted."""
    with contextlib.suppress(ValueError, TypeError, KeyError):
        prefs_data = json.loads(content_bytes)
        if (
            not isinstance(prefs_data, dict)
            or prefs_data.get("error")
            or prefs_data.get("ok") is False
        ):
            return None
        if method == "POST" and request_body and "cuda_device" not in prefs_data:
            prefs_data = json.loads(request_body)["changes"]
        saved_cuda = int(prefs_data["cuda_device"])
        if saved_cuda >= 0:
            return saved_cuda
    return None


class TelemetryCollector:
    """Non-blocking cached multi-GPU and host CPU telemetry enricher for /api/stats."""

    def __init__(
        self,
        *,
        gpu_probe: GpuProbe = probe_nvidia_gpus,
        cpu_ticks_probe: CpuTicksProbe = read_proc_stat_ticks,
        cpu_temp_probe: CpuTempProbe = read_hwmon_cpu_temp,
        ttl_seconds: float = 1.2,
    ) -> None:
        self._gpu_probe = gpu_probe
        self._cpu_ticks_probe = cpu_ticks_probe
        self._cpu_temp_probe = cpu_temp_probe
        self._ttl_seconds = ttl_seconds
        self.gpu_cache: list[dict[str, Any]] = []
        self.last_gpu_time = 0.0
        self.gpu_lock = asyncio.Lock()
        self.prev_cpu_tick: tuple[int, int] | None = None
        self.cpu_cache: dict[str, int | None] = {"util": 0, "temp": None}
        self.last_cpu_time = 0.0
        self.active_cuda_device = 0

    async def get_gpus(self) -> list[dict[str, Any]]:
        now = time.monotonic()
        if now - self.last_gpu_time < self._ttl_seconds and self.gpu_cache:
            return self.gpu_cache
        async with self.gpu_lock:
            now = time.monotonic()
            if now - self.last_gpu_time < self._ttl_seconds and self.gpu_cache:
                return self.gpu_cache
            parsed = await self._gpu_probe()
            if parsed:
                self.gpu_cache = parsed
                self.last_gpu_time = time.monotonic()
            return self.gpu_cache

    def get_cpu(self) -> dict[str, int | None]:
        now = time.monotonic()
        if (
            now - self.last_cpu_time < self._ttl_seconds
            and self.prev_cpu_tick is not None
        ):
            return self.cpu_cache
        ticks = self._cpu_ticks_probe()
        if ticks is not None:
            idle, total = ticks
            util = self.cpu_cache["util"] or 0
            if self.prev_cpu_tick is not None:
                prev_idle, prev_total = self.prev_cpu_tick
                delta_total = total - prev_total
                delta_idle = idle - prev_idle
                if delta_total > 0:
                    util = max(0, min(100, round(100 * (1 - delta_idle / delta_total))))
            self.prev_cpu_tick = (idle, total)
            self.cpu_cache = {"util": util, "temp": self._cpu_temp_probe()}
            self.last_cpu_time = now
        return self.cpu_cache

    def select_active_gpu(self, gpus: list[dict[str, Any]]) -> dict[str, Any] | None:
        if not gpus:
            return None
        return next(
            (g for g in gpus if g["index"] == self.active_cuda_device),
            gpus[0],
        )

    def enrich_stats(
        self,
        stats_data: dict[str, Any],
        gpus: list[dict[str, Any]],
        cpu: dict[str, int | None],
    ) -> dict[str, Any]:
        selected = self.select_active_gpu(gpus)
        if gpus and selected is not None:
            stats_data["gpus"] = gpus
            stats_data["gpu_util"] = selected["util"]
            stats_data["gpu_temp"] = selected["temp"]
            if (
                not stats_data.get("device_name")
                or stats_data.get("device_name") == "GPU"
            ):
                stats_data["device_name"] = selected["name"]
        stats_data["cpu"] = cpu
        stats_data["cpu_util"] = cpu["util"]
        stats_data["cpu_temp"] = cpu["temp"]
        return stats_data
