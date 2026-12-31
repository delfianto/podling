"""ONNX Runtime runner for WD EVA02 v3 and Camie Tagger v2 Danbooru taggers."""

from __future__ import annotations

import csv
import importlib
import json
import threading
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Literal

from PIL import Image, ImageOps

TaggerKind = Literal["wd", "camie"]

KAOMOJI_TAGS: frozenset[str] = frozenset(
    {
        "0_0",
        "(o)_(o)",
        "+_+",
        "+_-",
        "._.",
        "<o>_<o>",
        "<|>_<|>",
        "=_=",
        ">_<",
        "3_3",
        "6_9",
        ">_o",
        "@_@",
        "^_^",
        "o_o",
        "u_u",
        "x_x",
        "|_|",
        "||_||",
    }
)

_IMAGENET_MEAN = (0.485, 0.456, 0.406)
_IMAGENET_STD = (0.229, 0.224, 0.225)


@dataclass(frozen=True)
class OnnxTaggerSpec:
    kind: TaggerKind
    model_path: Path
    tags_path: Path
    threshold: float = 0.35
    max_tags: int = 48
    include_character_tags: bool = False
    replace_underscores: bool = True


@dataclass(frozen=True)
class TaggerVocab:
    names: tuple[str, ...]
    categories: tuple[str, ...]


def _import_runtime_modules() -> tuple[Any, Any]:
    try:
        np_mod = importlib.import_module("numpy")
        ort_mod = importlib.import_module("onnxruntime")
    except ModuleNotFoundError as exc:
        raise RuntimeError(
            "ONNX Runtime is unavailable in this Python environment"
        ) from exc
    return np_mod, ort_mod


def load_tagger_vocab(kind: TaggerKind, tags_path: Path) -> TaggerVocab:
    """Parse tag names and normalized categories from WD CSV or Camie metadata JSON."""
    if not tags_path.is_file():
        raise RuntimeError(f"Tagger vocabulary file not found: {tags_path}")
    if kind == "wd":
        names: list[str] = []
        categories: list[str] = []
        with tags_path.open("r", encoding="utf-8", newline="") as handle:
            reader = csv.DictReader(handle)
            for row in reader:
                name = str(row.get("name") or "").strip()
                cat = str(row.get("category") or "").strip()
                names.append(name)
                if cat == "9":
                    categories.append("rating")
                elif cat == "4":
                    categories.append("character")
                else:
                    categories.append("general")
        return TaggerVocab(names=tuple(names), categories=tuple(categories))

    raw = json.loads(tags_path.read_text(encoding="utf-8"))
    dataset_info = raw.get("dataset_info") if isinstance(raw, dict) else None
    tag_mapping = (
        dataset_info.get("tag_mapping") if isinstance(dataset_info, dict) else None
    )
    if not isinstance(tag_mapping, dict):
        raise TypeError("Camie metadata JSON is missing dataset_info.tag_mapping")
    idx_to_tag = tag_mapping.get("idx_to_tag")
    tag_to_category = tag_mapping.get("tag_to_category")
    if not isinstance(idx_to_tag, dict) or not isinstance(tag_to_category, dict):
        raise TypeError("Camie tag_mapping must contain idx_to_tag and tag_to_category")
    size = len(idx_to_tag)
    names = []
    categories = []
    for idx in range(size):
        tag_name = str(idx_to_tag.get(str(idx)) or "").strip()
        tag_cat = str(tag_to_category.get(tag_name) or "general").strip().lower()
        names.append(tag_name)
        categories.append(tag_cat)
    return TaggerVocab(names=tuple(names), categories=tuple(categories))


def _resolve_target_size(
    kind: TaggerKind, input_shape: Sequence[object] | None
) -> tuple[int, int]:
    default_side = 448 if kind == "wd" else 512
    if not input_shape or len(input_shape) != 4:
        return default_side, default_side
    h_dim = input_shape[1] if kind == "wd" else input_shape[2]
    w_dim = input_shape[2] if kind == "wd" else input_shape[3]
    height = (
        h_dim
        if isinstance(h_dim, int) and not isinstance(h_dim, bool) and h_dim > 0
        else default_side
    )
    width = (
        w_dim
        if isinstance(w_dim, int) and not isinstance(w_dim, bool) and w_dim > 0
        else default_side
    )
    return height, width


def _pad_white_square(image_path: Path, target_h: int, target_w: int) -> Image.Image:
    with Image.open(image_path) as source:
        upright = ImageOps.exif_transpose(source).convert("RGBA")
        flattened = Image.new("RGBA", upright.size, (255, 255, 255, 255))
        rgb = Image.alpha_composite(flattened, upright).convert("RGB")
        src_w, src_h = rgb.size
        if src_w <= 0 or src_h <= 0:
            raise ValueError("Source image has invalid dimensions")
        scale = min(target_w / src_w, target_h / src_h)
        new_w = max(1, round(src_w * scale))
        new_h = max(1, round(src_h * scale))
        resized = rgb.resize((new_w, new_h), Image.Resampling.BICUBIC)
        canvas = Image.new("RGB", (target_w, target_h), (255, 255, 255))
        canvas.paste(resized, ((target_w - new_w) // 2, (target_h - new_h) // 2))
        return canvas


def preprocess_image(
    image_path: Path,
    kind: TaggerKind,
    input_shape: Sequence[object] | None = None,
    *,
    np_module: Any | None = None,
) -> Any:
    """Return a batched float32 tensor formatted for WD (NHWC BGR 0..255) or Camie (NCHW RGB ImageNet)."""
    np = np_module if np_module is not None else importlib.import_module("numpy")
    target_h, target_w = _resolve_target_size(kind, input_shape)
    canvas = _pad_white_square(image_path, target_h, target_w)
    arr = np.asarray(canvas, dtype=np.float32)
    if kind == "wd":
        # WD EVA02 v3 expects [1, H, W, 3] BGR float32 in 0..255.
        bgr = arr[:, :, ::-1].copy()
        return np.expand_dims(bgr, axis=0)
    # Camie v2 expects [1, 3, H, W] RGB float32 normalized with ImageNet stats.
    rgb = arr / 255.0
    mean = np.asarray(_IMAGENET_MEAN, dtype=np.float32).reshape((1, 1, 3))
    std = np.asarray(_IMAGENET_STD, dtype=np.float32).reshape((1, 1, 3))
    normalized = (rgb - mean) / std
    nchw = np.transpose(normalized, (2, 0, 1))
    return np.expand_dims(np.ascontiguousarray(nchw), axis=0)


def format_tag_scores(
    scores: Sequence[float],
    vocab: TaggerVocab,
    *,
    kind: TaggerKind,
    threshold: float = 0.35,
    max_tags: int = 48,
    include_character_tags: bool = False,
    replace_underscores: bool = True,
) -> str:
    """Filter, rank, normalize, and comma-join predicted Danbooru tags."""
    candidates: list[tuple[float, str]] = []
    limit = min(len(scores), len(vocab.names))
    for idx in range(limit):
        raw_name = vocab.names[idx]
        if not raw_name:
            continue
        category = vocab.categories[idx]
        if kind == "wd":
            if category == "rating":
                continue
            if category == "character" and not include_character_tags:
                continue
        else:
            if category == "character":
                if not include_character_tags:
                    continue
            elif category != "general":
                continue
        prob = float(scores[idx])
        if prob < threshold:
            continue
        candidates.append((prob, raw_name))

    candidates.sort(key=lambda item: (-item[0], item[1]))
    selected = candidates[:max_tags]
    formatted: list[str] = []
    for _, tag in selected:
        if replace_underscores and tag not in KAOMOJI_TAGS:
            formatted.append(tag.replace("_", " "))
        else:
            formatted.append(tag)
    return ", ".join(formatted)


def _scores_from_outputs(
    kind: TaggerKind, outputs: Sequence[Any], np_module: Any
) -> list[float]:
    if not outputs:
        raise ValueError("ONNX tagger returned no outputs")
    if kind == "camie":
        # Camie exports (initial_predictions, refined_predictions, selected_candidates) as logits.
        logits_batch = outputs[1] if len(outputs) >= 2 else outputs[0]
        logits = np_module.asarray(logits_batch[0], dtype=np_module.float32)
        clipped = np_module.clip(logits, -40.0, 40.0)
        probs = 1.0 / (1.0 + np_module.exp(-clipped))
        return [float(v) for v in probs.tolist()]
    # WD EVA02 v3 already outputs sigmoid probabilities in [0, 1].
    probs = np_module.asarray(outputs[0][0], dtype=np_module.float32)
    return [float(v) for v in probs.tolist()]


class OnnxTaggerCache:
    """Thread-safe lazy cache for ONNX Runtime tagger sessions and vocabularies."""

    def __init__(
        self,
        *,
        session_factory: Callable[[Path], Any] | None = None,
        np_module: Any | None = None,
    ) -> None:
        self._lock = threading.Lock()
        self._cache: dict[tuple[TaggerKind, Path, Path], tuple[Any, TaggerVocab]] = {}
        self._session_factory = session_factory
        self._np_module = np_module

    def _get_entry(self, spec: OnnxTaggerSpec) -> tuple[Any, TaggerVocab, Any]:
        key = (spec.kind, spec.model_path.resolve(), spec.tags_path.resolve())
        if self._session_factory is not None:
            np_mod = (
                self._np_module
                if self._np_module is not None
                else importlib.import_module("numpy")
            )
            with self._lock:
                entry = self._cache.get(key)
                if entry is None:
                    if not spec.model_path.is_file():
                        raise RuntimeError(
                            f"ONNX tagger model not found: {spec.model_path}"
                        )
                    vocab = load_tagger_vocab(spec.kind, spec.tags_path)
                    session = self._session_factory(spec.model_path)
                    entry = (session, vocab)
                    self._cache[key] = entry
                return entry[0], entry[1], np_mod

        np_mod, ort_mod = _import_runtime_modules()
        with self._lock:
            entry = self._cache.get(key)
            if entry is None:
                if not spec.model_path.is_file():
                    raise RuntimeError(
                        f"ONNX tagger model not found: {spec.model_path}"
                    )
                vocab = load_tagger_vocab(spec.kind, spec.tags_path)
                session = ort_mod.InferenceSession(
                    str(spec.model_path), providers=["CPUExecutionProvider"]
                )
                entry = (session, vocab)
                self._cache[key] = entry
            return entry[0], entry[1], np_mod

    def tag_image(self, image_path: Path, spec: OnnxTaggerSpec) -> str:
        """Run ONNX tagging on one image path and return comma-separated Danbooru tags."""
        session, vocab, np_mod = self._get_entry(spec)
        inputs = session.get_inputs()
        if not inputs:
            raise ValueError("ONNX tagger session defines no inputs")
        input_meta = inputs[0]
        tensor = preprocess_image(
            image_path,
            spec.kind,
            getattr(input_meta, "shape", None),
            np_module=np_mod,
        )
        outputs = session.run(None, {input_meta.name: tensor})
        scores = _scores_from_outputs(spec.kind, outputs, np_mod)
        tags = format_tag_scores(
            scores,
            vocab,
            kind=spec.kind,
            threshold=spec.threshold,
            max_tags=spec.max_tags,
            include_character_tags=spec.include_character_tags,
            replace_underscores=spec.replace_underscores,
        )
        if not tags:
            raise ValueError("ONNX tagger returned no tags above threshold")
        return tags

    def unload_all(self) -> None:
        """Drop all cached ONNX sessions to release memory."""
        with self._lock:
            self._cache.clear()
