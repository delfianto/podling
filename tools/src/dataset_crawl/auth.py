"""Shared location/loading for gitignored per-domain auth cookie files."""

from __future__ import annotations

import json
from pathlib import Path

from dataset_core.paths import DatasetPrepError

_TOOLS_ROOT = Path(__file__).resolve().parents[2]
AUTH_DIR = _TOOLS_ROOT / "auth"


def resolve_auth_cookie_file(service: str, explicit_path: str = "") -> Path | None:
    """Return an explicit auth cookie path or `<tools>/auth/<service>.json`."""
    cleaned = explicit_path.strip()
    if cleaned:
        path = Path(cleaned).expanduser()
        if not path.is_absolute():
            candidate = (_TOOLS_ROOT / path).resolve()
            if candidate.exists():
                path = candidate
            else:
                path = (AUTH_DIR / path).resolve()
        return path
    default = AUTH_DIR / f"{service}.json"
    return default if default.is_file() else None


def load_auth_cookies(
    service: str,
    explicit_path: str = "",
    *,
    domain: str = "",
) -> dict[str, str]:
    """Load JSON/Netscape cookies for a service from `tools/auth/<service>.json`."""
    path = resolve_auth_cookie_file(service, explicit_path)
    if path is None:
        return {}
    if not path.is_file():
        raise DatasetPrepError(f"Auth cookie file not found: {path}")
    text = path.read_text(encoding="utf-8", errors="replace")
    cookies: dict[str, str] = {}
    if path.suffix.lower() == ".json":
        try:
            parsed: object = json.loads(text)
        except json.JSONDecodeError as exc:
            raise DatasetPrepError(f"Invalid auth cookie JSON {path}: {exc}") from exc
        entries: object
        if isinstance(parsed, list):
            entries = parsed
        elif isinstance(parsed, dict):
            entries = parsed.get("cookies")
        else:
            entries = None
        if isinstance(entries, list):
            for entry in entries:
                if not isinstance(entry, dict):
                    continue
                name = str(entry.get("name") or "")
                value = str(entry.get("value") or "")
                entry_domain = str(entry.get("domain") or "")
                if not name:
                    continue
                if domain and domain not in entry_domain:
                    continue
                cookies[name] = value
        return cookies
    for raw_line in text.splitlines():
        line = raw_line.strip()
        if not line:
            continue
        if line.startswith("#HttpOnly_"):
            line = line[len("#HttpOnly_") :]
        elif line.startswith("#"):
            continue
        parts = line.split("\t")
        if len(parts) < 7:
            continue
        entry_domain, name, value = parts[0], parts[5], parts[6]
        if not name or (domain and domain not in entry_domain):
            continue
        cookies[name] = value
    return cookies
