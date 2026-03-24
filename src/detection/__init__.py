"""Rock movement detection pipeline for rubble mound breakwater tests."""

from src.detection.annotator import annotate_image
from src.detection.detector import detect_movements
from src.detection.preprocessor import preprocess_image
from src.detection.segmenter import segment_control_image

__all__ = [
    "annotate_image",
    "detect_movements",
    "preprocess_image",
    "segment_control_image",
]
