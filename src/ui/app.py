"""Gradio UI for RockMove — rubble mound breakwater rock displacement detector."""

from __future__ import annotations

import cv2
import gradio as gr
import logging
import numpy as np
from pathlib import Path
from src.detection.annotator import annotate_image
from src.detection.detector import detect_movements
from src.detection.segmenter import RockSegment, segment_control_image

logger = logging.getLogger(__name__)

# ── Helpers ──────────────────────────────────────────────────────────────────


def _load_bgr(path: str) -> np.ndarray:
    """Load an image from *path* into a BGR numpy array."""
    img = cv2.imread(path, cv2.IMREAD_COLOR)
    if img is None:
        msg = f"Cannot read image: {path}"
        raise ValueError(msg)
    return img


def _bgr_to_rgb(bgr: np.ndarray) -> np.ndarray:
    return cv2.cvtColor(bgr, cv2.COLOR_BGR2RGB)


# ── Core processing function ──────────────────────────────────────────────────


def run_analysis(  # noqa: PLR0913
    control_image: str | None,
    test_files: list[str] | None,
    # advanced params
    diff_threshold: int,
    min_area_px: int,
    morph_kernel_size: int,
    dilation_iter: int,
    lighting_norm: str,
    clahe_clip: float,
    blur_sigma: float,
    color_space: str,
    min_iou_overlap: float,
    seg_min_area: int,
) -> tuple[list[np.ndarray], str]:
    """Process control + test images and return annotated gallery + stats string.

    This function is bound to the Gradio *Analyze* button click event.

    Returns
    -------
    annotated_images:
        List of RGB numpy arrays ready for :class:`gr.Gallery`.
    stats_text:
        Multi-line summary with rock count per test image.
    """
    # ── Input validation ──────────────────────────────────────────────────────
    if control_image is None:
        gr.Warning("Please upload a control image first.")
        return [], ""

    if not test_files:
        gr.Warning("Please upload at least one test image.")
        return [], ""

    # ── Load control image ────────────────────────────────────────────────────
    try:
        control_bgr = _load_bgr(control_image)
    except ValueError as exc:
        gr.Warning(str(exc))
        return [], ""

    # ── Segment control image (once for all test images) ─────────────────────
    logger.info("Segmenting control image (seg_min_area=%d)…", seg_min_area)
    try:
        rock_segments: list[RockSegment] = segment_control_image(
            control_bgr,
            seg_min_area=seg_min_area,
            clahe_clip=clahe_clip,
        )
    except Exception as exc:
        logger.exception("Segmentation failed")
        gr.Warning(f"Segmentation error: {exc}")
        return [], ""

    n_seg = len(rock_segments)
    logger.info("Found %d rock candidates in control image.", n_seg)

    if n_seg == 0:
        gr.Warning(
            "No rocks found in the control image with the current parameters. "
            "Try reducing 'Min. rock area (control)' in Advanced Controls."
        )
        return [], ""

    # ── Process each test image ───────────────────────────────────────────────
    annotated_images: list[np.ndarray] = []
    stats_lines: list[str] = [f"Control rocks detected: {n_seg}\n"]

    for file_path in test_files:
        name = Path(file_path).name
        try:
            test_bgr = _load_bgr(file_path)
        except ValueError as exc:
            logger.warning("Skipping %s: %s", name, exc)
            stats_lines.append(f"{name}: ERROR loading")
            continue

        try:
            moved = detect_movements(
                control_bgr=control_bgr,
                test_bgr=test_bgr,
                rock_segments=rock_segments,
                diff_threshold=diff_threshold,
                min_area_px=min_area_px,
                morph_kernel_size=morph_kernel_size,
                dilation_iter=dilation_iter,
                lighting_norm=lighting_norm,
                clahe_clip=clahe_clip,
                blur_sigma=blur_sigma,
                color_space=color_space,
                min_iou_overlap=min_iou_overlap,
            )
        except Exception:
            logger.exception("Detection failed for %s", name)
            stats_lines.append(f"{name}: ERROR during detection")
            continue

        annotated_bgr = annotate_image(test_bgr, moved, image_label=name)
        annotated_images.append(_bgr_to_rgb(annotated_bgr))
        ids = ", ".join(str(m.rock_id) for m in moved) if moved else "none"
        stats_lines.append(f"{name}: {len(moved)} moved (IDs: {ids})")
        logger.info("%s → %d moved rocks", name, len(moved))

    stats_text = "\n".join(stats_lines)
    return annotated_images, stats_text


# ── Gradio layout ─────────────────────────────────────────────────────────────


def build_app() -> gr.Blocks:
    """Construct and return the Gradio Blocks application."""

    with gr.Blocks() as demo:
        gr.Markdown(
            """
            # 🪨 RockMove
            ### Rock displacement detector for rubble mound breakwater laboratory tests
            Upload a **control image** and one or more **test images** taken during the experiment.
            The app will detect rocks that have moved and annotate them with numbered bounding boxes.
            """
        )

        # ── Image inputs ──────────────────────────────────────────────────────
        with gr.Row():
            with gr.Column():
                gr.Markdown("### 1 · Control image")
                control_input = gr.Image(
                    label="Control (reference state)",
                    type="filepath",
                    height=340,
                )

            with gr.Column():
                gr.Markdown("### 2 · Test images (ordered chronologically)")
                test_input = gr.File(
                    label="Test images (multiple)",
                    file_count="multiple",
                    file_types=["image"],
                )

        # ── Analyse button ────────────────────────────────────────────────────
        with gr.Row():
            analyse_btn = gr.Button("🔍 Analyse", variant="primary", size="lg")

        # ── Advanced controls (collapsed by default) ──────────────────────────
        with gr.Accordion("⚙️ Advanced Controls", open=False):
            gr.Markdown("**Segmentation** — how rocks are identified in the control image.")
            with gr.Row():
                seg_min_area = gr.Slider(
                    50,
                    5000,
                    value=400,
                    step=50,
                    label="Min. rock area — control (px²)",
                    info="Smaller regions are discarded as noise.",
                )

            gr.Markdown("**Detection** — how pixel differences are thresholded and filtered.")
            with gr.Row():
                diff_threshold = gr.Slider(
                    10,
                    100,
                    value=35,
                    step=1,
                    label="Pixel diff threshold",
                    info="Higher = less sensitive; lower = more detections.",
                )
                min_area_px = gr.Slider(
                    100,
                    10000,
                    value=800,
                    step=100,
                    label="Min. change area (px²)",
                    info="Change blobs smaller than this are ignored.",
                )
                min_iou_overlap = gr.Slider(
                    0.05,
                    0.90,
                    value=0.25,
                    step=0.05,
                    label="Min. IoU overlap",
                    info="Minimum spatial overlap between a change blob and a control rock.",
                )
            with gr.Row():
                morph_kernel_size = gr.Slider(
                    3,
                    21,
                    value=9,
                    step=2,
                    label="Morphological kernel size",
                    info="Close/open kernel applied to the diff mask (must be odd).",
                )
                dilation_iter = gr.Slider(
                    0,
                    15,
                    value=4,
                    step=1,
                    label="Dilation iterations",
                    info="Inflate diff regions to merge adjacent blobs.",
                )

            gr.Markdown("**Lighting normalisation** — reduce illumination differences.")
            with gr.Row():
                lighting_norm = gr.Dropdown(
                    ["histogram_match", "CLAHE", "none"],
                    value="histogram_match",
                    label="Normalisation method",
                )
                clahe_clip = gr.Slider(
                    1.0,
                    8.0,
                    value=2.0,
                    step=0.5,
                    label="CLAHE clip limit",
                    info="Only used when method is 'CLAHE'.",
                )
                blur_sigma = gr.Slider(
                    0.0,
                    5.0,
                    value=1.5,
                    step=0.5,
                    label="Gaussian blur sigma",
                    info="Pre-processing smoothing. 0 = disabled.",
                )

            gr.Markdown("**Colour space** — space used for the pixel difference.")
            with gr.Row():
                color_space = gr.Dropdown(
                    ["LAB", "HSV", "Grayscale"],
                    value="LAB",
                    label="Diff colour space",
                    info="LAB is most robust to illumination changes.",
                )

        # ── Results ───────────────────────────────────────────────────────────
        gr.Markdown("### Results")
        with gr.Row():
            results_gallery = gr.Gallery(
                label="Annotated test images",
                columns=2,
                height=500,
                object_fit="contain",
            )

        stats_box = gr.Textbox(
            label="Detection summary",
            lines=8,
            interactive=False,
        )

        # ── Button click handler ──────────────────────────────────────────────
        analyse_btn.click(
            fn=run_analysis,
            inputs=[
                control_input,
                test_input,
                diff_threshold,
                min_area_px,
                morph_kernel_size,
                dilation_iter,
                lighting_norm,
                clahe_clip,
                blur_sigma,
                color_space,
                min_iou_overlap,
                seg_min_area,
            ],
            outputs=[results_gallery, stats_box],
        )

    return demo
