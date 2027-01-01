"""Deterministic OpenAPI 3.1.0 builder for Podling-owned HTTP endpoints."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

import yaml
from pydantic import BaseModel
from pydantic.json_schema import models_json_schema

from .schemas import (
    ApiErrorResponse,
    ApplyJob,
    CaptionApplyResponse,
    CaptionCancelResponse,
    CaptionJobStatusResponse,
    CaptionLatestJobResponse,
    CaptionOptionsResponse,
    DatasetInspectionResponse,
    LocalBundlesResponseModel,
    ResumeJob,
    StartJob,
    TrainingPlanRequestModel,
    TrainingPlanResponseModel,
)


@dataclass(frozen=True)
class OperationSpec:
    operation_id: str
    method: Literal["get", "post"]
    path: str
    legacy_path: str | None
    summary: str
    tags: tuple[str, ...]
    require_csrf: bool
    success_status: Literal["200", "202"]
    response_model: type[BaseModel]
    error_statuses: tuple[tuple[str, str], ...]
    parameters: tuple[dict[str, Any], ...] = ()
    request_model: type[BaseModel] | None = None
    max_body_bytes: int | None = None
    success_content_type: Literal["application/json", "text/event-stream"] = (
        "application/json"
    )


_ERROR_RESPONSES: dict[str, str] = {
    "400": "Invalid request or domain rule violation",
    "401": "Authentication required",
    "403": "Forbidden or invalid CSRF token",
    "404": "Requested resource or operation not found",
    "409": "Conflicting job state",
    "413": "Request body exceeds byte limit",
    "415": "Expected application/json content type",
    "422": "Request payload validation failed",
    "500": "Internal server error",
    "502": "Upstream Fizgig unavailable or returned invalid payload",
    "503": "Dataset captioning unavailable or misconfigured",
}

OWNED_OPERATIONS: tuple[OperationSpec, ...] = (
    OperationSpec(
        operation_id="getCaptioningOptions",
        method="get",
        path="/api/v1/captioning/options",
        legacy_path="/api/dataset-captioner/options",
        summary="List configured batch captioning presets and available output variants",
        tags=("captioning",),
        require_csrf=False,
        success_status="200",
        response_model=CaptionOptionsResponse,
        error_statuses=(
            ("401", _ERROR_RESPONSES["401"]),
            ("502", _ERROR_RESPONSES["502"]),
            ("503", _ERROR_RESPONSES["503"]),
        ),
    ),
    OperationSpec(
        operation_id="getLatestCaptioningJob",
        method="get",
        path="/api/v1/captioning/jobs/latest",
        legacy_path="/api/dataset-captioner/latest",
        summary="Return the most recent caption job for a dataset folder, if any",
        tags=("captioning",),
        require_csrf=False,
        success_status="200",
        response_model=CaptionLatestJobResponse,
        parameters=(
            {
                "name": "folder",
                "in": "query",
                "required": True,
                "schema": {"type": "string"},
                "description": "Relative or container-visible /datasets folder path",
            },
        ),
        error_statuses=(
            ("400", _ERROR_RESPONSES["400"]),
            ("401", _ERROR_RESPONSES["401"]),
            ("502", _ERROR_RESPONSES["502"]),
            ("503", _ERROR_RESPONSES["503"]),
        ),
    ),
    OperationSpec(
        operation_id="startCaptioningJob",
        method="post",
        path="/api/v1/captioning/jobs",
        legacy_path="/api/dataset-captioner/start",
        summary="Start a batch caption generation job (never writes .txt sidecars)",
        tags=("captioning",),
        require_csrf=True,
        success_status="202",
        request_model=StartJob,
        response_model=CaptionJobStatusResponse,
        max_body_bytes=8192,
        error_statuses=(
            ("400", _ERROR_RESPONSES["400"]),
            ("401", _ERROR_RESPONSES["401"]),
            ("403", _ERROR_RESPONSES["403"]),
            ("409", _ERROR_RESPONSES["409"]),
            ("413", _ERROR_RESPONSES["413"]),
            ("415", _ERROR_RESPONSES["415"]),
            ("422", _ERROR_RESPONSES["422"]),
            ("502", _ERROR_RESPONSES["502"]),
            ("503", _ERROR_RESPONSES["503"]),
        ),
    ),
    OperationSpec(
        operation_id="getCaptioningJobStatus",
        method="get",
        path="/api/v1/captioning/jobs/{job}",
        legacy_path="/api/dataset-captioner/{job}/status",
        summary="Read status, counts, and bounded 12-row preview for one caption job",
        tags=("captioning",),
        require_csrf=False,
        success_status="200",
        response_model=CaptionJobStatusResponse,
        parameters=(
            {
                "name": "job",
                "in": "path",
                "required": True,
                "schema": {"type": "string"},
            },
        ),
        error_statuses=(
            ("401", _ERROR_RESPONSES["401"]),
            ("404", _ERROR_RESPONSES["404"]),
            ("502", _ERROR_RESPONSES["502"]),
            ("503", _ERROR_RESPONSES["503"]),
        ),
    ),
    OperationSpec(
        operation_id="streamCaptioningJobEvents",
        method="get",
        path="/api/v1/captioning/jobs/{job}/events",
        legacy_path="/api/dataset-captioner/{job}/events",
        summary="Stream Server-Sent Events with live caption job status snapshots",
        tags=("captioning",),
        require_csrf=False,
        success_status="200",
        success_content_type="text/event-stream",
        response_model=CaptionJobStatusResponse,
        parameters=(
            {
                "name": "job",
                "in": "path",
                "required": True,
                "schema": {"type": "string"},
            },
        ),
        error_statuses=(
            ("401", _ERROR_RESPONSES["401"]),
            ("404", _ERROR_RESPONSES["404"]),
            ("502", _ERROR_RESPONSES["502"]),
            ("503", _ERROR_RESPONSES["503"]),
        ),
    ),
    OperationSpec(
        operation_id="cancelCaptioningJob",
        method="post",
        path="/api/v1/captioning/jobs/{job}/cancel",
        legacy_path="/api/dataset-captioner/{job}/cancel",
        summary="Request cancellation of an active caption job",
        tags=("captioning",),
        require_csrf=True,
        success_status="202",
        response_model=CaptionCancelResponse,
        max_body_bytes=8192,
        parameters=(
            {
                "name": "job",
                "in": "path",
                "required": True,
                "schema": {"type": "string"},
            },
        ),
        error_statuses=(
            ("401", _ERROR_RESPONSES["401"]),
            ("403", _ERROR_RESPONSES["403"]),
            ("409", _ERROR_RESPONSES["409"]),
            ("413", _ERROR_RESPONSES["413"]),
            ("415", _ERROR_RESPONSES["415"]),
            ("502", _ERROR_RESPONSES["502"]),
            ("503", _ERROR_RESPONSES["503"]),
        ),
    ),
    OperationSpec(
        operation_id="resumeCaptioningJob",
        method="post",
        path="/api/v1/captioning/jobs/{job}/resume",
        legacy_path="/api/dataset-captioner/{job}/resume",
        summary="Resume an interrupted, cancelled, or failed caption job from saved SQLite stage checkpoints",
        tags=("captioning",),
        require_csrf=True,
        success_status="202",
        request_model=ResumeJob,
        response_model=CaptionJobStatusResponse,
        max_body_bytes=8192,
        parameters=(
            {
                "name": "job",
                "in": "path",
                "required": True,
                "schema": {"type": "string"},
            },
        ),
        error_statuses=(
            ("400", _ERROR_RESPONSES["400"]),
            ("401", _ERROR_RESPONSES["401"]),
            ("403", _ERROR_RESPONSES["403"]),
            ("404", _ERROR_RESPONSES["404"]),
            ("409", _ERROR_RESPONSES["409"]),
            ("413", _ERROR_RESPONSES["413"]),
            ("415", _ERROR_RESPONSES["415"]),
            ("422", _ERROR_RESPONSES["422"]),
            ("502", _ERROR_RESPONSES["502"]),
            ("503", _ERROR_RESPONSES["503"]),
        ),
    ),
    OperationSpec(
        operation_id="applyCaptioningJob",
        method="post",
        path="/api/v1/captioning/jobs/{job}/apply",
        legacy_path="/api/dataset-captioner/{job}/apply",
        summary="Explicitly publish a completed job variant using no-clobber sidecar creation",
        tags=("captioning",),
        require_csrf=True,
        success_status="200",
        request_model=ApplyJob,
        response_model=CaptionApplyResponse,
        max_body_bytes=8192,
        parameters=(
            {
                "name": "job",
                "in": "path",
                "required": True,
                "schema": {"type": "string"},
            },
        ),
        error_statuses=(
            ("400", _ERROR_RESPONSES["400"]),
            ("401", _ERROR_RESPONSES["401"]),
            ("403", _ERROR_RESPONSES["403"]),
            ("404", _ERROR_RESPONSES["404"]),
            ("409", _ERROR_RESPONSES["409"]),
            ("413", _ERROR_RESPONSES["413"]),
            ("415", _ERROR_RESPONSES["415"]),
            ("422", _ERROR_RESPONSES["422"]),
            ("502", _ERROR_RESPONSES["502"]),
            ("503", _ERROR_RESPONSES["503"]),
        ),
    ),
    OperationSpec(
        operation_id="getSystemLocalBundles",
        method="get",
        path="/api/v1/system/bundles",
        legacy_path="/ui-api/local/bundles",
        summary="Read configured local model catalog bundles (read-only)",
        tags=("system",),
        require_csrf=False,
        success_status="200",
        response_model=LocalBundlesResponseModel,
        error_statuses=(
            ("401", _ERROR_RESPONSES["401"]),
            ("403", _ERROR_RESPONSES["403"]),
            ("500", _ERROR_RESPONSES["500"]),
            ("502", _ERROR_RESPONSES["502"]),
        ),
    ),
    OperationSpec(
        operation_id="inspectDatasetFolder",
        method="get",
        path="/api/v1/datasets/inspect",
        legacy_path=None,
        summary="Inspect a dataset folder beneath FIZGIG_DATASETS_ROOT (bounded to 10,000 images)",
        tags=("datasets",),
        require_csrf=False,
        success_status="200",
        response_model=DatasetInspectionResponse,
        parameters=(
            {
                "name": "dataset",
                "in": "query",
                "required": True,
                "schema": {"type": "string"},
                "description": "Relative folder path below FIZGIG_DATASETS_ROOT",
            },
        ),
        error_statuses=(
            ("400", _ERROR_RESPONSES["400"]),
            ("401", _ERROR_RESPONSES["401"]),
            ("403", _ERROR_RESPONSES["403"]),
            ("502", _ERROR_RESPONSES["502"]),
        ),
    ),
    OperationSpec(
        operation_id="validateTrainingPlan",
        method="post",
        path="/api/v1/training/plan",
        legacy_path="/api/plan",
        summary="Validate and normalize a training plan against upstream Fizgig",
        tags=("training",),
        require_csrf=True,
        success_status="200",
        request_model=TrainingPlanRequestModel,
        response_model=TrainingPlanResponseModel,
        error_statuses=(
            ("401", _ERROR_RESPONSES["401"]),
            ("403", _ERROR_RESPONSES["403"]),
            ("502", _ERROR_RESPONSES["502"]),
        ),
    ),
)


def _all_models() -> list[type[BaseModel]]:
    seen: dict[str, type[BaseModel]] = {ApiErrorResponse.__name__: ApiErrorResponse}
    for op in OWNED_OPERATIONS:
        seen[op.response_model.__name__] = op.response_model
        if op.request_model is not None:
            seen[op.request_model.__name__] = op.request_model
    return [seen[name] for name in sorted(seen)]


def build_openapi_spec() -> dict[str, Any]:
    """Generate a deterministic OpenAPI 3.1.0 dictionary from OWNED_OPERATIONS."""
    model_inputs: list[tuple[type[BaseModel], Literal["validation"]]] = [
        (model, "validation") for model in _all_models()
    ]
    model_map, top_level = models_json_schema(
        model_inputs,
        ref_template="#/components/schemas/{model}",
    )
    raw_defs: dict[str, Any] = dict(top_level.get("$defs", {}))
    for (model, _mode), schema in model_map.items():
        if "$ref" in schema and model.__name__ in raw_defs:
            continue
        raw_defs[model.__name__] = schema
    schemas = {name: raw_defs[name] for name in sorted(raw_defs)}

    paths: dict[str, dict[str, Any]] = {}
    for op in OWNED_OPERATIONS:
        security: list[dict[str, list[str]]] = [{"fizgigSessionCookie": []}]
        if op.require_csrf:
            security = [{"fizgigSessionCookie": [], "fizgigCsrfToken": []}]

        responses: dict[str, Any] = {
            op.success_status: {
                "description": "Success",
                "content": {
                    op.success_content_type: {
                        "schema": {
                            "$ref": f"#/components/schemas/{op.response_model.__name__}"
                        }
                    }
                },
            }
        }
        for status_code, description in op.error_statuses:
            responses[status_code] = {
                "description": description,
                "content": {
                    "application/json": {
                        "schema": {"$ref": "#/components/schemas/ApiErrorResponse"}
                    }
                },
            }

        entry: dict[str, Any] = {
            "operationId": op.operation_id,
            "summary": op.summary,
            "tags": list(op.tags),
            "security": security,
            "responses": responses,
        }
        if op.legacy_path is not None:
            entry["x-legacy-path"] = op.legacy_path
        if op.max_body_bytes is not None:
            entry["x-max-body-bytes"] = op.max_body_bytes
        if op.parameters:
            entry["parameters"] = [dict(p) for p in op.parameters]
        if op.request_model is not None:
            entry["requestBody"] = {
                "required": True,
                "content": {
                    "application/json": {
                        "schema": {
                            "$ref": f"#/components/schemas/{op.request_model.__name__}"
                        }
                    }
                },
            }
        paths.setdefault(op.path, {})[op.method] = entry

    return {
        "openapi": "3.1.0",
        "info": {
            "title": "Podling Owned HTTP API",
            "version": "1.0.0",
            "description": (
                "Podling-owned and Podling-normalized HTTP endpoints. "
                "Unowned upstream Fizgig routes remain on the /api/* compatibility proxy."
            ),
        },
        "paths": paths,
        "components": {
            "securitySchemes": {
                "fizgigSessionCookie": {
                    "type": "apiKey",
                    "in": "cookie",
                    "name": "fizgig_session",
                },
                "fizgigCsrfToken": {
                    "type": "apiKey",
                    "in": "header",
                    "name": "X-Fizgig-Token",
                },
            },
            "schemas": schemas,
        },
    }


def render_openapi_yaml() -> str:
    """Serialize ``build_openapi_spec()`` deterministically to YAML."""
    return yaml.safe_dump(
        build_openapi_spec(),
        sort_keys=False,
        allow_unicode=True,
    )
