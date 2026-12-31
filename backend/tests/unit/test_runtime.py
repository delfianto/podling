"""Process lifecycle and offline settings without installing hooks or launching workers."""

import asyncio
import importlib
import os
import pkgutil
import signal
import subprocess
import unittest
from unittest.mock import AsyncMock, Mock, call, patch

import fizgig_local
import fizgig_mcp
import podling
from fizgig_local import offline
from fizgig_mcp import supervise
from fizgig_mcp.webui import TelemetryCollector


class RuntimeTests(unittest.TestCase):
    def test_sibling_failure_terminates_both_groups_and_reaps_stuck_worker(self):
        gateway = Mock(pid=41)
        gateway.poll.return_value = 1
        server = Mock(pid=42)
        server.wait.side_effect = [subprocess.TimeoutExpired("server", 25), 0]
        with (
            patch("signal.signal"),
            patch("subprocess.Popen", side_effect=[gateway, server]) as spawn,
            patch("os.killpg") as kill,
        ):
            self.assertEqual(supervise.main(), 1)
        self.assertTrue(
            all(c.kwargs["start_new_session"] for c in spawn.call_args_list)
        )
        self.assertEqual(
            kill.call_args_list,
            [
                call(41, signal.SIGTERM),
                call(42, signal.SIGTERM),
                call(42, signal.SIGKILL),
            ],
        )
        gateway.wait.assert_called_once()
        self.assertEqual(server.wait.call_count, 2)

    def test_failed_second_start_still_reaps_first_child(self):
        gateway = Mock(pid=41)
        with (
            patch("signal.signal"),
            patch("subprocess.Popen", side_effect=[gateway, OSError("missing")]),
            patch("os.killpg") as kill,
            self.assertRaises(OSError),
        ):
            supervise.main()
        kill.assert_called_once_with(41, signal.SIGTERM)
        gateway.wait.assert_called_once()

    def test_offline_policy_sets_library_flags_and_respects_opt_out(self):
        with (
            patch.dict(os.environ, {"FIZGIG_OFFLINE": "0"}, clear=True),
            patch("sys.addaudithook") as hook,
        ):
            offline.install()
            hook.assert_not_called()
            self.assertNotIn("HF_HUB_OFFLINE", os.environ)
            del os.environ["FIZGIG_OFFLINE"]
            offline.install()
            hook.assert_called_once_with(offline.audit)
            for key in (
                "HF_HUB_OFFLINE",
                "TRANSFORMERS_OFFLINE",
                "HF_DATASETS_OFFLINE",
                "HF_HUB_DISABLE_TELEMETRY",
            ):
                self.assertEqual(os.environ[key], "1")

    def test_importing_packages_has_no_process_hook_or_hardware_side_effects(
        self,
    ) -> None:
        modules = []
        for pkg in (podling, fizgig_mcp, fizgig_local):
            for info in pkgutil.walk_packages(pkg.__path__, prefix=f"{pkg.__name__}."):
                if info.name.endswith(".__main__"):
                    continue
                modules.append(info.name)
        with (
            patch("subprocess.Popen", side_effect=AssertionError("Popen on import")),
            patch(
                "asyncio.create_subprocess_exec",
                side_effect=AssertionError("hardware probe on import"),
            ),
            patch(
                "sys.addaudithook",
                side_effect=AssertionError("audit hook on import"),
            ),
        ):
            for name in modules:
                importlib.reload(importlib.import_module(name))


class TelemetryTests(unittest.IsolatedAsyncioTestCase):
    async def test_concurrent_pollers_share_probe_and_keep_last_good_sample_on_failure(
        self,
    ):
        raw = b"0, GPU A, 12000, 1500, 77, 62, [N/A], [N/A]\n1, GPU B, 9000, 20, 0, 45, 12.6, 350\n"
        proc = Mock(returncode=0, communicate=AsyncMock(return_value=(raw, b"")))
        collector = TelemetryCollector()
        with patch("asyncio.create_subprocess_exec", new_callable=AsyncMock) as spawn:
            spawn.side_effect = [proc, FileNotFoundError()]
            first, second = await asyncio.gather(
                collector.get_gpus(), collector.get_gpus()
            )
            self.assertEqual(spawn.await_count, 1)
            self.assertEqual(first, second)
            self.assertEqual(first[0]["vram"], [1500 * 1024**2, 12000 * 1024**2])
            self.assertEqual([g["power"] for g in first], [0, 13])
            collector.last_gpu_time = -10
            self.assertEqual(await collector.get_gpus(), first)
            self.assertEqual(spawn.await_count, 2)
