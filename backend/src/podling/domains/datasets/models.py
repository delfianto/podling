"""Transport-independent models and errors for dataset inspection and caption I/O."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from podling.core.errors import PodlingError


class DatasetDomainError(PodlingError):
    """Raised on dataset path escape, missing image, cap violation, or bad UTF-8."""


@dataclass(frozen=True)
class DatasetInspection:
    dataset: str
    path: str
    images: tuple[str, ...]
    captioned: int

    def to_dict(self) -> dict[str, Any]:
        return {
            "dataset": self.dataset,
            "path": self.path,
            "images": list(self.images),
            "captioned": self.captioned,
        }


@dataclass(frozen=True)
class CaptionReadResult:
    caption: str
    exists: bool

    def to_dict(self) -> dict[str, Any]:
        return {"caption": self.caption, "exists": self.exists}
