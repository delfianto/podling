"""Linux host CPU utilization and hwmon temperature probes."""

from __future__ import annotations

import contextlib
from pathlib import Path


def read_proc_stat_ticks(
    stat_path: Path = Path("/proc/stat"),
) -> tuple[int, int] | None:
    """Return (idle_ticks, total_ticks) from the aggregate cpu line, or None."""
    with contextlib.suppress(OSError, ValueError, IndexError):
        first_line = stat_path.read_text(encoding="utf-8").splitlines()[0]
        nums = [int(x) for x in first_line.split()[1:]]
        idle = (nums[3] if len(nums) > 3 else 0) + (nums[4] if len(nums) > 4 else 0)
        return idle, sum(nums)
    return None


def read_hwmon_cpu_temp(hwmon_root: Path = Path("/sys/class/hwmon")) -> int | None:
    """Read k10temp/coretemp CPU package temperature in Celsius, or None."""
    temp: int | None = None
    with contextlib.suppress(OSError, ValueError):
        if not hwmon_root.is_dir():
            return None
        for hwmon_dir in hwmon_root.iterdir():
            name_file = hwmon_dir / "name"
            if not name_file.is_file():
                continue
            chip = name_file.read_text(encoding="utf-8").strip()
            if chip not in {"k10temp", "coretemp"}:
                continue
            for idx in range(1, 9):
                t_input = hwmon_dir / f"temp{idx}_input"
                t_label = hwmon_dir / f"temp{idx}_label"
                if not t_input.is_file():
                    continue
                label = (
                    t_label.read_text(encoding="utf-8").strip()
                    if t_label.is_file()
                    else f"temp{idx}"
                )
                val = round(int(t_input.read_text(encoding="utf-8").strip()) / 1000)
                if label in {"Tctl", "Package id 0"} or temp is None:
                    temp = val
    return temp
