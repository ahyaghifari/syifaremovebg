"""Tests run on synthetic signatures where the true ink mask is known.

Each test checks real pixel values of the decoded PNG (not just the file format):
paper -> alpha 0, ink -> high alpha, thin strokes still present, size unchanged.
"""

import io

import cv2
import numpy as np
import pytest
from fastapi.testclient import TestClient
from PIL import Image

from app.image_processor import ProcessingParams, extract_signature, process_bytes
from app.main import app

H, W = 600, 1000


def signature_path(seed: int = 0) -> np.ndarray:
    """A looping, signature-like polyline."""
    rng = np.random.default_rng(seed)
    t = np.linspace(0, 1, 400)
    x = 120 + 760 * t
    y = 300 + 90 * np.sin(t * 9 * np.pi) * np.cos(t * 3) + rng.normal(0, 1, t.size).cumsum() * 0.6
    return np.stack([x, y], axis=1).astype(np.int32)


def draw(thickness: int, complex_strokes: bool = False, paper: int = 245) -> tuple[np.ndarray, np.ndarray]:
    """Return (rgb image, boolean ink mask). Strokes are anti-aliased like a real scan."""
    img = np.full((H, W), paper, np.uint8)
    strokes = [signature_path(0)]
    if complex_strokes:
        strokes += [signature_path(1) + [0, 60], signature_path(2) - [0, 70]]
        cv2.ellipse(img, (500, 300), (180, 110), 20, 0, 330, 25, 2, cv2.LINE_AA)
        cv2.circle(img, (880, 200), 4, 25, -1, cv2.LINE_AA)  # i-dot
    for s in strokes:
        cv2.polylines(img, [s], False, 25, thickness, cv2.LINE_AA)
    mask = img < (paper - 25 - 1) // 2 + 25  # pixels darker than midway between paper and ink
    return np.dstack([img] * 3), mask


def paper_region(mask: np.ndarray, margin: int = 6) -> np.ndarray:
    """Pixels safely away from any ink (excludes the anti-aliased edge band)."""
    return cv2.dilate(mask.astype(np.uint8), np.ones((2 * margin + 1,) * 2, np.uint8)) == 0


def core_region(mask: np.ndarray) -> np.ndarray:
    return cv2.erode(mask.astype(np.uint8), np.ones((3, 3), np.uint8)) > 0


def as_png_roundtrip(rgb: np.ndarray) -> np.ndarray:
    buf = io.BytesIO()
    Image.fromarray(rgb).save(buf, format="JPEG", quality=92)
    png = process_bytes(buf.getvalue())
    assert png[:8] == b"\x89PNG\r\n\x1a\n"
    out = Image.open(io.BytesIO(png))
    assert out.format == "PNG" and out.mode == "RGBA"
    arr = np.asarray(out)
    assert arr.shape == (rgb.shape[0], rgb.shape[1], 4)
    return arr


def assert_clean(rgba: np.ndarray, mask: np.ndarray, min_core_alpha: int = 200) -> None:
    alpha = rgba[..., 3]
    assert np.all(alpha[paper_region(mask)] == 0), "paper must be fully transparent"
    core = core_region(mask) if core_region(mask).any() else mask
    assert np.median(alpha[core]) >= min_core_alpha, "ink core must be (nearly) opaque"
    # Ink colour must be black wherever anything is visible (no grey/white fringe).
    assert rgba[..., :3][alpha > 0].max(initial=0) == 0


def test_plain_white_background_is_fully_transparent():
    rgb = np.full((H, W, 3), 246, np.uint8)
    rgba = as_png_roundtrip(rgb)
    assert np.all(rgba[..., 3] == 0)


def test_coloured_ruled_lines_are_removed():
    rgb, mask = draw(4, paper=232)
    grain = np.random.default_rng(0).normal(0, 4, (H, W, 1))  # photo-like paper texture
    rgb = np.clip(rgb + grain, 0, 255).astype(np.uint8)
    lines = np.zeros((H, W), bool)
    for y in range(40, H, 40):
        lines[y : y + 2] = True
    lines[:, 80:82] = True  # margin line
    paper = ~mask
    rgb[lines & paper & (np.arange(W) >= 82)] = (150, 185, 225)  # light blue rules
    rgb[:, 80:82][paper[:, 80:82]] = (225, 120, 120)  # red margin
    rgba = as_png_roundtrip(rgb)
    assert_clean(rgba, mask)


def test_thin_signature_strokes_survive():
    rgb, mask = draw(thickness=1)
    rgba = as_png_roundtrip(rgb)
    assert_clean(rgba, mask, min_core_alpha=150)
    # Thin line: almost every ink pixel must stay visible.
    assert np.mean(rgba[..., 3][mask] > 64) > 0.97


def test_thick_signature_is_solid_without_holes():
    rgb, mask = draw(thickness=14)
    rgba = as_png_roundtrip(rgb)
    assert_clean(rgba, mask)
    assert np.mean(rgba[..., 3][core_region(mask)] > 230) > 0.99


def test_complex_strokes_keep_shape_and_small_dot():
    rgb, mask = draw(thickness=3, complex_strokes=True)
    rgba = as_png_roundtrip(rgb)
    assert_clean(rgba, mask)
    visible = rgba[..., 3] > 127
    iou = (visible & mask).sum() / (visible | mask).sum()
    assert iou > 0.85, f"shape changed too much (IoU {iou:.2f})"
    assert rgba[200, 880, 3] > 200, "small i-dot must not be removed as noise"


def test_light_noise_is_removed():
    rgb, mask = draw(thickness=3)
    rng = np.random.default_rng(7)
    noisy = rgb.astype(np.int16) + rng.normal(0, 4, rgb.shape[:2])[..., None].astype(np.int16)
    for y, x in rng.integers([0, 0], [H, W], size=(120, 2)):  # dust specks
        if paper_region(mask)[y, x]:
            cv2.circle(noisy, (int(x), int(y)), 1, (140, 140, 140), -1)
    noisy = np.clip(noisy, 0, 255).astype(np.uint8)
    rgba = as_png_roundtrip(noisy)
    assert_clean(rgba, mask)


def test_uneven_lighting_and_shadow():
    rgb, mask = draw(thickness=3)
    yy, xx = np.mgrid[0:H, 0:W].astype(np.float32)
    light = 1.0 - 0.35 * (xx / W) - 0.15 * (yy / H)  # strong gradient left->right
    light -= 0.18 * np.exp(-(((xx - 250) / 160) ** 2 + ((yy - 120) / 120) ** 2))  # soft shadow
    shaded = np.clip(rgb.astype(np.float32) * light[..., None], 0, 255).astype(np.uint8)
    rgba = as_png_roundtrip(shaded)
    assert_clean(rgba, mask)


def test_alpha_is_graded_on_antialiased_edges():
    rgb, mask = draw(thickness=6)
    alpha = extract_signature(rgb, ProcessingParams())[..., 3]
    partial = np.count_nonzero((alpha > 10) & (alpha < 245))
    assert partial > 500, "edges must keep partial alpha (anti-aliasing), not be binary"


def test_sensitivity_controls_faint_ink():
    img = np.full((H, W), 245, np.uint8)
    cv2.polylines(img, [signature_path()], False, 200, 2, cv2.LINE_AA)  # very faint pencil-like
    rgb = np.dstack([img] * 3)
    low = extract_signature(rgb, ProcessingParams(sensitivity=0))[..., 3]
    high = extract_signature(rgb, ProcessingParams(sensitivity=100))[..., 3]
    assert np.count_nonzero(high) > np.count_nonzero(low)
    assert int(high.sum()) > int(low.sum())


# ---------- API ----------

client = TestClient(app)


def jpeg_bytes(rgb: np.ndarray) -> bytes:
    buf = io.BytesIO()
    Image.fromarray(rgb).save(buf, format="JPEG")
    return buf.getvalue()


def test_api_returns_rgba_png():
    rgb, mask = draw(thickness=3)
    r = client.post("/api/remove", files={"file": ("../../etc/sig.jpg", jpeg_bytes(rgb), "image/jpeg")},
                    data={"sensitivity": "60"})
    assert r.status_code == 200
    assert r.headers["content-type"] == "image/png"
    assert "signature-transparent.png" in r.headers["content-disposition"]
    out = np.asarray(Image.open(io.BytesIO(r.content)))
    assert out.shape == (H, W, 4)
    assert np.all(out[..., 3][paper_region(mask)] == 0)


@pytest.mark.parametrize(
    "name,ctype,payload,status",
    [
        ("sig.gif", "image/gif", b"GIF89a", 415),
        ("sig.jpg", "text/plain", b"abc", 415),
        ("sig.jpg", "image/jpeg", b"", 400),
        ("sig.png", "image/png", b"\x89PNG\r\n\x1a\nbroken", 400),
        ("sig.png", "image/png", b"x" * (5 * 1024 * 1024 + 10), 413),
    ],
)
def test_api_rejects_invalid_uploads(name, ctype, payload, status):
    r = client.post("/api/remove", files={"file": (name, payload, ctype)})
    assert r.status_code == status
    assert "Traceback" not in r.text


def test_api_rejects_out_of_range_params():
    r = client.post("/api/remove", files={"file": ("a.jpg", jpeg_bytes(draw(2)[0]), "image/jpeg")},
                    data={"contrast": "500"})
    assert r.status_code == 422


def test_health_and_no_ui():
    assert client.get("/health").json() == {"status": "ok"}
    assert client.get("/").status_code == 404  # API only, UI not served
