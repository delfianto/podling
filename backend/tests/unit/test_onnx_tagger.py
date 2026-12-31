"""Hermetic unit tests for WD/Camie ONNX taggers and pure/hybrid caption jobs."""

from __future__ import annotations

import csv
import json
import tempfile
import unittest
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any
from unittest.mock import patch

import httpx2 as httpx
import numpy as np
from PIL import Image

from podling.domains.captioning.models import (
    OnnxTaggerConfig,
    Preset,
    Settings,
    StartJob,
)
from podling.domains.captioning.service import CaptionJobs
from podling.integrations.onnx_tagger import (
    OnnxTaggerCache,
    OnnxTaggerSpec,
    format_tag_scores,
    load_tagger_vocab,
    preprocess_image,
)


class _FakeInput:
    def __init__(self, name: str, shape: list[Any]) -> None:
        self.name = name
        self.shape = shape


class _FakeSession:
    def __init__(self, input_shape: list[Any], outputs: list[Any]) -> None:
        self._input = _FakeInput("input", input_shape)
        self._outputs = outputs
        self.last_tensor: Any = None

    def get_inputs(self) -> list[_FakeInput]:
        return [self._input]

    def run(self, _names: Any, feed: dict[str, Any]) -> list[Any]:
        self.last_tensor = feed[self._input.name]
        return self._outputs


class OnnxTaggerUnitTests(unittest.TestCase):
    def _write_png(
        self, path: Path, color: tuple[int, int, int, int] = (255, 0, 0, 255)
    ) -> None:
        Image.new("RGBA", (32, 16), color).save(path)

    def test_wd_preprocessing_probs_and_tag_filtering(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            img = root / "red.png"
            self._write_png(img, (255, 0, 0, 255))
            tags_csv = root / "selected_tags.csv"
            with tags_csv.open("w", encoding="utf-8", newline="") as handle:
                writer = csv.writer(handle)
                writer.writerow(["tag_id", "name", "category", "count"])
                writer.writerow(["1", "general", "9", "100"])
                writer.writerow(["2", "some_char", "4", "100"])
                writer.writerow(["3", "long_hair", "0", "100"])
                writer.writerow(["4", "^_^", "0", "100"])
                writer.writerow(["5", "low_conf", "0", "100"])

            tensor = preprocess_image(img, "wd", ["batch", 64, 64, 3])
            self.assertEqual(tensor.shape, (1, 64, 64, 3))
            self.assertEqual(tensor.dtype, np.float32)
            # Top border is white padded (255, 255, 255); center is pure red in BGR -> (0, 0, 255).
            np.testing.assert_allclose(tensor[0, 0, 0], [255.0, 255.0, 255.0])
            np.testing.assert_allclose(tensor[0, 32, 32], [0.0, 0.0, 255.0], atol=1.0)

            vocab = load_tagger_vocab("wd", tags_csv)
            probs = [0.99, 0.95, 0.80, 0.60, 0.10]
            self.assertEqual(
                format_tag_scores(probs, vocab, kind="wd", threshold=0.35),
                "long hair, ^_^",
            )
            self.assertEqual(
                format_tag_scores(
                    probs,
                    vocab,
                    kind="wd",
                    threshold=0.35,
                    include_character_tags=True,
                ),
                "some char, long hair, ^_^",
            )

    def test_camie_preprocessing_logits_sigmoid_and_category_filtering(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            img = root / "blue.png"
            self._write_png(img, (0, 0, 255, 255))
            model_file = root / "camie.onnx"
            model_file.write_bytes(b"fake")
            meta_json = root / "camie-meta.json"
            meta_json.write_text(
                json.dumps(
                    {
                        "dataset_info": {
                            "tag_mapping": {
                                "idx_to_tag": {
                                    "0": "year_2025",
                                    "1": "highres",
                                    "2": "close-up",
                                    "3": "oc_char",
                                    "4": "looking_at_viewer",
                                },
                                "tag_to_category": {
                                    "year_2025": "year",
                                    "highres": "meta",
                                    "close-up": "general",
                                    "oc_char": "character",
                                    "looking_at_viewer": "general",
                                },
                            }
                        }
                    }
                ),
                encoding="utf-8",
            )

            # Init logits vs refined logits (refined should be selected).
            init_logits = np.full((1, 5), -5.0, dtype=np.float32)
            refined_logits = np.asarray([[5.0, 5.0, 2.0, 3.0, 1.0]], dtype=np.float32)
            fake_sess = _FakeSession(
                ["batch", 3, 64, 64], [init_logits, refined_logits]
            )
            cache = OnnxTaggerCache(session_factory=lambda _p: fake_sess)
            spec = OnnxTaggerSpec(
                kind="camie",
                model_path=model_file,
                tags_path=meta_json,
                threshold=0.5,
            )
            tags = cache.tag_image(img, spec)
            self.assertEqual(fake_sess.last_tensor.shape, (1, 3, 64, 64))
            self.assertEqual(tags, "close-up, looking at viewer")

            # Verify ImageNet normalization on white-padded pixel (1.0 - mean) / std.
            expected_white = (
                1.0 - np.asarray([0.485, 0.456, 0.406], dtype=np.float32)
            ) / np.asarray([0.229, 0.224, 0.225], dtype=np.float32)
            np.testing.assert_allclose(
                fake_sess.last_tensor[0, :, 0, 0], expected_white, atol=1e-4
            )

    def test_settings_validate_tagger_refs_and_variants(self) -> None:
        with self.assertRaises(ValueError):
            Preset(label="empty", witnesses=[])
        with self.assertRaises(ValueError):
            Settings(
                presets={
                    "bad": Preset(label="bad", onnx_tagger="missing"),
                }
            )
        valid = Settings(
            taggers={
                "wd": OnnxTaggerConfig(kind="wd", model="a.onnx", tags="a.csv"),
            },
            presets={
                "tags": Preset(label="Tags", onnx_tagger="wd"),
            },
        )
        self.assertIn("tags", valid.presets)


class OnnxCaptionJobsIntegrationTests(unittest.IsolatedAsyncioTestCase):
    async def test_pure_onnx_and_hybrid_vlm_tagger_jobs(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / "chars"
            folder.mkdir()
            img = folder / "shot1.png"
            Image.new("RGB", (24, 24), (10, 20, 30)).save(img)

            model_dir = root / "taggers"
            model_dir.mkdir()
            (model_dir / "wd.onnx").write_bytes(b"fake")
            with (model_dir / "wd.csv").open(
                "w", encoding="utf-8", newline=""
            ) as handle:
                w = csv.writer(handle)
                w.writerow(["tag_id", "name", "category", "count"])
                w.writerow(["1", "1girl", "0", "10"])
                w.writerow(["2", "close-up", "0", "10"])

            cfg = root / "presets.yaml"
            cfg.write_text(
                "taggers:\n"
                "  wd:\n"
                "    kind: wd\n"
                "    model: wd.onnx\n"
                "    tags: wd.csv\n"
                "    threshold: 0.35\n"
                "presets:\n"
                "  tags_only:\n"
                "    label: Tags Only\n"
                "    onnx_tagger: wd\n"
                "  hybrid:\n"
                "    label: Hybrid\n"
                "    onnx_tagger: wd\n"
                "    witnesses: [{model: vlm, prompt: Observe}]\n"
                "    distill: {model: vlm, prompt: Distill}\n"
                "    format_caption: {model: vlm, prompt: Format}\n",
                encoding="utf-8",
            )

            wd_out = np.asarray([[0.9, 0.8]], dtype=np.float32)
            cache = OnnxTaggerCache(
                session_factory=lambda _p: _FakeSession(["batch", 32, 32, 3], [wd_out])
            )
            jobs = CaptionJobs(
                cfg,
                root,
                root / "state",
                caption_url="http://fixture.invalid",
                tagger_root=model_dir,
                tagger_cache=cache,
            )

            # 1. Pure ONNX job must never call llama daemon.
            with patch.object(jobs, "daemon") as daemon_spy:
                started = jobs.start(
                    StartJob(
                        folder="/datasets/chars", preset="tags_only", trigger="mychar"
                    )
                )
                assert jobs.task is not None
                await jobs.task
                daemon_spy.assert_not_called()

            st = jobs.status(started["id"])
            self.assertEqual(st["status"], "complete")
            self.assertEqual(st["preview"][0]["taggy"], "1girl, close-up")
            self.assertEqual(
                jobs.apply(started["id"], "taggy"), {"written": 1, "skipped": 0}
            )
            self.assertEqual(
                (folder / "shot1.txt").read_text(), "mychar, 1girl, close-up\n"
            )

            # 2. Hybrid job passes booru_tags to distill and preserves canonical ONNX taggy.
            (folder / "shot1.txt").unlink()
            seen_distill_payload: list[dict[str, Any]] = []

            @asynccontextmanager
            async def fake_daemon(_job: str, _registry: Path | None, url: str):
                def respond(req: httpx.Request) -> httpx.Response:
                    if req.url.path in {"/api/profiles", "/api/runtime"}:
                        return httpx.Response(404)
                    if req.url.path == "/api/unload":
                        return httpx.Response(200, json={"state": "idle"})
                    body = json.loads(req.content)
                    prompt = body["messages"][0]["content"][0]["text"]
                    if prompt.startswith("Distill"):
                        seen_distill_payload.append(
                            json.loads(prompt.split("\n\n", 1)[1])
                        )
                        reply = "close-up portrait, smiling"
                    elif prompt.startswith("Format"):
                        reply = '{"short":"close-up portrait","taggy":"llm tags should not overwrite"}'
                    else:
                        reply = "close-up portrait facing camera"
                    return httpx.Response(
                        200,
                        json={
                            "choices": [
                                {"message": {"content": reply}, "finish_reason": "stop"}
                            ]
                        },
                    )

                async with httpx.AsyncClient(
                    base_url=url, transport=httpx.MockTransport(respond)
                ) as client:
                    yield client

            with patch.object(jobs, "daemon", fake_daemon):
                hyb = jobs.start(StartJob(folder="/datasets/chars", preset="hybrid"))
                assert jobs.task is not None
                await jobs.task

            self.assertEqual(seen_distill_payload[0]["booru_tags"], "1girl, close-up")
            hyb_status = jobs.status(hyb["id"])
            self.assertEqual(hyb_status["status"], "complete")
            self.assertEqual(hyb_status["preview"][0]["short"], "close-up portrait")
            self.assertEqual(hyb_status["preview"][0]["taggy"], "1girl, close-up")
