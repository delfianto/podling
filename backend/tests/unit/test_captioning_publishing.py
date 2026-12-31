"""Unit tests for explicit no-clobber sidecar publishing and trigger prefix handling."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from PIL import Image

from podling.domains.captioning.images import source_stamp
from podling.domains.captioning.models import CaptionJobError
from podling.domains.captioning.publishing import (
    apply_trigger_prefix,
    publish_job_captions,
)
from podling.domains.captioning.repository import CaptionRepository


def _make_png(path: Path, color: str = "red") -> None:
    Image.new("RGB", (16, 16), color).save(path)


class CaptionPublishingTests(unittest.TestCase):
    def test_trigger_prefix_deduplication(self) -> None:
        self.assertEqual(apply_trigger_prefix("portrait", ""), "portrait")
        self.assertEqual(apply_trigger_prefix("tok", "tok"), "tok")
        self.assertEqual(apply_trigger_prefix("tok, subject", "tok"), "tok, subject")
        self.assertEqual(apply_trigger_prefix("tok_other", "tok"), "tok, tok_other")
        self.assertEqual(apply_trigger_prefix("portrait", "tok"), "tok, portrait")

    def test_rejects_non_complete_jobs_with_409(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / "batch"
            folder.mkdir()
            img = folder / "a.png"
            _make_png(img)
            repo = CaptionRepository(root / "state")
            for state in ("running", "failed", "cancelled", "interrupted"):
                job_id = f"job_{state}"
                repo.create_job(
                    job_id, "batch", "direct", "", [("a.png", source_stamp(img))]
                )
                repo.record_witness(job_id, "a.png", ["obs"])
                repo.finish_job(job_id, state)
                with self.assertRaises(CaptionJobError) as exc:
                    publish_job_captions(
                        repo=repo, dataset_root=root, job_id=job_id, variant="long"
                    )
                self.assertEqual(exc.exception.status, 409)
            self.assertEqual(list(folder.glob("*.txt")), [])

    def test_rechecks_modifications_deletions_symlinks_collisions_and_idempotency(
        self,
    ) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            folder = root / "batch"
            outside = root / "outside.png"
            folder.mkdir()
            _make_png(outside, "yellow")

            names = [
                "keep.png",
                "modified.png",
                "deleted.png",
                "symlinked.png",
                "collided.png",
                "manual.png",
            ]
            stamps: list[tuple[str, str]] = []
            for name in names:
                p = folder / name
                _make_png(p)
                stamps.append((name, source_stamp(p)))

            repo = CaptionRepository(root / "state")
            repo.create_job("done", "batch", "direct", "tok", stamps)
            for name, _ in stamps:
                repo.record_witness(job_id="done", name=name, evidence=["subject"])
            repo.finish_job("done", "complete")

            # Missing variant writes nothing and leaves zero sidecars.
            self.assertEqual(
                publish_job_captions(
                    repo=repo, dataset_root=root, job_id="done", variant="short"
                ),
                {"written": 0, "skipped": 6},
            )
            self.assertEqual(list(folder.glob("*.txt")), [])

            # Mutate the folder after inference before explicit apply.
            _make_png(folder / "modified.png", "blue")
            (folder / "deleted.png").unlink()
            (folder / "symlinked.png").unlink()
            (folder / "symlinked.png").symlink_to(outside)
            _make_png(folder / "COLLIDED.JPG", "green")
            (folder / "manual.txt").write_text("keep manual edit", encoding="utf-8")

            before_entries = {p.name for p in folder.iterdir()}
            result = publish_job_captions(
                repo=repo, dataset_root=root, job_id="done", variant="long"
            )
            self.assertEqual(result, {"written": 1, "skipped": 5})
            after_entries = {p.name for p in folder.iterdir()}
            # Only keep.txt may be newly created — no leftover temp files.
            self.assertEqual(after_entries - before_entries, {"keep.txt"})
            self.assertEqual(
                (folder / "keep.txt").read_text(encoding="utf-8"),
                "tok, subject\n",
            )
            self.assertEqual(
                (folder / "manual.txt").read_text(encoding="utf-8"),
                "keep manual edit",
            )

            # Repeated apply skips everything without rewriting existing sidecars.
            self.assertEqual(
                publish_job_captions(
                    repo=repo, dataset_root=root, job_id="done", variant="long"
                ),
                {"written": 0, "skipped": 6},
            )
