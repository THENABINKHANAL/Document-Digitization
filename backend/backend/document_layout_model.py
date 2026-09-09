import os
import sys
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace

from django.conf import settings
from PIL import Image as PilImage


MODEL_CLASS_NAMES = {
    "text": "Text",
    "table": "Table",
    "figure": "Figure",
}


@dataclass(frozen=True)
class LayoutInferenceResult:
    blocks: list
    orientation_degrees: int
    orientation_probabilities: tuple


def rotate_image_to_upright(image_path, orientation_degrees):
    """Undo a clockwise orientation class using Pillow's counterclockwise angle."""
    if orientation_degrees not in (0, 90, 180, 270):
        raise ValueError(f"Unsupported layout orientation: {orientation_degrees}")

    with PilImage.open(image_path) as source_image:
        upright_image = source_image.rotate(orientation_degrees, expand=True)
        upright_image.save(image_path, "PNG")
        return upright_image.size


class DocumentLayoutModel:
    """Adapter for the vendored DocLayout-YOLO model and orientation head."""

    def __init__(self):
        runtime_root = Path(settings.LAYOUT_MODEL_RUNTIME_ROOT)
        model_path = Path(settings.LAYOUT_MODEL_PATH)
        if not runtime_root.is_dir():
            raise FileNotFoundError(f"Layout model runtime not found: {runtime_root}")
        if not model_path.is_file():
            raise FileNotFoundError(f"Layout model checkpoint not found: {model_path}")

        config_dir = Path(settings.LAYOUT_MODEL_CONFIG_DIR)
        config_dir.mkdir(parents=True, exist_ok=True)
        os.environ.setdefault("YOLO_CONFIG_DIR", str(config_dir))
        matplotlib_config_dir = config_dir / "matplotlib"
        matplotlib_config_dir.mkdir(parents=True, exist_ok=True)
        os.environ.setdefault("MPLCONFIGDIR", str(matplotlib_config_dir))

        runtime_path = str(runtime_root)
        if runtime_path not in sys.path:
            sys.path.insert(0, runtime_path)

        # The checkpoint's custom orientation head requires this vendored runtime.
        import doclayout_yolo

        loaded_runtime = Path(doclayout_yolo.__file__).resolve()
        if runtime_root.resolve() not in loaded_runtime.parents:
            raise RuntimeError(
                f"Loaded DocLayout-YOLO from {loaded_runtime}, expected {runtime_root}"
            )

        self.model = doclayout_yolo.YOLOv10(str(model_path))

    def detect(self, image_path):
        predict_options = {
            "source": str(image_path),
            "imgsz": settings.LAYOUT_MODEL_IMAGE_SIZE,
            "conf": settings.LAYOUT_MODEL_CONFIDENCE,
            "max_det": settings.LAYOUT_MODEL_MAX_DETECTIONS,
            "save": False,
            "verbose": False,
        }
        if settings.LAYOUT_MODEL_DEVICE:
            predict_options["device"] = settings.LAYOUT_MODEL_DEVICE

        results = self.model.predict(**predict_options)
        if not results:
            raise RuntimeError(f"Layout model returned no result for {image_path}")

        result = results[0]
        blocks = []
        for detection in result.summary(normalize=False, decimals=6):
            class_name = MODEL_CLASS_NAMES.get(str(detection["name"]).lower())
            if class_name is None:
                continue
            box = detection["box"]
            blocks.append(
                SimpleNamespace(
                    coordinates=[box["x1"], box["y1"], box["x2"], box["y2"]],
                    type=class_name,
                    score=detection["confidence"],
                )
            )

        orientation = getattr(result, "orientation", None) or {}
        degrees = int(orientation.get("degrees", 0) or 0)
        if degrees not in (0, 90, 180, 270):
            raise ValueError(f"Unsupported layout orientation: {degrees}")

        return LayoutInferenceResult(
            blocks=blocks,
            orientation_degrees=degrees,
            orientation_probabilities=tuple(orientation.get("probs") or ()),
        )
