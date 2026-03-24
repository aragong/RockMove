"""Segment individual rocks in the control image using the Watershed algorithm."""

import cv2
import numpy as np
from dataclasses import dataclass
from scipy import ndimage as ndi
from skimage.feature import peak_local_max
from skimage.segmentation import watershed


@dataclass
class RockSegment:
    """Bounding box and mask for a single rock detected in the control image."""

    rock_id: int
    bbox: tuple[int, int, int, int]  # x, y, w, h  (OpenCV convention)
    centroid: tuple[float, float]  # (cx, cy) in pixel coords
    mask: np.ndarray  # bool array, same shape as control image


def segment_control_image(
    control_bgr: np.ndarray,
    seg_min_area: int = 400,
    clahe_clip: float = 2.0,
) -> list[RockSegment]:
    """Detect and label every rock in the control image.

    Strategy
    --------
    1. Convert to LAB; apply CLAHE on the L-channel to boost contrast.
    2. Compute gradient magnitude (Sobel) to find rock edges.
    3. Otsu-threshold the gradient to obtain a foreground/background mask.
    4. Distance transform + local maxima → seed markers for Watershed.
    5. Run Watershed; filter labels smaller than *seg_min_area* pixels.

    Parameters
    ----------
    control_bgr:
        BGR uint8 control image.
    seg_min_area:
        Minimum rock area in pixels.  Smaller connected components are
        discarded (pebbles, noise).
    clahe_clip:
        CLAHE clip limit used during pre-processing.

    Returns
    -------
    list[RockSegment]
        One entry per detected rock, sorted by centroid y then x.
    """
    h, w = control_bgr.shape[:2]

    # ── 1. Contrast enhancement ──────────────────────────────────────────────
    clahe = cv2.createCLAHE(clipLimit=clahe_clip, tileGridSize=(8, 8))
    lab = cv2.cvtColor(control_bgr, cv2.COLOR_BGR2LAB)
    l_ch, _a_ch, _b_ch = cv2.split(lab)
    l_enhanced = clahe.apply(l_ch)

    # ── 2. Gradient magnitude ─────────────────────────────────────────────────
    grad_x = cv2.Sobel(l_enhanced, cv2.CV_64F, 1, 0, ksize=3)
    grad_y = cv2.Sobel(l_enhanced, cv2.CV_64F, 0, 1, ksize=3)
    gradient = np.sqrt(grad_x**2 + grad_y**2)
    gradient_u8 = cv2.normalize(gradient, None, 0, 255, cv2.NORM_MINMAX).astype(np.uint8)

    # ── 3. Foreground mask via Otsu on the gradient ───────────────────────────
    _, fg_mask = cv2.threshold(gradient_u8, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    # Morphological close to fill rock interiors
    kernel_close = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))
    fg_mask = cv2.morphologyEx(fg_mask, cv2.MORPH_CLOSE, kernel_close, iterations=3)

    # ── 4. Distance transform + seeds ─────────────────────────────────────────
    dist = ndi.distance_transform_edt(fg_mask)
    # Adapt min_distance to expected rock size (√min_area as estimate of radius)
    radius_est = max(5, int(np.sqrt(seg_min_area) * 0.4))
    coords = peak_local_max(dist, min_distance=radius_est, labels=fg_mask.astype(bool))
    markers = np.zeros((h, w), dtype=np.int32)
    if len(coords) == 0:
        return []
    for idx, (r, c) in enumerate(coords, start=1):
        markers[r, c] = idx

    # ── 5. Watershed ──────────────────────────────────────────────────────────
    labels = watershed(-dist, markers, mask=fg_mask.astype(bool))

    # ── 6. Extract segments ─────────────────────────────────────────────────
    segments: list[RockSegment] = []
    for label_id in np.unique(labels):
        if label_id == 0:
            continue
        rock_mask = labels == label_id
        area = int(rock_mask.sum())
        if area < seg_min_area:
            continue
        ys, xs = np.where(rock_mask)
        x0, y0 = int(xs.min()), int(ys.min())
        x1, y1 = int(xs.max()), int(ys.max())
        bw, bh = x1 - x0 + 1, y1 - y0 + 1
        cx = float(xs.mean())
        cy = float(ys.mean())
        segments.append(
            RockSegment(
                rock_id=len(segments) + 1,
                bbox=(x0, y0, bw, bh),
                centroid=(cx, cy),
                mask=rock_mask,
            )
        )

    # Re-number sorted top-to-bottom, left-to-right
    segments.sort(key=lambda s: (s.centroid[1], s.centroid[0]))
    for idx, seg in enumerate(segments, start=1):
        seg.rock_id = idx

    return segments
