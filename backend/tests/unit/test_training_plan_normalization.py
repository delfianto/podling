"""Unit tests for transport-independent training plan models and normalization."""

from __future__ import annotations

import unittest

from podling.domains.training.models import (
    TrainingPlanRequest,
    TrainingValidationError,
)
from podling.domains.training.validation import normalize_plan_response
from podling.integrations.fizgig.schemas import validate_upstream_plan_response


class TrainingPlanNormalizationTests(unittest.TestCase):
    def test_accepts_valid_lists_without_explicit_ok_and_preserves_summary(
        self,
    ) -> None:
        clean = normalize_plan_response(
            {"problems": [], "warnings": [], "summary": {"steps": 100}}
        )
        self.assertTrue(clean.ok)
        self.assertTrue(clean.can_dispatch_directly)
        self.assertTrue(clean.can_dispatch_with_warning_override)
        self.assertEqual(
            clean.to_dict(),
            {"problems": [], "warnings": [], "summary": {"steps": 100}},
        )

        warned = normalize_plan_response({"problems": [], "warnings": ["high VRAM"]})
        self.assertTrue(warned.ok)
        self.assertTrue(warned.has_warnings)
        self.assertFalse(warned.can_dispatch_directly)
        self.assertTrue(warned.can_dispatch_with_warning_override)

        problematic = normalize_plan_response(
            {"problems": ["missing model"], "warnings": []}
        )
        self.assertFalse(problematic.ok)
        self.assertTrue(problematic.has_problems)
        self.assertFalse(problematic.can_dispatch_directly)
        self.assertFalse(problematic.can_dispatch_with_warning_override)

        req = TrainingPlanRequest(
            family="sdxl", values={"LORA_NAME": "demo"}, image_folder="/datasets/demo"
        )
        self.assertEqual(
            warned.to_mcp_dict(req, resolved_folder="/datasets/demo", submitted=False),
            {
                "problems": [],
                "warnings": ["high VRAM"],
                "family": "sdxl",
                "values": {"LORA_NAME": "demo"},
                "image_folder": "/datasets/demo",
                "submitted": False,
            },
        )

    def test_explicit_ok_true_and_false_semantics(self) -> None:
        ok_true = normalize_plan_response({"ok": True, "problems": [], "warnings": []})
        self.assertTrue(ok_true.can_dispatch_directly)

        ok_false_with_problems = normalize_plan_response(
            {"ok": False, "problems": ["bad dataset"], "warnings": []}
        )
        self.assertFalse(ok_false_with_problems.ok)
        self.assertFalse(ok_false_with_problems.can_dispatch_with_warning_override)

        with self.assertRaisesRegex(
            TrainingValidationError, "Training plan validation failed"
        ):
            normalize_plan_response({"ok": False, "problems": [], "warnings": []})

    def test_rejects_malformed_plan_shapes_and_non_bool_ok(self) -> None:
        for payload in (
            None,
            [],
            "bad",
            {},
            {"problems": None, "warnings": []},
            {"problems": [], "warnings": False},
            {"problems": [42], "warnings": []},
            {"problems": [], "warnings": [False]},
            {"ok": 0, "problems": [], "warnings": []},
            {"ok": 1, "problems": [], "warnings": []},
            {"ok": "false", "problems": [], "warnings": []},
        ):
            with self.subTest(payload=payload):
                with self.assertRaises(TrainingValidationError):
                    normalize_plan_response(payload)
                with self.assertRaises(ValueError):
                    validate_upstream_plan_response(payload)
