"""Local ONNX SCRFD face detection and dataset face filtering."""

from .detection import (
    FaceDetectorProtocol,
    ScrfdFaceDetector,
    decode_scrfd_outputs,
    evaluate_face_presence,
    filter_faces,
    resolve_face_model_path,
)

__all__ = [
    "FaceDetectorProtocol",
    "ScrfdFaceDetector",
    "decode_scrfd_outputs",
    "evaluate_face_presence",
    "filter_faces",
    "resolve_face_model_path",
]
