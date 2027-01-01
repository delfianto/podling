"""Dataset-level operations: audit, copy, flatten, convert, dedupe, and rename."""

from .audit import audit_dataset
from .convert import convert_avif_to_png, convert_images
from .copy import copy_to_dataset
from .dedupe import dedupe_dataset
from .flatten import flatten_dataset
from .rename import rename_dataset, validate_naming_pattern

__all__ = [
    "audit_dataset",
    "convert_avif_to_png",
    "convert_images",
    "copy_to_dataset",
    "dedupe_dataset",
    "flatten_dataset",
    "rename_dataset",
    "validate_naming_pattern",
]
