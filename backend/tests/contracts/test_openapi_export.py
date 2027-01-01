"""Contract tests for Podling-owned Pydantic schemas and OpenAPI 3.1.0 export."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from podling.api.contracts.export import export_contracts
from podling.api.contracts.openapi import build_openapi_spec, render_openapi_yaml


class OpenApiExportTests(unittest.TestCase):
    def test_spec_metadata_operation_ids_security_limits_and_determinism(self) -> None:
        first_yaml = render_openapi_yaml()
        second_yaml = render_openapi_yaml()
        self.assertEqual(first_yaml, second_yaml)

        spec = build_openapi_spec()
        self.assertEqual(spec["openapi"], "3.1.0")
        self.assertIn("fizgigSessionCookie", spec["components"]["securitySchemes"])
        self.assertIn("fizgigCsrfToken", spec["components"]["securitySchemes"])

        op_ids: list[str] = []
        for path, methods in spec["paths"].items():
            self.assertTrue(path.startswith("/api/v1/"), path)
            for op in methods.values():
                op_ids.append(op["operationId"])
        self.assertEqual(
            op_ids,
            [
                "getCaptioningOptions",
                "getLatestCaptioningJob",
                "startCaptioningJob",
                "getCaptioningJobStatus",
                "streamCaptioningJobEvents",
                "cancelCaptioningJob",
                "resumeCaptioningJob",
                "applyCaptioningJob",
                "getSystemLocalBundles",
                "inspectDatasetFolder",
                "validateTrainingPlan",
            ],
        )

        start_op = spec["paths"]["/api/v1/captioning/jobs"]["post"]
        self.assertEqual(start_op["x-max-body-bytes"], 8192)
        for code in ("409", "413", "415", "422"):
            self.assertIn(code, start_op["responses"])

        schemas = spec["components"]["schemas"]
        job_props = schemas["CaptionJobStatusResponse"]["properties"]
        self.assertEqual(
            job_props["status"]["enum"],
            ["running", "complete", "failed", "cancelled", "interrupted"],
        )
        self.assertIn({"type": "null"}, job_props["failure"]["anyOf"])
        self.assertIn(
            {"type": "null"},
            schemas["CaptionLatestJobResponse"]["properties"]["job"]["anyOf"],
        )
        self.assertIn(
            {"type": "null"},
            schemas["LocalBundlesResponseModel"]["properties"]["catalogPath"]["anyOf"],
        )
        self.assertEqual(
            schemas["ApplyJob"]["properties"]["variant"]["enum"],
            ["long", "short", "taggy"],
        )

    def test_export_cli_check_passes_for_repo_and_detects_missing_or_drift(
        self,
    ) -> None:
        repo_root = next(
            parent
            for parent in Path(__file__).resolve().parents
            if (parent / "backend" / "pyproject.toml").is_file()
        )
        self.assertEqual(export_contracts(repo_root, check=True), 0)

        with tempfile.TemporaryDirectory() as tmp:
            fake_root = Path(tmp)
            self.assertEqual(export_contracts(fake_root, check=True), 1)
            self.assertEqual(export_contracts(fake_root, check=False), 0)
            self.assertEqual(export_contracts(fake_root, check=True), 0)
            openapi_path = fake_root / "contracts" / "openapi.yaml"
            openapi_path.write_text("# drifted\n", encoding="utf-8")
            self.assertEqual(export_contracts(fake_root, check=True), 1)
