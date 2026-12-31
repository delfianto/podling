"""Character-LoRA shot-scale/angle audit and paginated caption listing."""

from __future__ import annotations

import re
from pathlib import Path
from typing import Any, Literal

from .captions import MAX_CAPTION_UTF8_BYTES
from .models import DatasetDomainError
from .paths import (
    MAX_DATASET_INSPECTION_IMAGES,
    TRAINING_IMAGE_SUFFIXES,
    paired_sidecar_path,
    resolve_dataset_dir,
)

FramingBucket = Literal["close-up", "upper-body", "full-body", "unspecified-framing"]
AngleBucket = Literal[
    "front", "three-quarter", "profile", "back", "high-low", "unspecified-angle"
]
ShotBalanceBucket = FramingBucket | AngleBucket

VALID_BUCKETS: frozenset[str] = frozenset(
    {
        "close-up",
        "upper-body",
        "full-body",
        "unspecified-framing",
        "front",
        "three-quarter",
        "profile",
        "back",
        "high-low",
        "unspecified-angle",
    }
)

_CLOSE_UP_RE = re.compile(
    r"\b(?:close[\s-]?up|head[\s-]?and[\s-]?shoulders|headshot|extreme close[\s-]?up|portrait crop|tight portrait|face crop)\b",
    re.IGNORECASE,
)
_UPPER_BODY_RE = re.compile(
    r"\b(?:upper[\s-]?body|waist[\s-]?up|bust shot|medium shot|half[\s-]?body|chest[\s-]?up|cowboy shot|thigh[\s-]?up|knees?[\s-]?up)\b",
    re.IGNORECASE,
)
_FULL_BODY_RE = re.compile(
    r"\b(?:full[\s-]?body|full[\s-]?length|head[\s-]?to[\s-]?toe|long shot|wide shot)\b",
    re.IGNORECASE,
)

_FRONT_RE = re.compile(
    r"\b(?:front(?:al)? view|straight[\s-]?on|facing (?:the )?(?:camera|viewer)|looking at (?:the )?viewer)\b",
    re.IGNORECASE,
)
_THREE_QUARTER_RE = re.compile(
    r"\b(?:three[\s-]?quarter|3/4)\s*(?:view|angle|pose|portrait|shot|turn)?\b",
    re.IGNORECASE,
)
_PROFILE_RE = re.compile(
    r"\b(?:side[\s-]?profile|profile view|from(?: the)? side|side view)\b",
    re.IGNORECASE,
)
_BACK_RE = re.compile(
    r"\b(?:from behind|back view|rear view|turned away|over[\s-]?the[\s-]?shoulder)\b",
    re.IGNORECASE,
)
_HIGH_LOW_RE = re.compile(
    r"\b(?:high[\s-]?angle|low[\s-]?angle|from above|from below|bird'?s?[\s-]?eye|worm'?s?[\s-]?eye|dutch angle)\b",
    re.IGNORECASE,
)

CAPTION_PREVIEW_CHARS = 240


def classify_framing(caption: str) -> FramingBucket:
    """Classify shot framing from caption text using the WebUI Shot Balance rules."""
    if _CLOSE_UP_RE.search(caption):
        return "close-up"
    if _UPPER_BODY_RE.search(caption):
        return "upper-body"
    if _FULL_BODY_RE.search(caption):
        return "full-body"
    return "unspecified-framing"


def classify_angles(caption: str) -> list[AngleBucket]:
    """Classify camera/head angles from caption text (one or more hits)."""
    hits: list[AngleBucket] = []
    if _FRONT_RE.search(caption):
        hits.append("front")
    if _THREE_QUARTER_RE.search(caption):
        hits.append("three-quarter")
    if _PROFILE_RE.search(caption):
        hits.append("profile")
    if _BACK_RE.search(caption):
        hits.append("back")
    if _HIGH_LOW_RE.search(caption):
        hits.append("high-low")
    if not hits:
        hits.append("unspecified-angle")
    return hits


def matches_balance_bucket(caption: str, bucket: str) -> bool:
    """Return True when non-empty caption text matches the requested framing/angle bucket."""
    trimmed = caption.strip()
    if not trimmed:
        return False
    if bucket in {"close-up", "upper-body", "full-body", "unspecified-framing"}:
        return classify_framing(trimmed) == bucket
    return bucket in classify_angles(trimmed)


def _read_sidecar_safe(folder: Path, image_name: str) -> tuple[bool, str]:
    sidecar = paired_sidecar_path(folder / image_name)
    if not sidecar.exists() or not sidecar.is_file() or sidecar.is_symlink():
        return False, ""
    try:
        if sidecar.stat().st_size > MAX_CAPTION_UTF8_BYTES:
            return True, ""
        return True, sidecar.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return True, ""


def _list_top_level_images(folder: Path) -> list[Path]:
    images: list[Path] = []
    for path in folder.iterdir():
        if (
            path.is_file()
            and not path.is_symlink()
            and path.suffix.lower() in TRAINING_IMAGE_SUFFIXES
        ):
            images.append(path)
            if len(images) > MAX_DATASET_INSPECTION_IMAGES:
                raise DatasetDomainError(
                    "Dataset exceeds the 10000 image inspection limit"
                )
    images.sort(key=lambda p: p.name)
    return images


def audit_dataset_captions(
    datasets_root: Path,
    dataset: str,
    *,
    include_bucket: str = "",
    match_limit: int = 100,
) -> dict[str, Any]:
    """Audit shot-scale/angle balance, face crops, and caption readiness for Character LoRA."""
    bucket = include_bucket.strip()
    if bucket and bucket not in VALID_BUCKETS:
        raise DatasetDomainError(
            f"Unknown shot balance bucket {bucket!r}; expected one of {sorted(VALID_BUCKETS)}"
        )
    folder = resolve_dataset_dir(datasets_root, dataset)
    images = _list_top_level_images(folder)
    framing = {
        "close_up": 0,
        "upper_body": 0,
        "full_body": 0,
        "unspecified": 0,
    }
    angles = {
        "front": 0,
        "three_quarter": 0,
        "profile": 0,
        "back": 0,
        "high_low": 0,
        "unspecified": 0,
    }
    captioned = 0
    empty_files = 0
    face_crops = 0
    total_chars = 0
    matching_images: list[str] = []

    for img_path in images:
        if img_path.stem.lower().endswith("_face"):
            face_crops += 1
        exists, raw_text = _read_sidecar_safe(folder, img_path.name)
        text = raw_text.strip()
        if exists and not text:
            empty_files += 1
        if not text:
            continue
        captioned += 1
        total_chars += len(text)
        frame = classify_framing(text)
        if frame == "close-up":
            framing["close_up"] += 1
        elif frame == "upper-body":
            framing["upper_body"] += 1
        elif frame == "full-body":
            framing["full_body"] += 1
        else:
            framing["unspecified"] += 1

        for angle in classify_angles(text):
            if angle == "front":
                angles["front"] += 1
            elif angle == "three-quarter":
                angles["three_quarter"] += 1
            elif angle == "profile":
                angles["profile"] += 1
            elif angle == "back":
                angles["back"] += 1
            elif angle == "high-low":
                angles["high_low"] += 1
            else:
                angles["unspecified"] += 1

        if (
            bucket
            and len(matching_images) < match_limit
            and matches_balance_bucket(text, bucket)
        ):
            matching_images.append(img_path.name)

    total = len(images)
    uncaptioned = total - captioned
    close_up_ratio = round(captioned and (framing["close_up"] / captioned), 4)
    avg_chars = round(total_chars / captioned) if captioned else 0
    recommendations: list[dict[str, str]] = []

    if captioned == 0:
        recommendations.append(
            {
                "level": "info",
                "message": "Caption images first to inspect framing and angle balance for Character LoRA training.",
            }
        )
        next_action = f"Call start_caption_job(dataset={dataset!r}, preset='character_lora_dual', wait=True, auto_apply_variant='long') next."
    else:
        if framing["unspecified"] / captioned > 0.25:
            recommendations.append(
                {
                    "level": "warning",
                    "message": (
                        f"{framing['unspecified']} of {captioned} captions omit explicit framing "
                        "(close-up, upper body, or full body). Tagging shot scale prevents face crops from biasing body shots."
                    ),
                }
            )
        if close_up_ratio < 0.15:
            recommendations.append(
                {
                    "level": "info",
                    "message": (
                        f"Close-up ratio is {round(close_up_ratio * 100)}% (sweet spot: 20-45%). "
                        "Consider adding identity face crops via start_dataset_prep(mode='Auto Prep (Face Crops)')."
                    ),
                }
            )
        elif close_up_ratio > 0.55:
            recommendations.append(
                {
                    "level": "warning",
                    "message": (
                        f"Close-up ratio is {round(close_up_ratio * 100)}% (sweet spot: 20-45%). "
                        "Too many headshots can bias default generations away from full-body poses."
                    ),
                }
            )
        else:
            recommendations.append(
                {
                    "level": "ok",
                    "message": f"Close-up ratio ({round(close_up_ratio * 100)}%) is balanced alongside medium/full-body coverage.",
                }
            )
        non_front = (
            angles["three_quarter"]
            + angles["profile"]
            + angles["back"]
            + angles["high_low"]
        )
        if angles["front"] > 0 and non_front == 0:
            recommendations.append(
                {
                    "level": "warning",
                    "message": "Only front-facing angles detected. Add three-quarter, side profile, or back views to avoid front-stare rigidity.",
                }
            )
        if uncaptioned > 0:
            next_action = (
                f"{uncaptioned} image(s) still lack captions. Call start_caption_job(dataset={dataset!r}, wait=True) "
                "or list_captions(filter_mode='uncaptioned') before training."
            )
        else:
            next_action = f"Dataset captions are complete ({captioned}/{total}). Call build_training_config(family='krea2', dataset={dataset!r}) next."

    result: dict[str, Any] = {
        "dataset": dataset,
        "path": str(folder),
        "total_images": total,
        "captioned_images": captioned,
        "uncaptioned_images": uncaptioned,
        "empty_caption_files": empty_files,
        "face_crop_images": face_crops,
        "has_originals_backup": (folder / "originals").is_dir(),
        "avg_caption_chars": avg_chars,
        "framing": framing,
        "angles": angles,
        "close_up_ratio": close_up_ratio,
        "recommendations": recommendations,
        "next_action": next_action,
    }
    if bucket:
        result["bucket"] = bucket
        result["matching_images"] = matching_images
    return result


def list_dataset_captions(
    datasets_root: Path,
    dataset: str,
    *,
    filter_mode: str = "all",
    query: str = "",
    bucket: str = "",
    limit: int = 50,
    offset: int = 0,
) -> dict[str, Any]:
    """Return bounded paginated caption rows with framing/angle tags for small-context agents."""
    if filter_mode not in {"all", "captioned", "uncaptioned", "face_crops"}:
        raise DatasetDomainError(
            "filter_mode must be one of: all, captioned, uncaptioned, face_crops"
        )
    if not 1 <= limit <= 200:
        raise DatasetDomainError("limit must be 1..200")
    if offset < 0:
        raise DatasetDomainError("offset must be >= 0")
    norm_bucket = bucket.strip()
    if norm_bucket and norm_bucket not in VALID_BUCKETS:
        raise DatasetDomainError(
            f"Unknown shot balance bucket {norm_bucket!r}; expected one of {sorted(VALID_BUCKETS)}"
        )

    folder = resolve_dataset_dir(datasets_root, dataset)
    images = _list_top_level_images(folder)
    needle = query.strip().casefold()
    matched: list[dict[str, Any]] = []

    for img_path in images:
        is_face = img_path.stem.lower().endswith("_face")
        if filter_mode == "face_crops" and not is_face:
            continue
        _exists, raw_text = _read_sidecar_safe(folder, img_path.name)
        text = raw_text.strip()
        has_caption = bool(text)
        if filter_mode == "captioned" and not has_caption:
            continue
        if filter_mode == "uncaptioned" and has_caption:
            continue
        if (
            needle
            and needle not in img_path.name.casefold()
            and needle not in text.casefold()
        ):
            continue
        if norm_bucket and not matches_balance_bucket(text, norm_bucket):
            continue
        preview = (
            text[:CAPTION_PREVIEW_CHARS] + "..."
            if len(text) > CAPTION_PREVIEW_CHARS
            else text
        )
        matched.append(
            {
                "image": img_path.name,
                "is_face_crop": is_face,
                "has_caption": has_caption,
                "char_count": len(text),
                "framing": classify_framing(text) if has_caption else None,
                "angles": classify_angles(text) if has_caption else [],
                "caption_preview": preview,
            }
        )

    page = matched[offset : offset + limit]
    remaining = max(0, len(matched) - (offset + len(page)))
    next_action = (
        f"Call list_captions(dataset={dataset!r}, offset={offset + limit}, limit={limit}) for the next {remaining} items."
        if remaining > 0
        else "All matching items returned. Call get_caption(dataset=..., image=...) for full text of any row."
    )
    return {
        "dataset": dataset,
        "total_images": len(images),
        "matched_count": len(matched),
        "offset": offset,
        "limit": limit,
        "items": page,
        "next_action": next_action,
    }
