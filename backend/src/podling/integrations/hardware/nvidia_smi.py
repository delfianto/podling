"""NVIDIA GPU probe via nvidia-smi subprocess."""

from __future__ import annotations

import asyncio
import re
from typing import Any

GPU_PREFIX_RE = re.compile(r"^NVIDIA\s+(?:GeForce\s+)?", re.IGNORECASE)


def parse_nvidia_smi_csv(raw: str) -> list[dict[str, Any]]:
    """Parse csv,noheader,nounits nvidia-smi output while ignoring malformed rows."""
    parsed: list[dict[str, Any]] = []
    for line in raw.strip().splitlines():
        parts = [segment.strip() for segment in line.split(",")]
        if len(parts) < 6:
            continue
        try:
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
        except ValueError:
            continue
    return parsed


async def probe_nvidia_gpus(timeout: float = 1.5) -> list[dict[str, Any]]:
    """Run nvidia-smi with a bounded timeout; return [] on missing tool or error."""
    try:
        proc = await asyncio.create_subprocess_exec(
            "nvidia-smi",
            "--query-gpu=index,name,memory.total,memory.used,utilization.gpu,temperature.gpu,power.draw,power.limit",
            "--format=csv,noheader,nounits",
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
        )
        stdout_bytes, _ = await asyncio.wait_for(proc.communicate(), timeout=timeout)
        if proc.returncode != 0:
            return []
        return parse_nvidia_smi_csv(stdout_bytes.decode("utf-8", errors="ignore"))
    except (OSError, ValueError, TimeoutError):
        return []
