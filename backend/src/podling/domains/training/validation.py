"""Transport-independent plan normalization for training preflight responses."""

from __future__ import annotations

from typing import Any

from .models import NormalizedPlanResult, TrainingValidationError


def normalize_plan_response(result: Any) -> NormalizedPlanResult:
    """Validate and normalize an upstream ``/api/plan`` response once."""
    if not isinstance(result, dict):
        raise TrainingValidationError("Invalid training plan response")
    for field in ("problems", "warnings"):
        issues = result.get(field)
        if not isinstance(issues, list) or not all(
            isinstance(issue, str) for issue in issues
        ):
            raise TrainingValidationError("Invalid training plan response")
    problems: list[str] = result["problems"]
    warnings: list[str] = result["warnings"]
    raw_ok = result.get("ok")
    if "ok" in result and raw_ok is not None and not isinstance(raw_ok, bool):
        raise TrainingValidationError("Invalid training plan response")
    if raw_ok is False and not problems:
        raise TrainingValidationError("Training plan validation failed")
    effective_ok = (result.get("ok", True) is True) and not problems
    return NormalizedPlanResult(
        ok=effective_ok,
        problems=tuple(problems),
        warnings=tuple(warnings),
        raw=dict(result),
    )
