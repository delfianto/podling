"""Compatibility re-exports of stateless browser session helpers."""

from podling.integrations.fizgig.authentication import append_upstream_cookies
from podling.integrations.fizgig.authentication import (
    forwarded_browser_headers as forwarded_headers,
)
from podling.integrations.fizgig.authentication import (
    send_stateless_browser_request as send_stateless,
)
from podling.integrations.fizgig.schemas import TOKEN_META_RE

__all__ = [
    "TOKEN_META_RE",
    "append_upstream_cookies",
    "forwarded_headers",
    "send_stateless",
]
