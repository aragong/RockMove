"""Image preprocessing: normalise lighting differences between control and test images."""

import cv2
import numpy as np
from skimage.exposure import match_histograms


def preprocess_image(
    image: np.ndarray,
    reference: np.ndarray,
    method: str = "histogram_match",
    clahe_clip: float = 2.0,
    blur_sigma: float = 1.5,
) -> np.ndarray:
    """Normalise *image* to match the lighting of *reference*, then smooth it.

    Parameters
    ----------
    image:
        BGR (HxWx3) uint8 test image.
    reference:
        BGR (HxWx3) uint8 control image (the registration reference).
    method:
        Lighting normalisation strategy:
        - ``"histogram_match"`` — global histogram matching (skimage).
        - ``"CLAHE"``           — per-image CLAHE in LAB space.
        - ``"none"``            — skip normalisation.
    clahe_clip:
        Clip limit for CLAHE.  Only used when *method* is ``"CLAHE"``.
    blur_sigma:
        Standard deviation of the Gaussian kernel applied after normalisation.
        Set to 0 to skip blurring.

    Returns
    -------
    np.ndarray
        Pre-processed BGR uint8 image, same shape as *image*.
    """
    if method == "histogram_match":
        # match_histograms expects channel-last; works on BGR directly
        result = match_histograms(image, reference, channel_axis=-1).astype(np.uint8)

    elif method == "CLAHE":
        clahe = cv2.createCLAHE(clipLimit=clahe_clip, tileGridSize=(8, 8))
        lab = cv2.cvtColor(image, cv2.COLOR_BGR2LAB)
        l_ch, a_ch, b_ch = cv2.split(lab)
        l_ch = clahe.apply(l_ch)
        lab = cv2.merge([l_ch, a_ch, b_ch])
        result = cv2.cvtColor(lab, cv2.COLOR_LAB2BGR)

    else:
        result = image.copy()

    if blur_sigma > 0:
        kernel_size = max(3, int(blur_sigma * 6) | 1)  # must be odd
        result = cv2.GaussianBlur(result, (kernel_size, kernel_size), blur_sigma)

    return result
