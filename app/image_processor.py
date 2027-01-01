"""Signature extraction: dark ink on white paper -> black ink on transparent PNG.

Pipeline (why each step exists):

1. EXIF transpose + brightest channel max(R,G,B). Black ink is dark in every channel;
   coloured ruled lines (blue/red) stay bright in one channel and are treated as paper.
2. Local paper estimation with morphological CLOSING on a downscaled copy, then a
   median blur. Closing (dilate→erode) erases dark strokes narrower than the kernel but,
   unlike plain dilation, keeps shadow/gradient edges in place. Downscaling makes a large
   effective kernel cheap and fast.
3. Flat-field division: ratio = gray / paper. Paper becomes ~1.0 everywhere regardless of
   uneven lighting or soft shadows; ink becomes < 1.0. ink = 1 - ratio is a lighting-
   independent "ink density" map (0 = paper, ~0.8 = solid black ink).
4. Thresholds are estimated from the image itself, not hard-coded:
     lo = paper median + k * robust sigma (MAD) of the paper texture → anything below is paper
     hi = typical density of solid ink (percentile of confident ink pixels)
   Sensitivity moves k; contrast pulls hi towards lo (more pixels fully opaque).
5. Soft alpha = smoothstep((ink - lo) / (hi - lo)). This is a simple alpha matte: stroke
   cores get alpha 255, anti-aliased edges and faint thin strokes get partial alpha instead
   of being cut off by a hard binary threshold, so edges stay smooth and thin lines survive.
6. Noise removal by hysteresis on connected components: a blob is kept only if it contains
   at least one "strong" ink pixel and is not a tiny isolated speck. This removes paper
   grain and dust without eroding strokes (no morphological opening on the strokes).
7. Colour = pure black for every pixel, so no paper-coloured fringe/halo remains; fully
   transparent pixels are (0,0,0,0). Resolution and geometry are never changed.

Adaptive thresholding was deliberately not used: it produces a binary mask (jagged edges,
broken faint strokes) and needs a block size that fails on thick strokes. The flat-field
ratio solves the same uneven-lighting problem while keeping continuous intensity.
"""

from __future__ import annotations

import io
from dataclasses import dataclass

import cv2
import numpy as np
from PIL import Image, ImageOps


@dataclass(frozen=True)
class ProcessingParams:
    """All values are 0..100 so the UI can map them straight to sliders."""

    sensitivity: int = 50  # higher = fainter ink is kept
    noise_reduction: int = 40  # higher = larger specks removed
    contrast: int = 50  # higher = more of each stroke becomes fully opaque
    edge_smoothing: int = 30  # higher = softer, smoother stroke edges


BG_WORK_SIZE = 640  # long side of the downscaled copy used for paper estimation
BG_KERNEL = 15  # closing kernel on the downscaled copy (~2.3% of the long side)


def load_image(data: bytes) -> np.ndarray:
    """Decode bytes, apply EXIF orientation, return RGB uint8 array."""
    with Image.open(io.BytesIO(data)) as img:
        img = ImageOps.exif_transpose(img)
        if img.mode in ("RGBA", "LA", "PA") or (img.mode == "P" and "transparency" in img.info):
            # Transparent areas of an input PNG are treated as paper.
            img = img.convert("RGBA")
            white = Image.new("RGBA", img.size, (255, 255, 255, 255))
            img = Image.alpha_composite(white, img)
        return np.asarray(img.convert("RGB"), dtype=np.uint8)


def estimate_paper(gray: np.ndarray) -> np.ndarray:
    """Per-pixel paper brightness (float32, same shape as gray)."""
    h, w = gray.shape
    scale = min(1.0, BG_WORK_SIZE / max(h, w))
    small = cv2.resize(gray, (max(1, round(w * scale)), max(1, round(h * scale))), interpolation=cv2.INTER_AREA)
    kernel = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (BG_KERNEL, BG_KERNEL))
    paper = cv2.morphologyEx(small, cv2.MORPH_CLOSE, kernel, borderType=cv2.BORDER_REPLICATE)
    paper = cv2.medianBlur(paper, 21)
    paper = cv2.resize(paper, (w, h), interpolation=cv2.INTER_LINEAR).astype(np.float32)
    # Never let the paper estimate fall below the pixel itself (division would give ratio > 1)
    return np.maximum(paper, gray.astype(np.float32))


def ink_density(gray: np.ndarray) -> np.ndarray:
    paper = estimate_paper(gray)
    return 1.0 - gray.astype(np.float32) / np.maximum(paper, 1.0)


def compute_thresholds(ink: np.ndarray, params: ProcessingParams) -> tuple[float, float]:
    # Paper texture statistics: the bulk of the image is paper, so the median/MAD of the
    # lower 90% of the density histogram describe it robustly even with lots of ink.
    sample = ink[:: max(1, ink.shape[0] // 512), :: max(1, ink.shape[1] // 512)].ravel()
    paper_part = sample[sample <= np.percentile(sample, 90)]
    med = float(np.median(paper_part))
    sigma = 1.4826 * float(np.median(np.abs(paper_part - med))) + 1e-3
    s = params.sensitivity / 100.0
    k = 9.0 - 7.0 * s  # sensitivity 50 -> k = 5.5 sigma above paper
    floor = 0.09 - 0.07 * s  # minimum density treated as ink, even on perfectly clean paper
    lo = max(floor, med + k * sigma)

    strong = ink[ink > lo * 2.5]
    hi_est = float(np.percentile(strong, 60)) if strong.size >= 20 else lo + 0.35
    hi_est = min(max(hi_est, lo + 0.12), 0.9)
    hi = lo + (hi_est - lo) * (1.0 - 0.7 * params.contrast / 100.0)
    return lo, max(hi, lo + 0.04)


def remove_specks(alpha: np.ndarray, ink: np.ndarray, hi: float, min_area: int) -> np.ndarray:
    """Hysteresis: keep a component only if it has a strong pixel and is big enough."""
    mask = (alpha > 0).astype(np.uint8)
    n, labels, stats, _ = cv2.connectedComponentsWithStats(mask, connectivity=8)
    if n <= 1:
        return alpha
    strong = np.zeros(n, dtype=bool)
    strong[np.unique(labels[ink >= hi * 0.85])] = True
    keep = strong & (stats[:, cv2.CC_STAT_AREA] >= min_area)
    keep[0] = False  # label 0 is background
    return np.where(keep[labels], alpha, 0).astype(alpha.dtype)


def extract_signature(rgb: np.ndarray, params: ProcessingParams = ProcessingParams()) -> np.ndarray:
    """RGB uint8 (H, W, 3) -> RGBA uint8 (H, W, 4): black ink, transparent paper."""
    # Brightest channel, not luminance: black ink is dark in R, G and B, while coloured
    # ruled lines (blue/red) stay bright in at least one channel and vanish like paper.
    # ponytail: neutral grey ruled lines still show; needs line detection if that matters
    gray = rgb.max(axis=2)
    ink = ink_density(gray)

    # Edge smoothing: tiny Gaussian on the density map (sub-pixel), not on the mask,
    # so stroke width is preserved while jagged JPEG/sensor edges are softened.
    sigma = 1.2 * params.edge_smoothing / 100.0
    if sigma > 0.05:
        ink = cv2.GaussianBlur(ink, (0, 0), sigma)

    lo, hi = compute_thresholds(ink, params)
    t = np.clip((ink - lo) / (hi - lo), 0.0, 1.0)
    alpha = (t * t * (3.0 - 2.0 * t) * 255.0 + 0.5).astype(np.uint8)  # smoothstep

    h, w = gray.shape
    min_area = max(2, int(h * w * 4e-5 * params.noise_reduction / 100.0))
    alpha = remove_specks(alpha, ink, hi, min_area)

    out = np.zeros((h, w, 4), dtype=np.uint8)
    out[..., 3] = alpha
    return out


def to_png(rgba: np.ndarray) -> bytes:
    buf = io.BytesIO()
    Image.fromarray(rgba, mode="RGBA").save(buf, format="PNG", optimize=False, compress_level=6)
    return buf.getvalue()


def process_bytes(data: bytes, params: ProcessingParams = ProcessingParams()) -> bytes:
    return to_png(extract_signature(load_image(data), params))
