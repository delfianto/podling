"""Transport-independent draft validation, family allowlist, and plan normalization."""

from __future__ import annotations

import json
import re
from collections.abc import Mapping
from collections.abc import Set as AbstractSet
from pathlib import Path
from typing import Any

from .models import (
    UNCERTAIN_MUTATION_MESSAGE,
    MutationOutcome,
    MutationOutcomeKind,
    NormalizedPlanResult,
    TrainingPlanRequest,
    TrainingValidationError,
)

LORA_NAME_RE = re.compile(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}")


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


def validate_dataset_folder(image_folder: str, datasets_root: Path) -> Path:
    """Ensure ``image_folder`` is an existing strict descendant of ``datasets_root``."""
    datasets = datasets_root.resolve()
    folder = Path(image_folder).resolve()
    if not folder.is_relative_to(datasets) or folder == datasets or not folder.is_dir():
        raise TrainingValidationError(
            "Training images must be an existing folder below /datasets"
        )
    return folder


def validate_lora_name(values: Mapping[str, Any]) -> str:
    """Require a valid LoRA output name matching the safe filename pattern."""
    raw = values.get("LORA_NAME")
    if not raw or not LORA_NAME_RE.fullmatch(str(raw)):
        raise TrainingValidationError(
            "Supply a LoRA name starting with a letter/digit and containing only letters, digits, _, . or -"
        )
    return str(raw)


def validate_output_dir(values: Mapping[str, Any], output_root: Path) -> Path:
    """Ensure ``LORA_OUTPUT_DIR`` stays confined to ``output_root``."""
    out = Path(
        str(values.get("LORA_OUTPUT_DIR") or "/workspace/output_loras")
    ).resolve()
    resolved_root = output_root.resolve()
    if not out.is_relative_to(resolved_root):
        raise TrainingValidationError(
            "Training outputs must stay within the Fizgig output root"
        )
    return out


def validate_no_internal_controls(values: Mapping[str, Any]) -> None:
    """Reject internal ``__*`` run-control fields inside a training draft."""
    if any(str(k).startswith("__") for k in values):
        raise TrainingValidationError("Internal run-control fields cannot be supplied")


def validate_no_credentials(values: Mapping[str, Any], secret: str) -> None:
    """Reject drafts embedding the configured service credential."""
    if secret and secret in json.dumps(values):
        raise TrainingValidationError("Configuration must not contain credentials")


def extract_family_allowed_keys(
    schema_payload: Mapping[str, Any], family: str
) -> set[str]:
    """Collect allowed form keys (including composite ``parts``) excluding ``__*`` controls."""
    desc = next(
        (f for f in schema_payload.get("families", []) if f.get("key") == family),
        None,
    )
    if desc is None:
        raise TrainingValidationError("Unknown Fizgig family; read get_family first")
    allowed: set[str] = set()
    for section in desc["form"]["sections"]:
        for row in section["rows"]:
            if not row:
                continue
            key = row.get("key")
            if isinstance(key, str) and not key.startswith("__"):
                allowed.add(key)
            for part in row.get("parts") or ():
                if isinstance(part, Mapping):
                    part_key = part.get("key")
                    if isinstance(part_key, str) and not part_key.startswith("__"):
                        allowed.add(part_key)
    return allowed


def validate_family_field_allowlist(
    values: Mapping[str, Any], allowed_keys: AbstractSet[str]
) -> None:
    """Reject keys outside the selected family's schema allowlist."""
    if set(values) - allowed_keys:
        raise TrainingValidationError(
            "Configuration contains fields outside the selected family's form"
        )


def validate_training_draft(
    request: TrainingPlanRequest,
    *,
    datasets_root: Path,
    output_root: Path,
    secret: str = "",
) -> Path:
    """Run local draft validation checks before making any upstream network call."""
    folder = validate_dataset_folder(request.image_folder, datasets_root)
    validate_lora_name(request.values)
    validate_output_dir(request.values, output_root)
    validate_no_internal_controls(request.values)
    validate_no_credentials(request.values, secret)
    return folder


def classify_mutation_response(
    *,
    status_code: int | None,
    raw_body: bytes | None = None,
    transport_failed: bool = False,
) -> MutationOutcome:
    """Classify a post-dispatch mutation response as success, rejection, or uncertain."""
    if transport_failed or status_code is None or status_code in {502, 504}:
        return MutationOutcome(
            kind=MutationOutcomeKind.UNCERTAIN,
            message=UNCERTAIN_MUTATION_MESSAGE,
            http_status=status_code or 502,
        )

    parsed: Any = None
    valid_json_dict = False
    if raw_body:
        try:
            parsed = json.loads(raw_body)
            valid_json_dict = isinstance(parsed, dict)
        except (ValueError, UnicodeError):
            valid_json_dict = False

    if status_code == 200:
        if not valid_json_dict:
            return MutationOutcome(
                kind=MutationOutcomeKind.UNCERTAIN,
                message=UNCERTAIN_MUTATION_MESSAGE,
                http_status=502,
            )
        if parsed.get("error") or parsed.get("ok") is False:
            return MutationOutcome(
                kind=MutationOutcomeKind.REJECTION,
                payload=parsed,
                message=str(
                    parsed.get("error") or "Training request rejected by the worker."
                ),
                http_status=200,
            )
        return MutationOutcome(
            kind=MutationOutcomeKind.SUCCESS,
            payload=parsed,
            http_status=200,
        )

    if valid_json_dict and parsed.get("error"):
        return MutationOutcome(
            kind=MutationOutcomeKind.REJECTION,
            payload=parsed,
            message=str(parsed["error"]),
            http_status=status_code,
        )
    if 400 <= status_code < 500:
        return MutationOutcome(
            kind=MutationOutcomeKind.REJECTION,
            payload=parsed if valid_json_dict else None,
            message=f"HTTP {status_code}",
            http_status=status_code,
        )
    return MutationOutcome(
        kind=MutationOutcomeKind.UNCERTAIN,
        message=UNCERTAIN_MUTATION_MESSAGE,
        http_status=status_code,
    )
