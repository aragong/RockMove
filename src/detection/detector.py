"""Detect rocks that moved between the control image and a test image."""

import cv2
import numpy as np
from dataclasses import dataclass
from src.detection.preprocessor import preprocess_image
from src.detection.segmenter import RockSegment


@dataclass
class MovedRock:
    """A rock that was detected as displaced in a test image."""

    rock_id: int
    bbox: tuple[int, int, int, int]  # x, y, w, h — bounding box of the *change* region
    control_bbox: tuple[int, int, int, int]  # original rock bbox in control image
    iou: float  # overlap between change region and control rock segment


def _image_to_lab(bgr: np.ndarray) -> np.ndarray:
    return cv2.cvtColor(bgr, cv2.COLOR_BGR2LAB).astype(np.float32)


def _image_to_hsv(bgr: np.ndarray) -> np.ndarray:
    return cv2.cvtColor(bgr, cv2.COLOR_BGR2HSV).astype(np.float32)


def _image_to_gray(bgr: np.ndarray) -> np.ndarray:
    return cv2.cvtColor(bgr, cv2.COLOR_BGR2GRAY).astype(np.float32)[:, :, np.newaxis]


def _compute_diff_mask(
    control_bgr: np.ndarray,
    test_preprocessed: np.ndarray,
    color_space: str,
    diff_threshold: int,
    morph_kernel_size: int,
    dilation_iter: int,
) -> np.ndarray:
    """Return a binary uint8 mask of pixels that changed between the two images."""
    converters = {
        "LAB": _image_to_lab,
        "HSV": _image_to_hsv,
        "Grayscale": _image_to_gray,
    }
    convert = converters.get(color_space, _image_to_lab)

    ctrl = convert(control_bgr)
    test = convert(test_preprocessed)

    diff = np.abs(ctrl - test)
    # Mean across channels → scalar map
    diff_mean = diff.mean(axis=2)

    _, mask = cv2.threshold(diff_mean.astype(np.uint8), diff_threshold, 255, cv2.THRESH_BINARY)

    kernel_size = morph_kernel_size | 1  # force odd
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (kernel_size, kernel_size))

    # Close small gaps inside displaced rocks, open noise at borders
    mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel, iterations=2)
    mask = cv2.morphologyEx(mask, cv2.MORPH_OPEN, kernel, iterations=1)

    if dilation_iter > 0:
        mask = cv2.dilate(mask, kernel, iterations=dilation_iter)

    return mask


def _bbox_iou(
    bbox_a: tuple[int, int, int, int],
    bbox_b: tuple[int, int, int, int],
) -> float:
    """Intersection-over-Union of two (x, y, w, h) bounding boxes."""
    ax, ay, aw, ah = bbox_a
    bx, by, bw, bh = bbox_b

    ix = max(ax, bx)
    iy = max(ay, by)
    ix2 = min(ax + aw, bx + bw)
    iy2 = min(ay + ah, by + bh)

    inter_w = max(0, ix2 - ix)
    inter_h = max(0, iy2 - iy)
    inter_area = inter_w * inter_h

    union_area = aw * ah + bw * bh - inter_area
    if union_area == 0:
        return 0.0
    return inter_area / union_area


def detect_movements(  # noqa: C901, PLR0913
    control_bgr: np.ndarray,
    test_bgr: np.ndarray,
    rock_segments: list[RockSegment],
    diff_threshold: int = 35,
    min_area_px: int = 800,
    morph_kernel_size: int = 9,
    dilation_iter: int = 4,
    lighting_norm: str = "histogram_match",
    clahe_clip: float = 2.0,
    blur_sigma: float = 1.5,
    color_space: str = "LAB",
    min_iou_overlap: float = 0.25,
) -> list[MovedRock]:
    """Identify which rocks moved between *control_bgr* and *test_bgr*.

    Algorithm
    ---------
    1. Pre-process *test_bgr* to reduce lighting differences.
    2. Compute pixel-level diff mask in *color_space*.
    3. Extract connected components of the diff mask larger than *min_area_px*.
    4. Match each change component to rock segments from the control via IoU.
       A rock is "moved" when the IoU between the change region and the
       control rock bbox exceeds *min_iou_overlap*.
    5. When multiple change components match the same rock, keep the best match.
    6. Also flag rocks where the original rock position is now *empty*
       (the rock has vacuum there), by checking if the rock mask area in the
       diff exceeds min_iou_overlap of the rock's own area.

    Parameters
    ----------
    control_bgr, test_bgr:
        Full-resolution BGR uint8 images.
    rock_segments:
        Segments produced by :func:`~src.detection.segmenter.segment_control_image`.
    diff_threshold:
        Per-pixel distance threshold (0-255) in *color_space* units.
    min_area_px:
        Minimum area of a change blob to consider it a real displacement.
    morph_kernel_size:
        Kernel size for morphological operations on the diff mask.
    dilation_iter:
        Iterations of dilation applied to the diff mask to merge nearby blobs.
    lighting_norm:
        Lighting normalisation method (``"histogram_match"``, ``"CLAHE"``, ``"none"``).
    clahe_clip:
        CLAHE clip limit (used when *lighting_norm* is ``"CLAHE"``).
    blur_sigma:
        Gaussian blur sigma applied after normalisation.
    color_space:
        Space used for the pixel-level difference (``"LAB"``, ``"HSV"``, ``"Grayscale"``).
    min_iou_overlap:
        Minimum IoU to associate a change region with a rock segment.

    Returns
    -------
    list[MovedRock]
        Unique moved rocks, sorted by *rock_id*.
    """
    # ── 1. Pre-process test image ─────────────────────────────────────────────
    test_proc = preprocess_image(
        test_bgr,
        control_bgr,
        method=lighting_norm,
        clahe_clip=clahe_clip,
        blur_sigma=blur_sigma,
    )

    # ── 2. Diff mask ──────────────────────────────────────────────────────────
    diff_mask = _compute_diff_mask(
        control_bgr,
        test_proc,
        color_space=color_space,
        diff_threshold=diff_threshold,
        morph_kernel_size=morph_kernel_size,
        dilation_iter=dilation_iter,
    )

    # ── 3. Connected components of change regions ─────────────────────────────
    num_labels, _cc_labels, cc_stats, _ = cv2.connectedComponentsWithStats(diff_mask, connectivity=8)

    change_bboxes: list[tuple[int, int, int, int]] = []
    for lbl in range(1, num_labels):  # skip background (0)
        area = cc_stats[lbl, cv2.CC_STAT_AREA]
        if area < min_area_px:
            continue
        x = cc_stats[lbl, cv2.CC_STAT_LEFT]
        y = cc_stats[lbl, cv2.CC_STAT_TOP]
        w = cc_stats[lbl, cv2.CC_STAT_WIDTH]
        h = cc_stats[lbl, cv2.CC_STAT_HEIGHT]
        change_bboxes.append((x, y, w, h))

    if not change_bboxes or not rock_segments:
        return []

    # ── 4 & 5. Match change regions to rock segments ──────────────────────────
    # best_match[rock_id] = (iou, change_bbox)
    best_match: dict[int, tuple[float, tuple[int, int, int, int]]] = {}

    for change_bbox in change_bboxes:
        for seg in rock_segments:
            iou = _bbox_iou(change_bbox, seg.bbox)
            if iou >= min_iou_overlap:
                prev_iou, _ = best_match.get(seg.rock_id, (0.0, change_bbox))
                if iou > prev_iou:
                    best_match[seg.rock_id] = (iou, change_bbox)

    # ── 6. Also detect by rock mask overlap (catches rocks that vacated their spot)
    for seg in rock_segments:
        if seg.rock_id in best_match:
            continue
        # fraction of the rock's original area that now shows change
        overlap_px = int(diff_mask[seg.mask].sum() / 255)
        rock_area = int(seg.mask.sum())
        if rock_area > 0 and (overlap_px / rock_area) >= min_iou_overlap:
            # Use rock's control bbox as the change bbox
            best_match[seg.rock_id] = (overlap_px / rock_area, seg.bbox)

    # ── Build result list ──────────────────────────────────────────────────────
    moved: list[MovedRock] = []
    seg_by_id = {s.rock_id: s for s in rock_segments}
    for rock_id, (iou, change_bbox) in best_match.items():
        seg = seg_by_id.get(rock_id)
        if seg is None:
            continue
        moved.append(
            MovedRock(
                rock_id=rock_id,
                bbox=change_bbox,
                control_bbox=seg.bbox,
                iou=iou,
            )
        )

    moved.sort(key=lambda m: m.rock_id)
    return moved
