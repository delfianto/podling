"""Deterministic training hyperparameter recommendations per family and dataset size."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal

TrainingGoal = Literal["character", "style", "concept"]


@dataclass(frozen=True)
class FamilyBudget:
    target_steps: dict[TrainingGoal, int]
    lr: dict[TrainingGoal, float]
    large_dataset_lr_scale: float
    min_dim: int
    rich_dim: int
    recommended_megapixels: float
    high_res_megapixels: float
    preferred_preset_tokens: tuple[str, ...]
    optimizer_note: str


_DEFAULT_BUDGET = FamilyBudget(
    target_steps={"character": 2000, "style": 2400, "concept": 1800},
    lr={"character": 1e-4, "style": 8e-5, "concept": 1e-4},
    large_dataset_lr_scale=0.85,
    min_dim=16,
    rich_dim=32,
    recommended_megapixels=0.5,
    high_res_megapixels=1.0,
    preferred_preset_tokens=("standard",),
    optimizer_note="Keep learning rate conservative and save intermediate epochs.",
)

_FAMILY_BUDGETS: dict[str, FamilyBudget] = {
    "krea2": FamilyBudget(
        target_steps={"character": 2100, "style": 2600, "concept": 1800},
        lr={"character": 1e-4, "style": 5e-5, "concept": 1e-4},
        large_dataset_lr_scale=0.9,
        min_dim=16,
        rich_dim=32,
        recommended_megapixels=0.5,
        high_res_megapixels=1.0,
        preferred_preset_tokens=("standard",),
        optimizer_note=(
            "Train on Krea 2 RAW (undistilled); infer on Turbo. Avoid high LR (>2e-4) "
            "or aggressive adaptive optimizers (e.g. Prodigy) that overcook skin textures."
        ),
    ),
    "sdxl": FamilyBudget(
        target_steps={"character": 2000, "style": 2500, "concept": 1800},
        lr={"character": 1e-4, "style": 8e-5, "concept": 1e-4},
        large_dataset_lr_scale=0.85,
        min_dim=16,
        rich_dim=32,
        recommended_megapixels=1.0,
        high_res_megapixels=1.0,
        preferred_preset_tokens=("standard",),
        optimizer_note="Prefer 1.0 MP buckets for crisp facial likeness on SDXL.",
    ),
    "anima": FamilyBudget(
        target_steps={"character": 1800, "style": 2200, "concept": 1600},
        lr={"character": 1e-4, "style": 7e-5, "concept": 1e-4},
        large_dataset_lr_scale=0.85,
        min_dim=16,
        rich_dim=32,
        recommended_megapixels=0.5,
        high_res_megapixels=1.0,
        preferred_preset_tokens=("standard",),
        optimizer_note="Inspect intermediate checkpoints early to prevent over-saturation.",
    ),
    "moss_image": FamilyBudget(
        target_steps={"character": 2000, "style": 2500, "concept": 1800},
        lr={"character": 1e-4, "style": 7e-5, "concept": 1e-4},
        large_dataset_lr_scale=0.85,
        min_dim=16,
        rich_dim=32,
        recommended_megapixels=0.5,
        high_res_megapixels=1.0,
        preferred_preset_tokens=("standard",),
        optimizer_note="Train on MOSS-Image Base BF16; use SFT/INT8 for fast previews.",
    ),
}


def recommend_training_params(
    *,
    family: str,
    image_count: int,
    goal: TrainingGoal = "character",
    face_crop_count: int = 0,
    batch_size: int = 1,
    gradient_accumulation: int = 1,
    max_epochs_cap: int = 64,
    prefer_high_res: bool = False,
) -> dict[str, Any]:
    """Compute safe, deterministic LoRA training overrides and rationale for a dataset."""
    if image_count <= 0:
        raise ValueError("image_count must be positive")
    if batch_size <= 0 or gradient_accumulation <= 0:
        raise ValueError("batch_size and gradient_accumulation must be positive")

    fam_key = family.strip().lower()
    budget = _FAMILY_BUDGETS.get(fam_key, _DEFAULT_BUDGET)
    effective_batch = batch_size * gradient_accumulation
    steps_per_epoch = max(1, image_count / effective_batch)

    target_steps = budget.target_steps[goal]
    if image_count >= 500:
        target_steps = int(target_steps * 1.1)

    raw_epochs = round(target_steps / steps_per_epoch)
    epochs = max(2, min(max_epochs_cap, raw_epochs))
    estimated_steps = round(epochs * steps_per_epoch)

    save_every = 1 if epochs <= 6 else max(1, round(epochs / 4))
    checkpoint_count = max(1, epochs // save_every)

    base_lr = budget.lr[goal]
    if image_count >= 500 and fam_key != "krea2":
        lr = round(base_lr * budget.large_dataset_lr_scale, 7)
    else:
        lr = base_lr

    face_ratio = max(0.0, min(1.0, face_crop_count / image_count))
    use_rich_dim = goal == "style" or image_count >= 120 or face_ratio >= 0.25
    dim = budget.rich_dim if use_rich_dim else budget.min_dim
    megapixels = (
        budget.high_res_megapixels
        if (prefer_high_res or (face_ratio >= 0.25 and fam_key == "sdxl"))
        else budget.recommended_megapixels
    )

    rationale = [
        (
            f"Target ~{target_steps} steps for {fam_key} {goal} LoRA with {image_count} images "
            f"(effective batch {effective_batch}) -> {epochs} epochs (~{estimated_steps} steps)."
        ),
        (
            f"Save every {save_every} epoch(s) (~{checkpoint_count} checkpoints) to catch peak "
            "likeness before skin/background overcooking."
        ),
        (
            f"Network rank/alpha {dim}/{dim} chosen for "
            f"{'large/multi-angle dataset' if use_rich_dim else 'compact focused dataset'}"
            + (
                f" ({round(face_ratio * 100)}% face crops)."
                if face_crop_count > 0
                else "."
            )
        ),
        f"Learning rate {lr:g}; resolution {megapixels:g} MP.",
        budget.optimizer_note,
    ]
    if image_count >= 400 and fam_key == "krea2":
        rationale.append(
            "Warning: Fizgig's default Krea 2 Standard preset sets MAX_TRAIN_EPOCHS=64 "
            f"({64 * image_count:,} steps on this dataset); overriding to {epochs} prevents severe overcooking."
        )

    return {
        "family": fam_key,
        "goal": goal,
        "image_count": image_count,
        "face_crop_count": face_crop_count,
        "effective_batch": effective_batch,
        "estimated_steps": estimated_steps,
        "recommended_preset_hint": budget.preferred_preset_tokens[0],
        "overrides": {
            "MAX_TRAIN_EPOCHS": epochs,
            "SAVE_EVERY_N_EPOCHS": save_every,
            "NETWORK_DIM": dim,
            "NETWORK_ALPHA": dim,
            "LEARNING_RATE": lr,
            "DATASET_MEGAPIXELS": f"{megapixels:g}",
            "GRADIENT_ACCUMULATION": gradient_accumulation,
        },
        "rationale": rationale,
    }
