"""Pydantic v2 request, response, and error models for Podling-owned HTTP APIs."""

from __future__ import annotations

from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

from podling.domains.captioning.models import (
    ApplyJob,
    JobState,
    ResumeJob,
    StartJob,
    Variant,
)

__all__ = [
    "ApiErrorResponse",
    "ApplyJob",
    "CaptionApplyResponse",
    "CaptionCancelResponse",
    "CaptionImageTraceItem",
    "CaptionJobImagesResponse",
    "CaptionJobStatusResponse",
    "CaptionLatestJobResponse",
    "CaptionOptionsResponse",
    "CaptionPresetDescriptor",
    "CaptionPreviewItem",
    "DatasetInspectionResponse",
    "JobState",
    "LocalBundleDefinition",
    "LocalBundlesResponseModel",
    "ResumeJob",
    "StartJob",
    "TrainingPlanRequestModel",
    "TrainingPlanResponseModel",
    "Variant",
]


class ApiErrorResponse(BaseModel):
    error: str
    outcome: Literal["uncertain"] | None = None


class CaptionPresetDescriptor(BaseModel):
    id: str
    label: str
    variants: list[Variant]


class CaptionOptionsResponse(BaseModel):
    presets: list[CaptionPresetDescriptor]


class CaptionPreviewItem(BaseModel):
    name: str
    long: str | None
    short: str | None
    taggy: str | None
    error: str | None


class CaptionImageTraceItem(BaseModel):
    name: str
    evidence: list[str]
    draft: str | None
    long: str | None
    short: str | None
    taggy: str | None
    error: str | None


class CaptionJobImagesResponse(BaseModel):
    job_id: str
    filter: Literal["all", "latest", "failed"]
    total: int = Field(ge=0)
    limit: int = Field(ge=1, le=200)
    offset: int = Field(ge=0)
    items: list[CaptionImageTraceItem]


class CaptionJobStatusResponse(BaseModel):
    id: str
    folder: str
    preset: str
    trigger: str
    status: JobState
    stage: str
    failure: str | None
    total: int = Field(ge=0)
    generated: int = Field(ge=0)
    failed: int = Field(ge=0)
    stage_index: int = Field(default=1, ge=1)
    stage_count: int = Field(default=1, ge=1)
    stage_done: int = Field(default=0, ge=0)
    stage_total: int = Field(default=0, ge=0)
    batch_size: int = Field(default=0, ge=0)
    parallel_requests: int = Field(default=2, ge=1, le=8)
    auto_apply_variant: Variant | None = None
    batch_index: int = Field(default=1, ge=1)
    batch_count: int = Field(default=1, ge=1)
    completed: int = Field(default=0, ge=0)
    written: int = Field(default=0, ge=0)
    skipped: int = Field(default=0, ge=0)
    preview: list[CaptionPreviewItem] = Field(max_length=12)


class CaptionLatestJobResponse(BaseModel):
    job: CaptionJobStatusResponse | None


class CaptionCancelResponse(BaseModel):
    cancelled: Literal[True]


class CaptionApplyResponse(BaseModel):
    written: int = Field(ge=0)
    skipped: int = Field(ge=0)


class LocalBundleDefinition(BaseModel):
    family: str
    description: str | None = None
    preferences: dict[str, dict[str, Any]] = Field(default_factory=dict)


class LocalBundlesResponseModel(BaseModel):
    available: bool
    catalogPath: str | None
    active: list[str]
    bundles: dict[str, LocalBundleDefinition]
    externalRoots: dict[str, str] | None = None


class DatasetInspectionResponse(BaseModel):
    dataset: str
    path: str
    images: list[str] = Field(max_length=10000)
    captioned: int = Field(ge=0)


class TrainingPlanRequestModel(BaseModel):
    family: str = Field(min_length=1)
    values: dict[str, Any]
    image_folder: str = Field(min_length=1)


class TrainingPlanResponseModel(BaseModel):
    model_config = ConfigDict(extra="allow")

    ok: bool | None = None
    problems: list[str]
    warnings: list[str]
    summary: dict[str, Any] | None = None
