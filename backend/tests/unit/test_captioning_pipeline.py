"""Unit tests for the multi-stage captioning pipeline and per-image error isolation."""

from __future__ import annotations

import asyncio
import json
import tempfile
import unittest
from pathlib import Path

import httpx2 as httpx
from PIL import Image

from podling.domains.captioning.images import source_stamp
from podling.domains.captioning.models import Preset, Stage
from podling.domains.captioning.pipeline import (
    build_stage_plan,
    execute_caption_pipeline,
    validate_preset_against_daemon_profiles,
)
from podling.domains.captioning.repository import CaptionRepository
from podling.integrations.llama.client import DaemonProfileInfo


def _make_png(path: Path) -> None:
    Image.new("RGB", (24, 16), (10, 90, 200)).save(path)


class CaptionPipelineTests(unittest.IsolatedAsyncioTestCase):
    async def test_stage_order_witness_independence_images_and_draft_flow(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / "batch"
            folder.mkdir()
            img = folder / "a.png"
            _make_png(img)
            repo = CaptionRepository(root / "state")
            repo.create_job("j1", "batch", "full", "", [("a.png", source_stamp(img))])
            preset = Preset(
                label="Full",
                witnesses=[
                    Stage(model="w1", prompt="Observe 1"),
                    Stage(model="w2", prompt="Observe 2"),
                ],
                distill=Stage(model="d", prompt="Combine"),
                validate_image=Stage(model="v", prompt="Validate"),
                format_caption=Stage(model="f", prompt="Format"),
            )
            self.assertEqual(
                [label for label, _, stage in build_stage_plan(preset) if stage],
                [
                    "Witness 1",
                    "Witness 2",
                    "Combine observations",
                    "Check against the image",
                    "Format captions",
                ],
            )
            recorded: list[tuple[str, str, bool]] = []
            answers = [
                "obs-one",
                "obs-two",
                "draft-text",
                "final-text",
                '{"short":"short cap","taggy":"tag, cap"}',
            ]

            async def fake_generate(
                _client: httpx.AsyncClient,
                stage: Stage,
                context: str,
                image: str | None,
            ) -> str:
                recorded.append((stage.model, context, image is not None))
                return answers.pop(0)

            async with httpx.AsyncClient(base_url="http://fixture.invalid") as client:
                await execute_caption_pipeline(
                    client=client,
                    repo=repo,
                    job_id="j1",
                    folder=folder,
                    preset=preset,
                    generate_fn=fake_generate,
                )

            self.assertEqual([m for m, _, _ in recorded], ["w1", "w2", "d", "v", "f"])
            self.assertEqual(
                [has_img for _, _, has_img in recorded],
                [True, True, False, True, False],
            )
            # Both witnesses receive empty context so Witness 2 never sees Witness 1.
            self.assertEqual(recorded[0][1], "")
            self.assertEqual(recorded[1][1], "")
            self.assertEqual(
                json.loads(recorded[2][1].lstrip("\n")),
                {"observations": ["obs-one", "obs-two"]},
            )
            self.assertEqual(
                json.loads(recorded[3][1].lstrip("\n")),
                {"observations": ["obs-one", "obs-two"], "draft": "draft-text"},
            )
            self.assertEqual(
                json.loads(recorded[4][1].lstrip("\n")),
                {"caption": "final-text"},
            )
            rows = repo.list_succeeded_images("j1")
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["long"], "final-text")
            self.assertEqual(rows[0]["short"], "short cap")
            self.assertEqual(rows[0]["taggy"], "tag, cap")

    async def test_validate_without_distill_omits_draft(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / "batch"
            folder.mkdir()
            img = folder / "a.png"
            _make_png(img)
            repo = CaptionRepository(root / "state")
            repo.create_job("j2", "batch", "val", "", [("a.png", source_stamp(img))])
            preset = Preset(
                label="No distill",
                witnesses=[Stage(model="w", prompt="Observe")],
                validate_image=Stage(model="v", prompt="Validate"),
            )
            contexts: list[str] = []

            async def fake_generate(
                _client: httpx.AsyncClient,
                _stage: Stage,
                context: str,
                _image: str | None,
            ) -> str:
                contexts.append(context)
                return "ok"

            async with httpx.AsyncClient(base_url="http://fixture.invalid") as client:
                await execute_caption_pipeline(
                    client=client,
                    repo=repo,
                    job_id="j2",
                    folder=folder,
                    preset=preset,
                    generate_fn=fake_generate,
                )
            self.assertEqual(
                json.loads(contexts[1].lstrip("\n")),
                {"observations": ["ok"]},
            )

    async def test_per_image_errors_isolate_bad_formatter_and_changed_sources(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / "batch"
            folder.mkdir()
            bad_fmt = folder / "a_bad_fmt.png"
            changed = folder / "b_changed.png"
            good = folder / "c_good.png"
            for p in (bad_fmt, changed, good):
                _make_png(p)
            repo = CaptionRepository(root / "state")
            repo.create_job(
                "j3",
                "batch",
                "full",
                "",
                [(p.name, source_stamp(p)) for p in (bad_fmt, changed, good)],
            )
            preset = Preset(
                label="Full",
                witnesses=[Stage(model="w", prompt="Observe")],
                format_caption=Stage(model="f", prompt="Format"),
            )
            fmt_replies = [
                '{"short":"  ","taggy":"ok"}',
                '{"short":"good short","taggy":"good, tag"}',
            ]
            call_count = 0

            async def fake_generate(
                _client: httpx.AsyncClient,
                stage: Stage,
                _context: str,
                _image: str | None,
            ) -> str:
                nonlocal call_count
                call_count += 1
                if call_count == 1:
                    # Tamper b_changed.png mid-run after a_bad_fmt.png witness
                    changed.write_bytes(b"replaced")
                if stage.model == "f":
                    return fmt_replies.pop(0)
                return "obs"

            async with httpx.AsyncClient(base_url="http://fixture.invalid") as client:
                await execute_caption_pipeline(
                    client=client,
                    repo=repo,
                    job_id="j3",
                    folder=folder,
                    preset=preset,
                    generate_fn=fake_generate,
                )

            status = repo.get_status("j3")
            self.assertEqual((status["generated"], status["failed"]), (1, 2))
            succeeded = repo.list_succeeded_images("j3")
            self.assertEqual([r["name"] for r in succeeded], ["c_good.png"])

    async def test_parallel_witnesses_overlap_reuse_encode_and_preserve_order(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / "batch"
            folder.mkdir()
            img_ok = folder / "a.png"
            img_bad = folder / "b.png"
            _make_png(img_ok)
            _make_png(img_bad)
            repo = CaptionRepository(root / "state")
            repo.create_job(
                "jp",
                "batch",
                "dual",
                "",
                [("a.png", source_stamp(img_ok)), ("b.png", source_stamp(img_bad))],
            )
            preset = Preset(
                label="Dual",
                witnesses=[
                    Stage(model="gpu0-vlm", prompt="W1"),
                    Stage(model="gpu1-vlm", prompt="W2"),
                ],
                distill=Stage(model="gpu0-vlm", prompt="Combine"),
            )
            w1_started = asyncio.Event()
            w2_started = asyncio.Event()
            encode_calls = 0
            distill_contexts: list[str] = []

            def counting_encode(_path: Path, _side: int) -> str:
                nonlocal encode_calls
                encode_calls += 1
                return f"data:image/jpeg;base64,img{encode_calls}"

            async def overlapping_generate(
                _client: httpx.AsyncClient,
                stage: Stage,
                context: str,
                _image: str | None,
            ) -> str:
                if stage.prompt == "W1":
                    if not w1_started.is_set():
                        w1_started.set()
                        # Deadlocks if witnesses do not overlap concurrently.
                        await asyncio.wait_for(w2_started.wait(), timeout=2.0)
                        return "obs-w1-a"
                    raise ValueError("w1 failed on b")
                if stage.prompt == "W2":
                    if not w2_started.is_set():
                        w2_started.set()
                        await asyncio.wait_for(w1_started.wait(), timeout=2.0)
                        return "obs-w2-a"
                    return "obs-w2-b"
                distill_contexts.append(context)
                return "merged-a"

            async with httpx.AsyncClient(base_url="http://fixture.invalid") as client:
                await execute_caption_pipeline(
                    client=client,
                    repo=repo,
                    job_id="jp",
                    folder=folder,
                    preset=preset,
                    generate_fn=overlapping_generate,
                    encode_image_fn=counting_encode,
                    max_concurrent_models=2,
                )

            # Two images encoded once each during parallel witnesses (reused across W1/W2).
            self.assertEqual(encode_calls, 2)
            self.assertEqual(
                json.loads(distill_contexts[0].lstrip("\n")),
                {"observations": ["obs-w1-a", "obs-w2-a"]},
            )
            status = repo.get_status("jp")
            self.assertEqual((status["generated"], status["failed"]), (1, 1))
            succeeded = repo.list_succeeded_images("jp")
            self.assertEqual([r["name"] for r in succeeded], ["a.png"])
            self.assertEqual(
                json.loads(succeeded[0]["evidence"]), ["obs-w1-a", "obs-w2-a"]
            )

    def test_validate_preset_against_daemon_profiles_checks_existence_and_vision(
        self,
    ) -> None:
        preset = Preset(
            label="Dual",
            witnesses=[Stage(model="vlm", prompt="Observe")],
            distill=Stage(model="text-only", prompt="Combine"),
            validate_image=Stage(model="vlm", prompt="Check"),
        )
        valid_profiles = {
            "vlm": DaemonProfileInfo(id="vlm", capabilities=("text", "vision")),
            "text-only": DaemonProfileInfo(id="text-only", capabilities=("text",)),
        }
        validate_preset_against_daemon_profiles(preset, valid_profiles)

        with self.assertRaisesRegex(RuntimeError, "not registered"):
            validate_preset_against_daemon_profiles(
                preset, {"vlm": valid_profiles["vlm"]}
            )

        with self.assertRaisesRegex(RuntimeError, "does not support vision"):
            validate_preset_against_daemon_profiles(
                preset,
                {
                    "vlm": DaemonProfileInfo(id="vlm", capabilities=("text",)),
                    "text-only": valid_profiles["text-only"],
                },
            )
