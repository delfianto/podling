"""Unit tests for hardware probes, telemetry caching, and physical GPU selection."""

from __future__ import annotations

import asyncio
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

from podling.domains.telemetry.collector import (
    TelemetryCollector,
    extract_accepted_cuda_device,
)
from podling.integrations.hardware.linux_cpu import (
    read_hwmon_cpu_temp,
    read_proc_stat_ticks,
)
from podling.integrations.hardware.nvidia_smi import (
    parse_nvidia_smi_csv,
    probe_nvidia_gpus,
)


class HardwareAndTelemetryTests(unittest.IsolatedAsyncioTestCase):
    def test_parse_nvidia_smi_skips_malformed_lines_and_handles_missing_power(
        self,
    ) -> None:
        raw = (
            "bad-line\n"
            "1, NVIDIA GeForce RTX 4090, 24000, 4000, 55, 61, [N/A], 450\n"
            "3, bad, num, cols, here, now\n"
            "3, RTX A6000, 48000, 1000, 12, 48, 82.4, 300\n"
        )
        gpus = parse_nvidia_smi_csv(raw)
        self.assertEqual([g["index"] for g in gpus], [1, 3])
        self.assertEqual(gpus[0]["name"], "RTX 4090")
        self.assertEqual(gpus[0]["power"], 0)
        self.assertEqual(gpus[1]["power"], 82)

    async def test_probe_handles_missing_binary_and_timeout(self) -> None:
        with patch(
            "asyncio.create_subprocess_exec",
            new_callable=AsyncMock,
            side_effect=FileNotFoundError(),
        ):
            self.assertEqual(await probe_nvidia_gpus(), [])
        with patch(
            "asyncio.create_subprocess_exec",
            new_callable=AsyncMock,
            side_effect=TimeoutError(),
        ):
            self.assertEqual(await probe_nvidia_gpus(), [])

    async def test_physical_gpu_index_selection_and_no_gpu_fallback(self) -> None:
        gpus = [
            {
                "index": 1,
                "name": "GPU One",
                "vram": [0, 100],
                "util": 10,
                "temp": 40,
                "power": 50,
                "power_limit": 200,
            },
            {
                "index": 3,
                "name": "GPU Three",
                "vram": [0, 100],
                "util": 88,
                "temp": 71,
                "power": 250,
                "power_limit": 350,
            },
        ]

        async def gpu_probe() -> list[dict[str, object]]:
            return gpus

        collector = TelemetryCollector(
            gpu_probe=gpu_probe,
            cpu_ticks_probe=lambda: None,
            cpu_temp_probe=lambda: None,
        )
        collector.active_cuda_device = 3
        stats = collector.enrich_stats(
            {"device_name": "GPU"}, await collector.get_gpus(), collector.get_cpu()
        )
        self.assertEqual(stats["gpu_util"], 88)
        self.assertEqual(stats["device_name"], "GPU Three")

        empty = collector.enrich_stats(
            {"device_name": "GPU"}, [], {"util": 0, "temp": None}
        )
        self.assertNotIn("gpus", empty)
        self.assertEqual(empty["device_name"], "GPU")
        self.assertEqual(empty["cpu_util"], 0)

    def test_extract_accepted_cuda_device_rejects_errors_and_ok_false(self) -> None:
        req = json.dumps({"changes": {"cuda_device": "2"}}).encode("utf-8")
        self.assertEqual(extract_accepted_cuda_device(b"{}", req, "POST"), 2)
        self.assertIsNone(
            extract_accepted_cuda_device(b'{"error": "busy"}', req, "POST")
        )
        self.assertIsNone(extract_accepted_cuda_device(b'{"ok": false}', req, "POST"))
        self.assertIsNone(
            extract_accepted_cuda_device(b'{"cuda_device": -1}', b"", "GET")
        )

    def test_linux_cpu_probes_handle_missing_and_present_files(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.assertIsNone(read_proc_stat_ticks(root / "missing"))
            self.assertIsNone(read_hwmon_cpu_temp(root / "missing-hwmon"))

            stat_file = root / "stat"
            stat_file.write_text("cpu  100 0 100 800 0 0 0 0\n", encoding="utf-8")
            self.assertEqual(read_proc_stat_ticks(stat_file), (800, 1000))

            chip = root / "hwmon" / "hwmon0"
            chip.mkdir(parents=True)
            (chip / "name").write_text("k10temp\n", encoding="utf-8")
            (chip / "temp1_input").write_text("54321\n", encoding="utf-8")
            (chip / "temp1_label").write_text("Tctl\n", encoding="utf-8")
            self.assertEqual(read_hwmon_cpu_temp(root / "hwmon"), 54)

    async def test_single_flight_and_last_good_retention(self) -> None:
        calls = 0

        async def flaky_probe() -> list[dict[str, object]]:
            nonlocal calls
            calls += 1
            await asyncio.sleep(0)
            return [{"index": 0, "name": "GPU 0"}] if calls == 1 else []

        collector = TelemetryCollector(gpu_probe=flaky_probe, ttl_seconds=10.0)
        first, second = await asyncio.gather(collector.get_gpus(), collector.get_gpus())
        self.assertEqual(calls, 1)
        self.assertEqual(first, second)
        collector.last_gpu_time = -20.0
        self.assertEqual(await collector.get_gpus(), first)
        self.assertEqual(calls, 2)
