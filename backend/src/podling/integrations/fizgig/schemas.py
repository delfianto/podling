"""Shared Fizgig HTTP limits, CSRF extraction, and plan response validation."""

from __future__ import annotations

import re
from typing import Any

from podling.domains.training.models import TrainingValidationError
from podling.domains.training.validation import normalize_plan_response

MAX_BYTES = 8 * 1024 * 1024
TOKEN_META_RE = re.compile(r'name="fizgig-token"\s+content="([^"]+)"')
Json = dict[str, Any]


def extract_csrf_token(html: str) -> str | None:
    """Extract the fizgig-token meta tag content from an upstream HTML page."""
    match = TOKEN_META_RE.search(html)
    return match.group(1) if match else None


def validate_upstream_plan_response(result: Any) -> dict[str, Any]:
    """Ensure upstream /api/plan returned valid string lists for problems and warnings."""
    try:
        return normalize_plan_response(result).to_dict()
    except TrainingValidationError as exc:
        raise ValueError(str(exc)) from None
