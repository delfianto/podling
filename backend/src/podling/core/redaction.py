"""Secret redaction utilities for API responses, logs, and errors."""

from __future__ import annotations

import re
from typing import Any

SECRET_KEY_RE = re.compile(
    r"(?:^|_)(?:password|token|secret|api_key|authorization)$",
    re.IGNORECASE,
)


def redact(value: Any, secret: str = "") -> Any:
    """Recursively redact sensitive dictionary keys and exact secret values."""
    if isinstance(value, dict):
        return {
            key: "[redacted]"
            if isinstance(key, str) and SECRET_KEY_RE.search(key)
            else redact(val, secret)
            for key, val in value.items()
        }
    if isinstance(value, list):
        return [redact(item, secret) for item in value]
    if isinstance(value, str) and secret:
        return value.replace(secret, "[redacted]")
    return value
