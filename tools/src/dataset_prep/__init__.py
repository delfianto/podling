"""Local host-side dataset preparation tooling for Podling/Fizgig."""

from .archives import extract_comic_archive
from .audit import audit_dataset
from .config import PrepConfig, load_config
from .convert import convert_avif_to_png, convert_images
from .copy import copy_to_dataset
from .face import ScrfdFaceDetector, filter_faces
from .flatten import flatten_dataset
from .paths import DatasetPrepError
from .rename import rename_dataset
from .video import extract_video_frames, probe_video

__all__ = [
    "DatasetPrepError",
    "PrepConfig",
    "ScrfdFaceDetector",
    "audit_dataset",
    "convert_avif_to_png",
    "convert_images",
    "copy_to_dataset",
    "extract_comic_archive",
    "extract_video_frames",
    "filter_faces",
    "flatten_dataset",
    "load_config",
    "probe_video",
    "rename_dataset",
]
