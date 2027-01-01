"""Local host-side dataset preparation tooling for Podling/Fizgig."""

from dataset_core.config import PrepConfig, load_config
from dataset_core.paths import DatasetPrepError

from .dataset.audit import audit_dataset
from .dataset.convert import convert_avif_to_png, convert_images
from .dataset.copy import copy_to_dataset
from .dataset.dedupe import dedupe_dataset
from .dataset.flatten import flatten_dataset
from .dataset.rename import rename_dataset
from .face.detection import ScrfdFaceDetector, filter_faces
from .media.archives import extract_comic_archive
from .media.video import extract_video_frames, probe_video

__all__ = [
    "DatasetPrepError",
    "PrepConfig",
    "ScrfdFaceDetector",
    "audit_dataset",
    "convert_avif_to_png",
    "convert_images",
    "copy_to_dataset",
    "dedupe_dataset",
    "extract_comic_archive",
    "extract_video_frames",
    "filter_faces",
    "flatten_dataset",
    "load_config",
    "probe_video",
    "rename_dataset",
]
