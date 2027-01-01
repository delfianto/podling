"""Schema-validated TOML checkpoint sample prompts with user override support."""

from __future__ import annotations

import argparse
import string
import sys
import tomllib
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator

from podling.core.settings import load_backend_config

SubjectType = Literal["female", "male"]

_ALLOWED_PLACEHOLDERS = frozenset({"prefix", "trigger", "subject"})
_SUBJECT_NOUN: dict[SubjectType, str] = {
    "female": "woman",
    "male": "man",
}
_DEFAULT_PROMPTS_PATH = (
    Path(__file__).resolve().parents[5] / "config" / "training" / "sample_prompts.toml"
)


def _validate_prompt_list(prompts: list[str], field_label: str) -> list[str]:
    if not prompts:
        raise ValueError(f"{field_label} must contain at least one prompt")
    formatter = string.Formatter()
    cleaned: list[str] = []
    for idx, raw in enumerate(prompts):
        text = raw.strip()
        if not text:
            raise ValueError(f"{field_label}[{idx}] must not be empty")
        if len(text) > 2000:
            raise ValueError(f"{field_label}[{idx}] exceeds 2000 characters")
        for _, field_name, _, _ in formatter.parse(text):
            if field_name is not None and field_name not in _ALLOWED_PLACEHOLDERS:
                raise ValueError(
                    f"{field_label}[{idx}] uses unknown placeholder '{{{field_name}}}'; "
                    f"allowed: {', '.join(sorted(_ALLOWED_PLACEHOLDERS))}"
                )
        cleaned.append(text)
    return cleaned


class SubjectPrompts(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    female: list[str] | None = None
    male: list[str] | None = None

    @field_validator("female", "male")
    @classmethod
    def _check_prompts(cls, value: list[str] | None, info: object) -> list[str] | None:
        if value is None:
            return None
        field_name = getattr(info, "field_name", "prompts")
        return _validate_prompt_list(value, str(field_name))


class SamplePromptsConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)

    version: Literal[1] = 1
    defaults: SubjectPrompts | None = None
    families: dict[str, SubjectPrompts] = Field(default_factory=dict)


def _read_toml_config(path: Path) -> SamplePromptsConfig:
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as exc:
        raise ValueError(f"Invalid TOML in {path}: {exc}") from exc
    try:
        return SamplePromptsConfig.model_validate(raw)
    except ValidationError as exc:
        raise ValueError(f"Invalid sample prompts schema in {path}: {exc}") from exc


def resolve_user_override_path(override_path: Path | None = None) -> Path | None:
    if override_path is not None:
        return override_path
    cfg_path = load_backend_config().paths.sample_prompts_path.strip()
    if cfg_path:
        return Path(cfg_path)
    candidate = Path.home() / ".config" / "podling" / "sample_prompts.toml"
    return candidate if candidate.is_file() else None


def load_sample_prompts_config(
    *,
    default_path: Path = _DEFAULT_PROMPTS_PATH,
    override_path: Path | None = None,
) -> SamplePromptsConfig:
    """Load shipped SFW defaults and merge an optional user TOML override."""
    base = _read_toml_config(default_path)
    if base.defaults is None or not base.defaults.female or not base.defaults.male:
        raise ValueError(
            f"Default sample prompts file {default_path} must define non-empty [defaults] female and male lists"
        )

    user_file = resolve_user_override_path(override_path)
    if user_file is None or not user_file.is_file():
        return base

    override = _read_toml_config(user_file)
    merged_defaults = SubjectPrompts(
        female=(
            override.defaults.female
            if override.defaults and override.defaults.female
            else base.defaults.female
        ),
        male=(
            override.defaults.male
            if override.defaults and override.defaults.male
            else base.defaults.male
        ),
    )
    merged_families: dict[str, SubjectPrompts] = {
        key: val.model_copy(deep=True) for key, val in base.families.items()
    }
    for fam_key, fam_override in override.families.items():
        existing = merged_families.get(fam_key)
        merged_families[fam_key] = SubjectPrompts(
            female=fam_override.female
            if fam_override.female is not None
            else (existing.female if existing else None),
            male=fam_override.male
            if fam_override.male is not None
            else (existing.male if existing else None),
        )
    return SamplePromptsConfig(
        version=1,
        defaults=merged_defaults,
        families=merged_families,
    )


def build_sample_prompts(
    family: str,
    trigger: str,
    *,
    subject_type: SubjectType = "female",
    override_path: Path | None = None,
) -> list[str]:
    """Return standardized checkpoint evaluation prompts tailored to ``family``."""
    config = load_sample_prompts_config(override_path=override_path)
    fam = family.strip().lower()
    fam_prompts = config.families.get(fam)
    templates = getattr(fam_prompts, subject_type) if fam_prompts is not None else None
    if templates is None:
        assert config.defaults is not None
        templates = getattr(config.defaults, subject_type)
    assert templates is not None

    tok = trigger.strip()
    prefix = f"{tok}, " if tok else ""
    subject = _SUBJECT_NOUN[subject_type]
    return [
        tmpl.format(prefix=prefix, trigger=tok, subject=subject) for tmpl in templates
    ]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        description="Validate a Podling sample_prompts.toml file."
    )
    parser.add_argument(
        "--validate",
        required=True,
        type=Path,
        help="Path to a sample_prompts.toml override file to validate.",
    )
    args = parser.parse_args(argv)
    if not args.validate.is_file():
        print(f"ERROR: file not found: {args.validate}", file=sys.stderr)
        return 1
    try:
        cfg = _read_toml_config(args.validate)
    except ValueError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    print(
        f"OK: {args.validate} (version={cfg.version}, families={sorted(cfg.families.keys())})"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
