"""Transport-independent request, plan result, and error models for training."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from podling.core.errors import PodlingError


class TrainingDomainError(PodlingError):
    """Base error for training domain validation and orchestration failures."""


class TrainingValidationError(TrainingDomainError):
    """Raised when a training draft, schema allowlist, or plan response is invalid."""


@dataclass(frozen=True)
class TrainingPlanRequest:
    family: str
    values: dict[str, Any]
    image_folder: str
    cuda_device: str | None = None


@dataclass(frozen=True)
class NormalizedPlanResult:
    ok: bool
    problems: tuple[str, ...]
    warnings: tuple[str, ...]
    raw: dict[str, Any]

    @property
    def has_problems(self) -> bool:
        return bool(self.problems)

    @property
    def has_warnings(self) -> bool:
        return bool(self.warnings)

    @property
    def can_dispatch_directly(self) -> bool:
        return self.ok and not self.problems and not self.warnings

    @property
    def can_dispatch_with_warning_override(self) -> bool:
        return self.ok and not self.problems

    def to_dict(self) -> dict[str, Any]:
        return {
            **self.raw,
            "problems": list(self.problems),
            "warnings": list(self.warnings),
        }

    def to_mcp_dict(
        self,
        request: TrainingPlanRequest,
        *,
        resolved_folder: str,
        submitted: bool = False,
    ) -> dict[str, Any]:
        return {
            **self.to_dict(),
            "family": request.family,
            "values": request.values,
            "image_folder": resolved_folder,
            "submitted": submitted,
        }
