"""Canonical checkpoint evaluation prompts unified by subject type and model family."""

from __future__ import annotations

from typing import Literal

SubjectType = Literal["female", "male"]

_SUBJECT_NOUN: dict[SubjectType, str] = {
    "female": "woman",
    "male": "man",
}

_CASUAL_OUTFIT: dict[SubjectType, str] = {
    "female": "a fitted white t-shirt and dark jeans",
    "male": "a crisp white crew-neck t-shirt and dark jeans",
}

_SMART_OUTFIT: dict[SubjectType, str] = {
    "female": "a tailored navy blazer over a simple cream top",
    "male": "a tailored charcoal blazer over a plain white shirt",
}

_EVENING_OUTFIT: dict[SubjectType, str] = {
    "female": "a minimalist black knit sweater",
    "male": "a minimalist black crewneck sweater",
}


def build_sample_prompts(
    family: str,
    trigger: str,
    *,
    subject_type: SubjectType = "female",
) -> list[str]:
    """Return 4 standardized checkpoint evaluation prompts tailored to ``family``."""
    fam = family.strip().lower()
    tok = trigger.strip()
    prefix = f"{tok}, " if tok else ""
    noun = _SUBJECT_NOUN[subject_type]
    casual = _CASUAL_OUTFIT[subject_type]
    smart = _SMART_OUTFIT[subject_type]
    evening = _EVENING_OUTFIT[subject_type]

    if fam == "moss_image":
        # MOSS-Image prefers multi-sentence descriptions covering framing, light, background, and detail.
        return [
            (
                f"{prefix}Close-up portrait, front view of a young {noun} facing the camera with a calm, "
                "natural neutral expression and direct eye contact. Soft diffused daylight from the front "
                "highlights natural skin texture and subtle catchlights in the eyes. Plain neutral light-grey "
                "studio background with shallow depth of field and crisp facial detail."
            ),
            (
                f"{prefix}Head-and-shoulders three-quarter portrait of a young {noun} wearing {smart}, "
                "with a gentle, relaxed smile. Natural window light illuminates one side of the face while "
                "leaving soft shadows on the other. Set inside a bright modern interior with a softly "
                "blurred background and clean photographic framing."
            ),
            (
                f"{prefix}Full-body shot of a young {noun} wearing {casual}, standing casually on a city "
                "sidewalk during overcast afternoon daylight. Relaxed natural posture with hands at ease, "
                "even outdoor lighting without harsh shadows. Realistic urban street background softly "
                "receding into depth."
            ),
            (
                f"{prefix}Upper-body side-profile shot of a young {noun} wearing {evening}, glancing "
                "thoughtfully toward warm late-afternoon sunlight. Golden-hour rim light outlines the hair, "
                "jawline, and shoulder against a muted dark indoor background. Natural film-like contrast "
                "with clean detail and realistic textures."
            ),
        ]

    if fam == "anima":
        return [
            f"{prefix}close-up portrait, front view, 1{noun}, neutral expression, looking at viewer, soft diffused lighting, plain light grey background, clean detailed face",
            f"{prefix}upper body, three-quarter view, 1{noun}, {smart}, slight smile, looking at viewer, natural window light, bright indoor background",
            f"{prefix}full body, front view, standing, 1{noun}, {casual}, relaxed pose, overcast daylight, city street background",
            f"{prefix}upper body, side profile, 1{noun}, {evening}, warm golden hour rim lighting, dark muted indoor background",
        ]

    if fam == "sdxl":
        return [
            f"{prefix}close-up portrait photo, front view, a young {noun} with a neutral expression looking at the camera, soft diffused daylight, plain light-grey studio backdrop, sharp focus, natural skin texture",
            f"{prefix}head-and-shoulders three-quarter portrait photo of a young {noun} wearing {smart}, slight relaxed smile, natural window light, softly blurred bright modern room",
            f"{prefix}full-body candid photo of a young {noun} wearing {casual}, standing naturally on an overcast city sidewalk, even daylight, realistic background depth",
            f"{prefix}upper-body side-profile photo of a young {noun} wearing {evening}, warm golden-hour rim light against a dark indoor background, natural contrast",
        ]

    # Default / krea2: crisp, concise natural language matching our caption style.
    return [
        f"{prefix}Close-up portrait, front view. A young {noun} looking directly at the camera with a calm neutral expression. Soft diffused daylight, plain light-grey background, natural skin texture.",
        f"{prefix}Head-and-shoulders portrait, three-quarter view. A young {noun} wearing {smart} with a gentle relaxed smile. Soft window light in a bright softly blurred interior.",
        f"{prefix}Full-body shot, front view. A young {noun} wearing {casual}, standing casually on a city sidewalk in overcast afternoon daylight. Natural posture and realistic street background.",
        f"{prefix}Upper-body shot, side profile. A young {noun} wearing {evening}, lit by warm golden-hour rim light against a muted dark indoor background. Natural contrast and realistic texture.",
    ]
