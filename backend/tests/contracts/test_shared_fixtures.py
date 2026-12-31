"""Contract tests verifying shared anonymized JSON fixtures against Pydantic and ASGI."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import create_autospec

import httpx2 as httpx
from pydantic import BaseModel, ValidationError
from starlette.testclient import TestClient

from podling.api.app import create_webui_app
from podling.api.contracts.schemas import (
    CaptionApplyResponse,
    CaptionJobStatusResponse,
    CaptionLatestJobResponse,
    CaptionOptionsResponse,
    DatasetInspectionResponse,
    StartJob,
    TrainingPlanResponseModel,
)
from podling.domains.captioning.service import CaptionJobs
from podling.domains.training.models import TrainingValidationError
from podling.domains.training.validation import normalize_plan_response

REPO_ROOT = next(
    parent
    for parent in Path(__file__).resolve().parents
    if (parent / "contracts" / "fixtures" / "manifest.json").is_file()
)
FIXTURES_ROOT = REPO_ROOT / "contracts" / "fixtures"

_MODELS: dict[str, type[BaseModel]] = {
    "caption_options": CaptionOptionsResponse,
    "caption_status": CaptionJobStatusResponse,
    "caption_latest": CaptionLatestJobResponse,
    "caption_apply": CaptionApplyResponse,
    "caption_start": StartJob,
    "dataset_inspection": DatasetInspectionResponse,
    "training_plan": TrainingPlanResponseModel,
}


class SharedContractFixtureTests(unittest.TestCase):
    def test_manifest_fixtures_match_models_and_actual_asgi_responses(self) -> None:
        manifest = json.loads(
            (FIXTURES_ROOT / "manifest.json").read_text(encoding="utf-8")
        )
        entries: list[dict[str, str]] = manifest["fixtures"]
        self.assertEqual(len(entries), 22)

        for entry in entries:
            target = entry["target"]
            classification = entry["classification"]
            raw_text = (FIXTURES_ROOT / entry["file"]).read_text(encoding="utf-8")
            is_invalid = classification.startswith("invalid_")

            with self.subTest(file=entry["file"], classification=classification):
                if classification == "invalid_truncated":
                    with self.assertRaises(ValueError):
                        json.loads(raw_text)
                    continue

                payload = json.loads(raw_text)
                if target == "training_plan":
                    if is_invalid:
                        with self.assertRaises(TrainingValidationError):
                            normalize_plan_response(payload)
                    else:
                        normalized = normalize_plan_response(payload)
                        TrainingPlanResponseModel.model_validate(normalized.to_dict())
                elif target in _MODELS:
                    model = _MODELS[target]
                    if is_invalid:
                        with self.assertRaises(ValidationError):
                            model.model_validate(payload)
                    else:
                        model.model_validate(payload)
                else:
                    # Envelope fixtures (datasets_envelope, captions_envelope)
                    self.assertIsInstance(payload, dict)

        # Verify ASGI gateway responses round-trip the contract fixtures cleanly.
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            dist = root / "dist"
            dist.mkdir()
            (dist / "index.html").write_text("<html></html>", encoding="utf-8")
            catalog = root / "models.json"
            catalog.write_text(
                json.dumps({"version": 1, "active": [], "bundles": {}}),
                encoding="utf-8",
            )
            jobs = create_autospec(CaptionJobs, instance=True)
            options_fx = json.loads(
                (FIXTURES_ROOT / "captioning/options-valid.json").read_text("utf-8")
            )
            status_fx = json.loads(
                (
                    FIXTURES_ROOT / "captioning/status-complete-null-variants.json"
                ).read_text("utf-8")
            )
            latest_fx = json.loads(
                (FIXTURES_ROOT / "captioning/latest-null.json").read_text("utf-8")
            )
            apply_fx = json.loads(
                (FIXTURES_ROOT / "captioning/apply-zero-written.json").read_text(
                    "utf-8"
                )
            )
            jobs.options.return_value = options_fx
            jobs.status.return_value = status_fx
            jobs.latest.return_value = latest_fx["job"]
            jobs.apply.return_value = apply_fx

            current_plan_raw: bytes = b"{}"

            def upstream(req: httpx.Request) -> httpx.Response:
                if req.url.path == "/api/state":
                    return httpx.Response(200, json={"family": "sdxl"})
                if req.url.path == "/":
                    return httpx.Response(
                        200, text='<meta name="fizgig-token" content="fx-tok">'
                    )
                if req.url.path == "/api/plan":
                    return httpx.Response(200, content=current_plan_raw)
                return httpx.Response(404)

            http = httpx.AsyncClient(
                base_url="http://fixture.invalid",
                transport=httpx.MockTransport(upstream),
            )
            with TestClient(
                create_webui_app(http, dist, catalog, caption_jobs=jobs)
            ) as client:
                headers = {"X-Fizgig-Token": "fx-tok"}
                CaptionOptionsResponse.model_validate(
                    client.get("/api/dataset-captioner/options").json()
                )
                CaptionJobStatusResponse.model_validate(
                    client.get("/api/dataset-captioner/job-1/status").json()
                )
                CaptionLatestJobResponse.model_validate(
                    client.get(
                        "/api/dataset-captioner/latest", params={"folder": "s"}
                    ).json()
                )
                CaptionApplyResponse.model_validate(
                    client.post(
                        "/api/dataset-captioner/job-1/apply",
                        headers=headers,
                        json={"variant": "long"},
                    ).json()
                )
                invalid_start = json.loads(
                    (
                        FIXTURES_ROOT / "captioning/start-invalid-bool-limit.json"
                    ).read_text("utf-8")
                )
                self.assertEqual(
                    client.post(
                        "/api/dataset-captioner/start",
                        headers=headers,
                        json=invalid_start,
                    ).status_code,
                    422,
                )

                for entry in entries:
                    if entry["target"] != "training_plan":
                        continue
                    current_plan_raw = (FIXTURES_ROOT / entry["file"]).read_bytes()
                    res = client.post(
                        "/api/plan",
                        headers=headers,
                        json={"family": "sdxl", "values": {}, "image_folder": "/x"},
                    )
                    if entry["classification"].startswith("invalid_"):
                        self.assertEqual(res.status_code, 502, entry["file"])
                    else:
                        self.assertEqual(res.status_code, 200, entry["file"])
                        body: Any = res.json()
                        TrainingPlanResponseModel.model_validate(body)
