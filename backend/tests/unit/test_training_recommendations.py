"""Unit tests for the deterministic training parameter recommendation engine."""

from __future__ import annotations

import unittest

from podling.domains.training.recommendations import recommend_training_params
from podling.domains.training.sample_prompts import build_sample_prompts


class TrainingRecommendationsTests(unittest.TestCase):
    def test_krea2_large_character_dataset_overrides_64_epochs(self) -> None:
        rec = recommend_training_params(
            family="krea2",
            image_count=712,
            face_crop_count=356,
            goal="character",
        )
        ov = rec["overrides"]
        self.assertEqual(ov["MAX_TRAIN_EPOCHS"], 3)
        self.assertEqual(ov["SAVE_EVERY_N_EPOCHS"], 1)
        self.assertEqual(ov["NETWORK_DIM"], 32)
        self.assertEqual(ov["NETWORK_ALPHA"], 32)
        self.assertEqual(ov["LEARNING_RATE"], 1e-4)
        self.assertEqual(ov["DATASET_MEGAPIXELS"], "0.5")
        self.assertTrue(any("MAX_TRAIN_EPOCHS=64" in line for line in rec["rationale"]))

    def test_small_dataset_uses_compact_rank_and_higher_epochs(self) -> None:
        rec = recommend_training_params(
            family="krea2",
            image_count=25,
            goal="character",
        )
        ov = rec["overrides"]
        self.assertEqual(ov["NETWORK_DIM"], 16)
        self.assertEqual(ov["NETWORK_ALPHA"], 16)
        self.assertEqual(ov["MAX_TRAIN_EPOCHS"], 64)

    def test_prefer_high_res_selects_1mp_and_validates_inputs(self) -> None:
        rec = recommend_training_params(
            family="krea2",
            image_count=300,
            goal="style",
            prefer_high_res=True,
        )
        self.assertEqual(rec["overrides"]["DATASET_MEGAPIXELS"], "1")
        self.assertEqual(rec["overrides"]["LEARNING_RATE"], 5e-5)
        with self.assertRaises(ValueError):
            recommend_training_params(family="krea2", image_count=0)

    def test_sample_prompts_cover_trainable_families_and_subject_types(self) -> None:
        for fam in ("krea2", "sdxl", "anima", "moss_image"):
            female = build_sample_prompts(fam, "amelya_putri", subject_type="female")
            male = build_sample_prompts(fam, "john_doe", subject_type="male")
            self.assertEqual(len(female), 4)
            self.assertEqual(len(male), 4)
            self.assertTrue(all(p.startswith("amelya_putri, ") for p in female))
            self.assertTrue(all(p.startswith("john_doe, ") for p in male))
            self.assertTrue(all("woman" in p for p in female))
            self.assertTrue(all("man" in p for p in male))
        moss = build_sample_prompts("moss_image", "tok", subject_type="female")
        self.assertTrue(all(len(p.split()) >= 35 for p in moss))
