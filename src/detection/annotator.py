"""Draw displaced-rock annotations onto test images."""

import cv2
import numpy as np
from src.detection.detector import MovedRock

# Colour palette (BGR)
_BOX_COLOUR = (0, 0, 255)  # red boxes for displaced rocks
_TEXT_BG_COLOUR = (0, 0, 180)  # dark-red text background
_TEXT_COLOUR = (255, 255, 255)  # white text
_COUNTER_COLOUR = (0, 200, 255)  # yellow-ish overlay counter


def annotate_image(
    image_bgr: np.ndarray,
    moved_rocks: list[MovedRock],
    image_label: str = "",
) -> np.ndarray:
    """Return a copy of *image_bgr* with bounding boxes and labels drawn.

    Layout
    ------
    - **Red rectangles** around each change region.
    - **Small label** (rock ID) in the top-left corner of each rectangle.
    - **Counter banner** at the top of the image: "Moved: N | <image_label>".

    Parameters
    ----------
    image_bgr:
        BGR uint8 image to annotate (not modified in-place).
    moved_rocks:
        List of :class:`~src.detection.detector.MovedRock` detected in this frame.
    image_label:
        Optional string (e.g. filename) shown in the counter banner.

    Returns
    -------
    np.ndarray
        Annotated BGR uint8 image.
    """
    out = image_bgr.copy()
    h, w = out.shape[:2]

    font = cv2.FONT_HERSHEY_SIMPLEX
    box_thickness = max(2, w // 600)  # scale with image size

    for rock in moved_rocks:
        x, y, bw, bh = rock.bbox
        # Clamp to image bounds
        x1 = max(0, x)
        y1 = max(0, y)
        x2 = min(w - 1, x + bw)
        y2 = min(h - 1, y + bh)

        cv2.rectangle(out, (x1, y1), (x2, y2), _BOX_COLOUR, box_thickness)

        # Label background + text
        label = str(rock.rock_id)
        font_scale = max(0.4, w / 2000)
        (lw, lh), baseline = cv2.getTextSize(label, font, font_scale, 1)
        lx = x1
        ly = max(y1 - 2, lh + baseline)
        cv2.rectangle(out, (lx, ly - lh - baseline), (lx + lw + 2, ly + baseline), _TEXT_BG_COLOUR, -1)
        cv2.putText(out, label, (lx + 1, ly), font, font_scale, _TEXT_COLOUR, 1, cv2.LINE_AA)

    # ── Top counter banner ────────────────────────────────────────────────────
    count = len(moved_rocks)
    suffix = f" | {image_label}" if image_label else ""
    banner_text = f"  Moved rocks: {count}{suffix}"
    banner_h = max(32, h // 22)
    banner = np.zeros((banner_h, w, 3), dtype=np.uint8)
    banner[:] = (40, 40, 40)

    b_scale = banner_h / 52
    cv2.putText(banner, banner_text, (6, banner_h - 8), font, b_scale, _COUNTER_COLOUR, 1, cv2.LINE_AA)

    return np.vstack([banner, out])
