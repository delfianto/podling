"""Compatibility shim re-exporting caption job interfaces from ``podling.domains.captioning``."""

from podling.domains.captioning.images import IMAGE_SUFFIXES
from podling.domains.captioning.models import (
    ApplyJob,
    CaptionJobError,
    Preset,
    Settings,
    Stage,
    StartJob,
    StrictModel,
    Variant,
)
from podling.domains.captioning.service import CaptionJobs

__all__ = [
    "IMAGE_SUFFIXES",
    "ApplyJob",
    "CaptionJobError",
    "CaptionJobs",
    "Preset",
    "Settings",
    "Stage",
    "StartJob",
    "StrictModel",
    "Variant",
]
