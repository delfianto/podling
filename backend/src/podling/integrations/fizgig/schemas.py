"""Shared Fizgig HTTP limits, CSRF extraction, and plan response validation."""

from __future__ import annotations

import re
from typing import Any

MAX_BYTES = 8 * 1024 * 1024
TOKEN_META_RE = re.compile(r'name="fizgig-token"\s+content="([^"]+)"')
Json = dict[str, Any]


def extract_csrf_token(html: str) -> str | None:
    """Extract the fizgig-token meta tag content from an upstream HTML page."""
    match = TOKEN_META_RE.search(html)
    return match.group(1) if match else None


def validate_upstream_plan_response(result: Any) -> dict[str, Any]:
    """Ensure upstream /api/plan returned valid string lists for problems and warnings."""
    if not isinstance(result, dict) or any(
        not isinstance(result.get(field), list)
        or not all(isinstance(issue, str) for issue in result[field])
        for field in ("problems", "warnings")
    ):
        raise ValueError("Invalid training plan response")
    if result.get("ok", True) is not True and not result["problems"]:
        raise ValueError("Training plan validation failed")
    return result
