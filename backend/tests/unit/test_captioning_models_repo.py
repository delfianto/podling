"""Unit tests for strict captioning models, config validation, and SQLite repository."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from pydantic import ValidationError

from podling.domains.captioning.models import (
    ApplyJob,
    CaptionJobError,
    Preset,
    Settings,
    Stage,
    StartJob,
    format_preset_options,
    load_caption_settings,
)
from podling.domains.captioning.repository import PREVIEW_LIMIT, CaptionRepository


class CaptionModelTests(unittest.TestCase):
    def test_strict_validation_rejects_unknown_fields_booleans_and_bad_bounds(
        self,
    ) -> None:
        invalid_calls = [
            lambda: StartJob(folder="a", preset="p", extra="nope"),  # type: ignore[call-arg]
            lambda: StartJob(folder="a", preset="p", limit=True),
            lambda: StartJob(folder="a", preset="p", limit=-1),
            lambda: StartJob(folder="a", preset="p", limit=10001),
            lambda: StartJob(folder="a", preset="p", trigger="x" * 129),
            lambda: ApplyJob(variant="medium"),  # type: ignore[arg-type]
            lambda: Stage(model="m", prompt="p", max_tokens=True),
            lambda: Stage(model="m", prompt="p", max_tokens=0),
            lambda: Stage(model="m", prompt="p", max_tokens=4097),
            lambda: Stage(model="m", prompt="p", temperature=2.1),
            lambda: Preset(label="x", witnesses=[]),
            lambda: Preset(
                label="x",
                witnesses=[Stage(model="m", prompt="p")] * 5,
            ),
            lambda: Preset(
                label="x",
                witnesses=[Stage(model="m", prompt="p")],
                max_image_side=223,
            ),
            lambda: Preset(
                label="x",
                witnesses=[Stage(model="m", prompt="p")],
                max_image_side=2049,
            ),
            lambda: Settings(presets={}),
        ]
        for factory in invalid_calls:
            with self.assertRaises(ValidationError):
                factory()
        self.assertIsNone(StartJob(folder="a", preset="p").trigger)
        self.assertEqual(StartJob(folder="a", preset="p", trigger="").trigger, "")
        self.assertEqual(StartJob(folder="a", preset="p", trigger="tok").trigger, "tok")

    def test_load_caption_settings_and_variant_formatting(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            cfg = root / "presets.yaml"
            reg = root / "daemon.yaml"
            reg.write_text(
                "listen: 127.0.0.1:8094\nprofiles: {vlm: {}}\n", encoding="utf-8"
            )
            cfg.write_text(
                "registry: daemon.yaml\n"
                "presets:\n"
                "  direct:\n"
                "    label: Direct\n"
                "    witnesses: [{model: vlm, prompt: Observe}]\n"
                "  full:\n"
                "    label: Full\n"
                "    witnesses: [{model: vlm, prompt: Observe}]\n"
                "    format_caption: {model: vlm, prompt: Format}\n",
                encoding="utf-8",
            )
            settings, resolved_reg, url = load_caption_settings(cfg)
            self.assertEqual(resolved_reg, reg.resolve())
            self.assertEqual(url, "http://127.0.0.1:8094")
            self.assertEqual(
                format_preset_options(settings),
                {
                    "presets": [
                        {"id": "direct", "label": "Direct", "variants": ["long"]},
                        {
                            "id": "full",
                            "label": "Full",
                            "variants": ["long", "short", "taggy"],
                        },
                    ]
                },
            )

            # Missing profile in registry fails with 503
            reg.write_text(
                "listen: 127.0.0.1:8094\nprofiles: {other: {}}\n", encoding="utf-8"
            )
            with self.assertRaises(CaptionJobError) as exc:
                load_caption_settings(cfg)
            self.assertEqual(exc.exception.status, 503)
            self.assertIn("vlm", str(exc.exception))

            # Non-loopback registry listen host fails with 503
            reg.write_text(
                "listen: 0.0.0.0:8094\nprofiles: {vlm: {}}\n", encoding="utf-8"
            )
            with self.assertRaises(CaptionJobError) as exc:
                load_caption_settings(cfg)
            self.assertEqual(exc.exception.status, 503)

            # Invalid remote caption URL fails with 503
            with self.assertRaises(CaptionJobError) as exc:
                load_caption_settings(cfg, caption_url="ftp://bad-host")
            self.assertEqual(exc.exception.status, 503)


class CaptionRepositoryTests(unittest.TestCase):
    def test_reopen_latest_counts_preview_cap_and_recovery_scope(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state = Path(tmp) / "state"
            repo = CaptionRepository(state)
            repo.create_job(
                "job_done",
                "folder_a",
                "full",
                "tok",
                [(f"img_{i:02d}.png", f"s{i}") for i in range(1, 16)],
            )
            for i in range(1, 16):
                name = f"img_{i:02d}.png"
                if i == 3:
                    repo.record_image_error("job_done", name, "corrupt")
                else:
                    repo.record_witness("job_done", name, [f"obs {i}"])
                    repo.record_formatted("job_done", name, f"s{i}", f"t{i}")
            repo.finish_job("job_done", "complete")

            repo.create_job("job_fail", "folder_a", "direct", "", [("x.png", "sx")])
            repo.finish_job("job_fail", "failed", "boom")

            repo.create_job("job_cancel", "folder_a", "direct", "", [("y.png", "sy")])
            repo.finish_job("job_cancel", "cancelled")

            repo.create_job("job_running", "folder_a", "direct", "", [("z.png", "sz")])

            # Reopen via a fresh repository instance
            reopened = CaptionRepository(state)
            status = reopened.get_status("job_done")
            self.assertEqual(status["status"], "complete")
            self.assertEqual(status["generated"], 14)
            self.assertEqual(status["failed"], 1)
            self.assertEqual(len(status["preview"]), PREVIEW_LIMIT)
            self.assertEqual(
                [p["name"] for p in status["preview"]],
                [f"img_{i:02d}.png" for i in range(1, 13)],
            )
            self.assertEqual(status["failure"], None)

            reopened.recover_interrupted()
            self.assertEqual(reopened.get_status("job_done")["status"], "complete")
            self.assertEqual(reopened.get_status("job_fail")["status"], "failed")
            self.assertEqual(reopened.get_status("job_cancel")["status"], "cancelled")
            interrupted = reopened.get_status("job_running")
            self.assertEqual(interrupted["status"], "interrupted")
            self.assertEqual(interrupted["failure"], "Caption server restarted")
            latest = reopened.get_latest_for_folder("folder_a")
            assert latest is not None
            self.assertEqual(latest["id"], "job_running")
            self.assertIsNone(reopened.get_latest_for_folder("nonexistent"))

            with self.assertRaises(CaptionJobError) as exc:
                reopened.get_status("unknown")
            self.assertEqual(exc.exception.status, 404)

    def test_transaction_rollback_leaves_no_partial_rows(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            repo = CaptionRepository(Path(tmp) / "state")
            repo.create_job("existing", "a", "direct", "", [("one.png", "s1")])
            with self.assertRaises(RuntimeError), repo.connect() as db:
                db.execute(
                    "INSERT INTO jobs (id, folder, preset, trigger, status, stage, error, total) "
                    "VALUES ('rolled', 'a', 'direct', '', 'running', 's', NULL, 1)"
                )
                raise RuntimeError("abort transaction")
            with self.assertRaises(CaptionJobError) as exc:
                repo.get_status("rolled")
            self.assertEqual(exc.exception.status, 404)
            self.assertEqual(repo.get_status("existing")["total"], 1)
