"""Unit tests for the detection pipeline using synthetic images.

All tests create simple synthetic images in memory — no real experiment data needed.
"""

import cv2
import numpy as np
import pytest
from src.detection.annotator import annotate_image
from src.detection.detector import MovedRock, _bbox_iou, detect_movements
from src.detection.preprocessor import preprocess_image
from src.detection.segmenter import RockSegment, segment_control_image

# ── Helpers ──────────────────────────────────────────────────────────────────


def _solid_bgr(h: int, w: int, color_bgr: tuple) -> np.ndarray:
    """Create a solid-colour BGR image."""
    img = np.zeros((h, w, 3), dtype=np.uint8)
    img[:] = color_bgr
    return img


def _checkerboard(h: int, w: int, tile: int = 40) -> np.ndarray:
    """Create a high-contrast checkerboard BGR image for segmentation tests."""
    img = np.zeros((h, w, 3), dtype=np.uint8)
    for r in range(0, h, tile):
        for c in range(0, w, tile):
            val = 200 if ((r // tile) + (c // tile)) % 2 == 0 else 50
            img[r : r + tile, c : c + tile] = val
    return img


def _put_blob(img: np.ndarray, cx: int, cy: int, radius: int, color: tuple) -> None:
    """Draw a filled circle on *img* in-place."""
    cv2.circle(img, (cx, cy), radius, color, -1)


# ── preprocessor ─────────────────────────────────────────────────────────────


class TestPreprocessImage:
    def test_histogram_match_output_shape(self):
        ref = _solid_bgr(100, 100, (120, 80, 60))
        test = _solid_bgr(100, 100, (200, 160, 120))
        result = preprocess_image(test, ref, method="histogram_match", blur_sigma=0.0)
        assert result.shape == test.shape
        assert result.dtype == np.uint8

    def test_clahe_output_shape(self):
        ref = _solid_bgr(100, 100, (100, 100, 100))
        test = _solid_bgr(100, 100, (150, 150, 150))
        result = preprocess_image(test, ref, method="CLAHE", blur_sigma=0.0)
        assert result.shape == test.shape
        assert result.dtype == np.uint8

    def test_none_method_returns_unchanged_copy(self):
        ref = _solid_bgr(80, 80, (50, 50, 50))
        test = _solid_bgr(80, 80, (200, 100, 60))
        result = preprocess_image(test, ref, method="none", blur_sigma=0.0)
        assert np.array_equal(result, test)

    def test_blur_changes_image(self):
        ref = _solid_bgr(100, 100, (100, 100, 100))
        # Create high-frequency noise pattern
        rng = np.random.default_rng(42)
        test = rng.integers(0, 255, (100, 100, 3), dtype=np.uint8)
        blurred = preprocess_image(test, ref, method="none", blur_sigma=2.0)
        assert not np.array_equal(blurred, test), "Blur should change the image."


# ── segmenter ─────────────────────────────────────────────────────────────────


class TestSegmentControlImage:
    def test_returns_list(self):
        img = _checkerboard(200, 200, tile=40)
        result = segment_control_image(img, seg_min_area=100)
        assert isinstance(result, list)

    def test_rock_id_sequential(self):
        img = _checkerboard(200, 200, tile=40)
        segments = segment_control_image(img, seg_min_area=100)
        if segments:
            ids = [s.rock_id for s in segments]
            assert ids == list(range(1, len(ids) + 1))

    def test_rock_segment_fields(self):
        img = _checkerboard(300, 300, tile=60)
        segments = segment_control_image(img, seg_min_area=200)
        for seg in segments:
            assert isinstance(seg, RockSegment)
            assert len(seg.bbox) == 4
            assert len(seg.centroid) == 2
            _x, _y, w, h = seg.bbox
            assert w > 0 and h > 0

    def test_large_min_area_returns_fewer(self):
        img = _checkerboard(300, 300, tile=60)
        few = segment_control_image(img, seg_min_area=5000)
        many = segment_control_image(img, seg_min_area=100)
        assert len(few) <= len(many)

    def test_empty_image_no_crash(self):
        # Uniform image → no rocks
        img = _solid_bgr(200, 200, (100, 100, 100))
        result = segment_control_image(img, seg_min_area=100)
        assert isinstance(result, list)


# ── detector helpers ──────────────────────────────────────────────────────────


class TestBboxIou:
    def test_identical_boxes(self):
        assert _bbox_iou((0, 0, 10, 10), (0, 0, 10, 10)) == pytest.approx(1.0)

    def test_no_overlap(self):
        assert _bbox_iou((0, 0, 5, 5), (10, 10, 5, 5)) == pytest.approx(0.0)

    def test_partial_overlap(self):
        # 5x5 overlap out of two 10x10 boxes → iou = 25/175
        iou = _bbox_iou((0, 0, 10, 10), (5, 5, 10, 10))
        assert 0.0 < iou < 1.0


# ── detector end-to-end ────────────────────────────────────────────────────────


class TestDetectMovements:
    def _make_rock_segment(self, rock_id, x, y, w, h, img_shape=(300, 300)):
        mask = np.zeros(img_shape, dtype=bool)
        mask[y : y + h, x : x + w] = True
        cx = x + w / 2
        cy = y + h / 2
        return RockSegment(rock_id=rock_id, bbox=(x, y, w, h), centroid=(cx, cy), mask=mask)

    def test_no_change_returns_empty(self):
        control = _solid_bgr(300, 300, (80, 120, 60))
        # Identical test image → no diffs
        moved = detect_movements(
            control_bgr=control,
            test_bgr=control.copy(),
            rock_segments=[self._make_rock_segment(1, 50, 50, 80, 80)],
            diff_threshold=10,
            min_area_px=100,
            lighting_norm="none",
            blur_sigma=0.0,
        )
        assert moved == []

    def test_large_change_detected(self):
        """A rock-sized bright patch appears in the test image → should be detected."""
        h, w = 300, 300
        control = _solid_bgr(h, w, (80, 80, 80))
        test = control.copy()
        # Paint a very bright patch where the rock was → simulates displacement
        test[50:130, 50:130] = (240, 240, 240)

        seg = self._make_rock_segment(1, 50, 50, 80, 80, img_shape=(h, w))
        moved = detect_movements(
            control_bgr=control,
            test_bgr=test,
            rock_segments=[seg],
            diff_threshold=30,
            min_area_px=200,
            lighting_norm="none",
            blur_sigma=0.0,
            min_iou_overlap=0.1,
        )
        assert len(moved) >= 1
        assert moved[0].rock_id == 1

    def test_returns_list_of_moved_rock(self):
        control = _solid_bgr(200, 200, (100, 100, 100))
        test = control.copy()
        moved = detect_movements(
            control_bgr=control,
            test_bgr=test,
            rock_segments=[],
            diff_threshold=20,
            min_area_px=100,
            lighting_norm="none",
            blur_sigma=0.0,
        )
        assert moved == []


# ── annotator ────────────────────────────────────────────────────────────────


class TestAnnotateImage:
    def test_output_height_taller_than_input(self):
        """Banner should add rows to the top of the image."""
        img = _solid_bgr(300, 400, (60, 80, 40))
        moved: list[MovedRock] = []
        result = annotate_image(img, moved)
        assert result.shape[0] > img.shape[0]
        assert result.shape[1] == img.shape[1]

    def test_with_moved_rocks(self):
        img = _solid_bgr(300, 400, (60, 80, 40))
        rocks = [
            MovedRock(rock_id=1, bbox=(10, 10, 50, 50), control_bbox=(10, 10, 50, 50), iou=0.8),
            MovedRock(rock_id=2, bbox=(100, 100, 60, 60), control_bbox=(110, 110, 60, 60), iou=0.5),
        ]
        result = annotate_image(img, rocks, image_label="test01.jpg")
        assert result.dtype == np.uint8
        assert result.shape[2] == 3
