from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Tuple
import colorsys
import uuid

import cv2
import numpy as np
from PIL import Image, ImageFilter, ImageOps

from app.schemas import ColorFamilyKey

CARD_WIDTH = 600
CARD_HEIGHT = 750
CARD_BG_RGB = (246, 245, 242)  # #F6F5F2
CUTOUT_MAX_DIM = 900
CUTOUT_PADDING_RATIO = 0.07
CARD_FILL_RATIO = 0.78
CARD_WIDE_FILL_RATIO = 0.86
CARD_WIDE_ASPECT_THRESHOLD = 1.25

ALLOWED_ORIG_EXTS = {".jpg", ".jpeg", ".png", ".webp"}


@dataclass(frozen=True)
class ColorInfo:
    color_name: str
    color_hex: str
    color_family: ColorFamilyKey
    rgb: Tuple[int, int, int]


@dataclass(frozen=True)
class ProcessedImages:
    original_filename: str
    processed_filename: str
    thumb_filename: str
    original_path: Path
    cutout_path: Path
    card_path: Path
    clip_image: Image.Image
    color: ColorInfo
    fg_ratio_in_cutout: float


def _load_exif_oriented_image(image_path: Path) -> Tuple[Image.Image, np.ndarray | None]:
    """Load an image, apply EXIF orientation, and extract pre-existing alpha if meaningful."""
    with Image.open(image_path) as raw:
        img = ImageOps.exif_transpose(raw)
        img.load()

    existing_alpha: np.ndarray | None = None
    if img.mode in ("RGBA", "LA") or (img.mode == "P" and "transparency" in img.info):
        rgba = img.convert("RGBA")
        alpha = np.array(rgba.getchannel("A"), dtype=np.uint8)
        transparent_ratio = float((alpha < 200).mean())
        opaque_ratio = float((alpha > 200).mean())
        if transparent_ratio >= 0.05 and opaque_ratio >= 0.05:
            existing_alpha = alpha
        # Composite onto light neutral background for RGB analysis if needed
        bg = Image.new("RGBA", rgba.size, (240, 240, 240, 255))
        rgb_img = Image.alpha_composite(bg, rgba).convert("RGB")
    else:
        rgb_img = img.convert("RGB")

    return rgb_img, existing_alpha


def _segment_uniform_background(rgb: np.ndarray) -> Tuple[np.ndarray, bool]:
    """
    Segment garment from a uniform/studio/flat-lay background without eating white/cream clothing.
    Uses border color estimation in blurred weighted LAB space + gradient barrier + border-seeded
    flood fill + smart hole filling.
    Returns (alpha_mask_uint8, is_reliable).
    """
    h, w = rgb.shape[:2]
    min_dim = min(h, w)

    # Mild Gaussian blur removes fine studio/linen background noise while keeping garment edges
    blur_k = max(3, (min_dim // 220) | 1)
    blur_k = min(blur_k, 9)
    rgb_blur = cv2.GaussianBlur(rgb, (blur_k, blur_k), 0)
    lab_blur = cv2.cvtColor(rgb_blur, cv2.COLOR_RGB2LAB).astype(np.float32)

    # Sample perimeter strip for background estimation
    bw = max(12, int(min_dim * 0.03))
    border_mask = np.zeros((h, w), dtype=bool)
    border_mask[:bw, :] = True
    border_mask[-bw:, :] = True
    border_mask[:, :bw] = True
    border_mask[:, -bw:] = True

    border_lab = lab_blur[border_mask]
    bg_lab = np.median(border_lab, axis=0)

    # Chromatic channels weighted higher so cream/warm-white garments separate cleanly from grey bg
    dL = lab_blur[..., 0] - bg_lab[0]
    da = (lab_blur[..., 1] - bg_lab[1]) * 2.4
    db = (lab_blur[..., 2] - bg_lab[2]) * 2.4
    dist = np.sqrt(dL * dL + da * da + db * db)

    border_dist = dist[border_mask]
    bg_p95 = float(np.percentile(border_dist, 95))
    bg_p99 = float(np.percentile(border_dist, 99))

    # Not a uniform background -> signal caller to use GrabCut fallback
    if bg_p95 > 18.0:
        return np.zeros((h, w), dtype=np.uint8), False

    # Edge magnitude on blurred grayscale to stop background flood-fill at white garment contours
    gray_blur = cv2.cvtColor(rgb_blur, cv2.COLOR_RGB2GRAY).astype(np.float32)
    gx = cv2.Sobel(gray_blur, cv2.CV_32F, 1, 0, ksize=3)
    gy = cv2.Sobel(gray_blur, cv2.CV_32F, 0, 1, ksize=3)
    grad = np.hypot(gx, gy)
    bg_grad_p99 = float(np.percentile(grad[border_mask], 99))

    # Adaptive thresholds
    dist_thr = float(np.clip(bg_p99 * 2.0 + 4.5, 9.5, 24.0))
    grad_thr = float(np.clip(bg_grad_p99 * 2.4 + 12.0, 18.0, 55.0))

    # Candidate background pixels: close to background color AND not on a strong edge
    bg_candidate = (dist <= dist_thr) & (grad <= grad_thr)

    # Border-seeded flood fill via connected components touching image borders
    num_labels, labels = cv2.connectedComponents(bg_candidate.astype(np.uint8), connectivity=4)
    if num_labels <= 1:
        return np.zeros((h, w), dtype=np.uint8), False

    edge_labels = np.unique(
        np.concatenate([labels[0, :], labels[-1, :], labels[:, 0], labels[:, -1]])
    )
    edge_labels = edge_labels[edge_labels > 0]
    if edge_labels.size == 0:
        return np.zeros((h, w), dtype=np.uint8), False

    is_bg = np.isin(labels, edge_labels)
    fg = (~is_bg).astype(np.uint8)

    # Clean tiny noise specks and close thin edge breaks
    open_k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5))
    close_k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (9, 9))
    fg = cv2.morphologyEx(fg, cv2.MORPH_OPEN, open_k)
    fg = cv2.morphologyEx(fg, cv2.MORPH_CLOSE, close_k)

    # Keep the dominant garment component (plus significant nearby components if e.g. detached piece)
    n_fg, fg_labels, stats, _ = cv2.connectedComponentsWithStats(fg, connectivity=8)
    if n_fg <= 1:
        return np.zeros((h, w), dtype=np.uint8), False

    areas = stats[1:, cv2.CC_STAT_AREA]
    largest_idx = int(np.argmax(areas)) + 1
    largest_area = int(stats[largest_idx, cv2.CC_STAT_AREA])

    clean_fg = np.zeros_like(fg)
    clean_fg[fg_labels == largest_idx] = 1
    for lbl in range(1, n_fg):
        if lbl == largest_idx:
            continue
        comp_area = int(stats[lbl, cv2.CC_STAT_AREA])
        if comp_area >= max(400, int(largest_area * 0.06)):
            # Exclude components stuck strictly to the outer border frame (lighting artifacts)
            x, y, cw, ch = (
                stats[lbl, cv2.CC_STAT_LEFT],
                stats[lbl, cv2.CC_STAT_TOP],
                stats[lbl, cv2.CC_STAT_WIDTH],
                stats[lbl, cv2.CC_STAT_HEIGHT],
            )
            touches_border = x == 0 or y == 0 or (x + cw) >= w or (y + ch) >= h
            if not touches_border:
                clean_fg[fg_labels == lbl] = 1

    # Smart hole handling: preserve true closed background loops (e.g., halter neck opening)
    # only if they are strictly flat background color, while filling all fabric highlight holes.
    inv_fg = (clean_fg == 0).astype(np.uint8)
    n_holes, hole_labels, hole_stats, _ = cv2.connectedComponentsWithStats(inv_fg, connectivity=4)
    if n_holes > 1:
        outer_bg_labels = set(
            np.unique(
                np.concatenate(
                    [hole_labels[0, :], hole_labels[-1, :], hole_labels[:, 0], hole_labels[:, -1]]
                )
            ).tolist()
        )
        for h_lbl in range(1, n_holes):
            if h_lbl in outer_bg_labels:
                continue
            hole_area = int(hole_stats[h_lbl, cv2.CC_STAT_AREA])
            hole_mask = hole_labels == h_lbl
            hole_med_dist = float(np.median(dist[hole_mask]))
            hole_p75_dist = float(np.percentile(dist[hole_mask], 75))
            is_true_bg_hole = (
                hole_area >= max(350, int(largest_area * 0.004))
                and hole_med_dist <= bg_p95 + 2.0
                and hole_p75_dist <= bg_p99 + 3.5
            )
            if not is_true_bg_hole:
                clean_fg[hole_mask] = 1

    # Also punch out any strictly flat closed background loop inside clean_fg
    # (which was unreachable from outer border during initial border flood-fill, e.g., halter neck)
    flat_bg_inside = (clean_fg == 1) & (dist <= bg_p95 + 1.8) & (grad <= bg_grad_p99 + 8.0)
    if flat_bg_inside.any():
        # Erode slightly to avoid touching garment edge highlights
        flat_bg_u8 = cv2.morphologyEx(
            flat_bg_inside.astype(np.uint8),
            cv2.MORPH_OPEN,
            cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)),
        )
        n_in, in_labels, in_stats, _ = cv2.connectedComponentsWithStats(flat_bg_u8, connectivity=4)
        for in_lbl in range(1, n_in):
            in_area = int(in_stats[in_lbl, cv2.CC_STAT_AREA])
            if in_area < max(600, int(largest_area * 0.005)):
                continue
            comp_mask = in_labels == in_lbl
            # Verify it is genuinely uniform flat background (low color std + very close to bg)
            if float(np.std(dist[comp_mask])) < 2.2 and float(np.median(dist[comp_mask])) < bg_p95 + 1.2:
                # Dilate back 2px to restore smooth hole boundary
                hole_restore = cv2.dilate(
                    comp_mask.astype(np.uint8),
                    cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)),
                )
                clean_fg[hole_restore > 0] = 0

    fg_ratio = float(clean_fg.mean())
    if fg_ratio < 0.02 or fg_ratio > 0.92:
        return np.zeros((h, w), dtype=np.uint8), False

    # Refine alpha boundary: remove 1px halo fringe and apply soft anti-aliasing
    alpha = (clean_fg * 255).astype(np.uint8)
    eroded = cv2.erode(alpha, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (3, 3)), iterations=1)
    soft = cv2.GaussianBlur(eroded, (3, 3), 0.75)
    # Keep interior solidly opaque while preserving smooth outer edge
    interior = cv2.erode(alpha, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (5, 5)), iterations=1)
    alpha_out = np.where(interior > 0, 255, soft).astype(np.uint8)
    return alpha_out, True


def _segment_grabcut_fallback(rgb: np.ndarray) -> np.ndarray:
    """Fallback segmentation for real-world photos with cluttered or non-uniform backgrounds."""
    h, w = rgb.shape[:2]
    max_side = 512
    scale = min(1.0, max_side / float(max(h, w)))
    sw, sh = max(32, int(round(w * scale))), max(32, int(round(h * scale)))
    small = cv2.resize(rgb, (sw, sh), interpolation=cv2.INTER_AREA)

    mask = np.zeros((sh, sw), dtype=np.uint8)
    margin_x = max(4, int(sw * 0.06))
    margin_y = max(4, int(sh * 0.06))
    rect = (margin_x, margin_y, max(10, sw - 2 * margin_x), max(10, sh - 2 * margin_y))

    bgd_model = np.zeros((1, 65), np.float64)
    fgd_model = np.zeros((1, 65), np.float64)

    try:
        bgr_small = cv2.cvtColor(small, cv2.COLOR_RGB2BGR)
        cv2.grabCut(bgr_small, mask, rect, bgd_model, fgd_model, 5, cv2.GC_INIT_WITH_RECT)
        fg_small = np.where((mask == cv2.GC_FGD) | (mask == cv2.GC_PR_FGD), 1, 0).astype(np.uint8)
    except cv2.error:
        fg_small = np.zeros((sh, sw), dtype=np.uint8)

    fg_ratio = float(fg_small.mean())
    if fg_ratio < 0.04 or fg_ratio > 0.94:
        # Final safe centered crop mask
        fallback = np.zeros((h, w), dtype=np.uint8)
        mx = int(w * 0.10)
        my = int(h * 0.10)
        fallback[my : h - my, mx : w - mx] = 255
        return fallback

    # Keep largest component
    n_fg, fg_labels, stats, _ = cv2.connectedComponentsWithStats(fg_small, connectivity=8)
    if n_fg > 1:
        largest = int(np.argmax(stats[1:, cv2.CC_STAT_AREA])) + 1
        fg_small = (fg_labels == largest).astype(np.uint8)

    close_k = cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7))
    fg_small = cv2.morphologyEx(fg_small, cv2.MORPH_CLOSE, close_k)

    alpha = cv2.resize((fg_small * 255).astype(np.uint8), (w, h), interpolation=cv2.INTER_LINEAR)
    alpha = cv2.GaussianBlur(alpha, (5, 5), 1.0)
    alpha = np.where(alpha >= 180, 255, np.where(alpha <= 40, 0, alpha)).astype(np.uint8)
    return alpha


def segment_garment(rgb: np.ndarray, existing_alpha: np.ndarray | None = None) -> np.ndarray:
    """Return an anti-aliased uint8 alpha mask (0..255) isolating the garment foreground."""
    if existing_alpha is not None:
        return existing_alpha

    alpha, reliable = _segment_uniform_background(rgb)
    if reliable:
        return alpha
    return _segment_grabcut_fallback(rgb)


def _classify_rgb_color(r: int, g: int, b: int) -> Tuple[str, ColorFamilyKey]:
    """
    Map an RGB swatch to a natural Czech color name and ColorFamilyKey.
    Distinguishes all 19 target wardrobe colors accurately.
    """
    rf, gf, bf = r / 255.0, g / 255.0, b / 255.0
    h_norm, s, v = colorsys.rgb_to_hsv(rf, gf, bf)
    hue = h_norm * 360.0

    # Compute CIE LAB (OpenCV scale: L 0..255, a/b centered at 128)
    swatch = np.uint8([[[r, g, b]]])
    lab = cv2.cvtColor(swatch, cv2.COLOR_RGB2LAB)[0, 0].astype(np.float32)
    L_pct = float(lab[0]) * (100.0 / 255.0)
    a_val = float(lab[1]) - 128.0
    b_val = float(lab[2]) - 128.0
    chroma = float(np.hypot(a_val, b_val))

    # 1. Very dark colors: distinguish Black vs Dark Olive vs Dark Brown vs Navy vs Burgundy vs Dark Grey
    if v < 0.24 or L_pct < 21.0:
        if s >= 0.28 and (hue <= 16.0 or hue >= 335.0) and a_val > 6.0:
            return "Vínová", "red"
        if s >= 0.28 and 195.0 <= hue <= 255.0 and b_val <= -8.5:
            return "Tmavě modrá", "blue"
        if 43.0 <= hue <= 105.0 and a_val <= 0.5 and b_val >= 6.0 and s >= 0.16 and v >= 0.16:
            return "Olivová", "green"
        if 12.0 <= hue < 43.0 and b_val > 2.5 and (r - b) >= 6 and s >= 0.14 and v >= 0.13:
            return "Tmavě hnědá", "neutral"
        if v >= 0.18 and s < 0.16 and chroma < 4.5:
            return "Tmavě šedá", "neutral"
        return "Černá", "neutral"

    # 2. Check denim/blue (washed blue jeans have low-to-medium chroma, dark navy needs clear blue)
    if 185.0 <= hue <= 255.0:
        if L_pct < 38.0:
            if s >= 0.28 and b_val <= -8.5:
                return "Tmavě modrá", "blue"
        elif L_pct >= 55.0:
            if b_val <= -4.5 and a_val <= 0.5 and (b - r) >= 14 and s >= 0.10:
                return "Světle modrá", "blue"
        else:
            if b_val <= -5.5 and s >= 0.14:
                return "Modrá", "blue"

    # 3. Check olive / khaki greens (dark/muted yellow-green with negative or near-zero LAB a*)
    if 43.0 <= hue <= 105.0 and s >= 0.14 and b_val >= 5.0 and a_val <= 0.5:
        if v < 0.62 and (hue <= 90.0 or s < 0.48):
            return "Olivová", "green"
        if hue >= 74.0:
            return "Zelená", "green"

    # 4. Warm browns / beige / cream / white / grey neutrals
    is_warm_hue = 15.0 <= hue <= 55.0
    if s < 0.13 and chroma < 8.5:
        if L_pct >= 74.0 and v >= 0.72:
            # Distinguish warm cream vs crisp white using LAB b* warmth
            if b_val >= 4.5:
                return "Krémová", "neutral"
            return "Bílá", "neutral"
        if L_pct <= 41.0:
            return "Tmavě šedá", "neutral"
        return "Šedá", "neutral"

    if is_warm_hue and s < 0.48:
        if L_pct >= 74.0 and v >= 0.72:
            if b_val >= 4.5:
                return "Krémová", "neutral"
            return "Bílá", "neutral"
        if L_pct >= 58.0 and s < 0.36:
            if L_pct >= 74.0 and b_val < 11.0:
                return "Krémová", "neutral"
            return "Béžová", "neutral"
        if L_pct < 36.0:
            return "Tmavě hnědá", "neutral"
        if L_pct < 58.0:
            return "Hnědá", "neutral"

    # Also catch low-saturation neutrals in other hues (e.g., cool dark charcoal grey)
    if s < 0.22 and chroma < 10.0:
        if L_pct >= 75.0:
            return ("Krémová" if b_val >= 4.5 else "Bílá"), "neutral"
        if L_pct <= 42.0:
            return "Tmavě šedá", "neutral"
        return "Šedá", "neutral"

    # 5. Chromatic colors by hue
    # Red / Burgundy / Pink
    if hue < 15.0 or hue >= 332.0:
        if v < 0.56 or L_pct < 40.0:
            return "Vínová", "red"
        if (hue >= 315.0 or (s < 0.52 and v > 0.65)):
            return "Růžová", "red"
        return "Červená", "red"

    # Pink / Magenta
    if 300.0 <= hue < 332.0:
        if v < 0.45:
            return "Vínová", "red"
        return "Růžová", "red"

    # Purple / Violet
    if 255.0 <= hue < 300.0:
        return "Fialová", "purple"

    # Blue
    if 175.0 <= hue < 255.0:
        if v < 0.38 or L_pct < 35.0:
            return "Tmavě modrá", "blue"
        if v >= 0.64 or L_pct >= 62.0:
            return "Světle modrá", "blue"
        return "Modrá", "blue"

    # Green / Olive
    if 75.0 <= hue < 175.0:
        if hue < 102.0 and (s < 0.45 or v < 0.50):
            return "Olivová", "green"
        return "Zelená", "green"

    # Yellow / Olive / Beige
    if 42.0 <= hue < 75.0:
        if v < 0.52:
            return "Olivová", "green"
        if s < 0.35:
            return "Béžová", "neutral"
        return "Žlutá", "warm"

    # Orange / Brown / Beige (15..42)
    if v < 0.35 or L_pct < 35.0:
        return "Tmavě hnědá", "neutral"
    if v < 0.60 or s < 0.55:
        return "Hnědá", "neutral"
    return "Oranžová", "warm"


def extract_dominant_color(rgb: np.ndarray, alpha_mask: np.ndarray) -> ColorInfo:
    """
    Extract dominant garment color strictly from interior foreground pixels,
    excluding background, boundary fringe, and extreme 5% darkest/lightest pixels.
    """
    fg_bin = (alpha_mask > 200).astype(np.uint8)
    # Erode slightly to avoid any edge/background bleed
    eroded = cv2.erode(fg_bin, cv2.getStructuringElement(cv2.MORPH_ELLIPSE, (7, 7)), iterations=1)
    if int(eroded.sum()) < 200:
        eroded = fg_bin

    pixels = rgb[eroded > 0]
    if pixels.shape[0] < 32:
        pixels = rgb.reshape(-1, 3)

    # Filter out 5% darkest and 5% lightest pixels by perceived luminance
    lum = 0.299 * pixels[:, 0] + 0.587 * pixels[:, 1] + 0.114 * pixels[:, 2]
    lo, hi = np.percentile(lum, [5, 95])
    trimmed = pixels[(lum >= lo) & (lum <= hi)]
    if trimmed.shape[0] < 32:
        trimmed = pixels

    # Deterministic subsample for fast K-means clustering
    rng = np.random.default_rng(42)
    max_samples = 8000
    if trimmed.shape[0] > max_samples:
        idx = rng.choice(trimmed.shape[0], size=max_samples, replace=False)
        sample = trimmed[idx]
    else:
        sample = trimmed

    # Cluster in LAB space (k=2 separates dominant fabric cleanly from deep shadow folds or graphics)
    sample_lab = cv2.cvtColor(sample.reshape(-1, 1, 3), cv2.COLOR_RGB2LAB).reshape(-1, 3).astype(np.float32)

    k = 2 if sample_lab.shape[0] >= 120 else 1
    if k > 1:
        criteria = (cv2.TERM_CRITERIA_EPS + cv2.TERM_CRITERIA_MAX_ITER, 25, 0.5)
        cv2.setRNGSeed(42)
        _, labels, _ = cv2.kmeans(
            sample_lab, k, None, criteria, 3, cv2.KMEANS_PP_CENTERS
        )
        labels_flat = labels.ravel()
        counts = np.bincount(labels_flat, minlength=k)
        dominant_cluster = int(np.argmax(counts))
        cluster_pixels = sample[labels_flat == dominant_cluster]
    else:
        cluster_pixels = sample

    med_rgb = np.median(cluster_pixels, axis=0).astype(int)
    r, g, b = int(med_rgb[0]), int(med_rgb[1]), int(med_rgb[2])
    color_name, color_family = _classify_rgb_color(r, g, b)

    # Glossy dark-brown / espresso leather reflects cool grey studio highlights on sheen,
    # while matte sections (cuffs/collar/lining/creases) carry unmistakable dark warm brown pigment.
    if color_name in ("Černá", "Tmavě šedá") and max(r, g, b) < 75:
        all_r = pixels[:, 0].astype(np.int32)
        all_g = pixels[:, 1].astype(np.int32)
        all_b = pixels[:, 2].astype(np.int32)
        dark_brown_mask = (
            (all_r - all_b >= 6)
            & (all_r >= all_g)
            & (all_g >= all_b)
            & (lum >= 15.0)
            & (lum <= 95.0)
        )
        if float(dark_brown_mask.mean()) >= 0.04:
            brown_med = np.median(pixels[dark_brown_mask], axis=0).astype(int)
            # Blend matte espresso swatch with dark body for authentic hex
            r = int(round(0.65 * brown_med[0] + 0.35 * r))
            g = int(round(0.65 * brown_med[1] + 0.35 * g))
            b = int(round(0.65 * brown_med[2] + 0.35 * b))
            color_name = "Tmavě hnědá"
            color_family = "neutral"

    color_hex = f"#{r:02X}{g:02X}{b:02X}"
    return ColorInfo(
        color_name=color_name,
        color_hex=color_hex,
        color_family=color_family,
        rgb=(r, g, b),
    )


def _tight_bbox(alpha: np.ndarray) -> Tuple[int, int, int, int]:
    """Return (x0, y0, x1, y1) inclusive-exclusive bounding box of foreground alpha."""
    h, w = alpha.shape
    ys, xs = np.where(alpha > 20)
    if ys.size == 0 or xs.size == 0:
        return 0, 0, w, h
    x0 = int(xs.min())
    y0 = int(ys.min())
    x1 = int(xs.max()) + 1
    y1 = int(ys.max()) + 1
    return x0, y0, x1, y1


def _build_cutout_rgba(rgb: np.ndarray, alpha: np.ndarray) -> Tuple[Image.Image, Image.Image, float]:
    """
    Build:
      1) Tight RGBA cutout with ~7% padding around bbox, max dim 900px (`_cutout.png`).
      2) Tight unpadded RGBA image for studio card & CLIP square rendering.
      3) Foreground pixel ratio inside the padded cutout.
    """
    x0, y0, x1, y1 = _tight_bbox(alpha)
    bw = max(1, x1 - x0)
    bh = max(1, y1 - y0)

    rgba_full = np.dstack([rgb, alpha])
    tight_crop = rgba_full[y0:y1, x0:x1]
    tight_pil = Image.fromarray(tight_crop, mode="RGBA")

    # Add uniform ~7% transparent padding around tight bbox
    pad_x = max(10, int(round(bw * CUTOUT_PADDING_RATIO)))
    pad_y = max(10, int(round(bh * CUTOUT_PADDING_RATIO)))
    padded_w = bw + 2 * pad_x
    padded_h = bh + 2 * pad_y

    cutout = Image.new("RGBA", (padded_w, padded_h), (0, 0, 0, 0))
    cutout.paste(tight_pil, (pad_x, pad_y), tight_pil)

    if max(cutout.width, cutout.height) > CUTOUT_MAX_DIM:
        cutout.thumbnail((CUTOUT_MAX_DIM, CUTOUT_MAX_DIM), Image.Resampling.LANCZOS)

    cutout_alpha = np.array(cutout.getchannel("A"), dtype=np.uint8)
    fg_ratio = float((cutout_alpha > 20).mean())
    return cutout, tight_pil, fg_ratio


def _build_studio_card(tight_rgba: Image.Image) -> Image.Image:
    """
    Create a 600x750 (4:5) studio card on warm neutral background #F6F5F2
    with the garment centered + subtle soft shadow.
    Standard/tall garments fill ~78% of card bounds; wide/short pieces (bbox_w / bbox_h > 1.25)
    expand horizontally up to 86% so they stay optically balanced next to tall trousers/jeans.
    """
    card = Image.new("RGBA", (CARD_WIDTH, CARD_HEIGHT), (*CARD_BG_RGB, 255))

    aspect_ratio = tight_rgba.width / max(1, tight_rgba.height)
    width_fill = CARD_WIDE_FILL_RATIO if aspect_ratio > CARD_WIDE_ASPECT_THRESHOLD else CARD_FILL_RATIO
    max_w = int(round(CARD_WIDTH * width_fill))
    max_h = int(round(CARD_HEIGHT * CARD_FILL_RATIO))
    scale = min(max_w / max(1, tight_rgba.width), max_h / max(1, tight_rgba.height))
    target_w = max(1, int(round(tight_rgba.width * scale)))
    target_h = max(1, int(round(tight_rgba.height * scale)))

    resized = tight_rgba.resize((target_w, target_h), Image.Resampling.LANCZOS)
    x = (CARD_WIDTH - target_w) // 2
    y = (CARD_HEIGHT - target_h) // 2

    # Ultra-subtle studio contact shadow for depth (also helps white garments pop on #F6F5F2)
    shadow_alpha = resized.getchannel("A").point(lambda p: int(p * 0.11))
    shadow_layer = Image.new("RGBA", (CARD_WIDTH, CARD_HEIGHT), (0, 0, 0, 0))
    shadow_patch = Image.new("RGBA", resized.size, (45, 42, 38, 255))
    shadow_patch.putalpha(shadow_alpha)
    shadow_layer.paste(shadow_patch, (x, min(CARD_HEIGHT - target_h, y + 8)))
    shadow_layer = shadow_layer.filter(ImageFilter.GaussianBlur(radius=14))

    card = Image.alpha_composite(card, shadow_layer)
    card.paste(resized, (x, y), resized)
    return card.convert("RGB")


def _build_clip_input_image(tight_rgba: Image.Image) -> Image.Image:
    """
    Build a clean square white-background product image (matching Fashion-CLIP training domain)
    with the garment tightly framed (~84% of canvas).
    """
    canvas_size = 448
    max_inner = int(round(canvas_size * 0.84))
    scale = min(max_inner / max(1, tight_rgba.width), max_inner / max(1, tight_rgba.height))
    tw = max(1, int(round(tight_rgba.width * scale)))
    th = max(1, int(round(tight_rgba.height * scale)))
    resized = tight_rgba.resize((tw, th), Image.Resampling.LANCZOS)

    canvas = Image.new("RGBA", (canvas_size, canvas_size), (255, 255, 255, 255))
    x = (canvas_size - tw) // 2
    y = (canvas_size - th) // 2
    canvas.paste(resized, (x, y), resized)
    return canvas.convert("RGB")


def process_garment_image(
    image_path: str | Path,
    output_dir: str | Path,
    item_uid: str | None = None,
) -> ProcessedImages:
    """
    Full image preprocessing step:
      - Loads image with EXIF auto-orientation
      - Segments garment foreground and extracts dominant garment color
      - Saves <uid>_orig<ext>, <uid>_cutout.png, <uid>_card.png into output_dir
      - Prepares a clean square studio RGB image for Fashion-CLIP classification
    """
    src = Path(image_path)
    if not src.exists():
        raise FileNotFoundError(f"Obrázek nebyl nalezen: {src}")

    out_dir = Path(output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)

    uid = item_uid or uuid.uuid4().hex[:12]
    orig_ext = src.suffix.lower()
    if orig_ext not in ALLOWED_ORIG_EXTS:
        orig_ext = ".jpg"

    rgb_img, existing_alpha = _load_exif_oriented_image(src)
    rgb_arr = np.array(rgb_img, dtype=np.uint8)

    alpha = segment_garment(rgb_arr, existing_alpha=existing_alpha)
    color = extract_dominant_color(rgb_arr, alpha)

    cutout_rgba, tight_rgba, fg_ratio = _build_cutout_rgba(rgb_arr, alpha)
    card_rgb = _build_studio_card(tight_rgba)
    clip_image = _build_clip_input_image(tight_rgba)

    original_filename = f"{uid}_orig{orig_ext}"
    processed_filename = f"{uid}_cutout.png"
    thumb_filename = f"{uid}_card.png"

    original_path = out_dir / original_filename
    cutout_path = out_dir / processed_filename
    card_path = out_dir / thumb_filename

    if orig_ext in (".jpg", ".jpeg"):
        rgb_img.save(original_path, format="JPEG", quality=92, optimize=True)
    elif orig_ext == ".webp":
        rgb_img.save(original_path, format="WEBP", quality=92)
    else:
        rgb_img.save(original_path, format="PNG")

    cutout_rgba.save(cutout_path, format="PNG", optimize=True)
    card_rgb.save(card_path, format="PNG", optimize=True)

    return ProcessedImages(
        original_filename=original_filename,
        processed_filename=processed_filename,
        thumb_filename=thumb_filename,
        original_path=original_path,
        cutout_path=cutout_path,
        card_path=card_path,
        clip_image=clip_image,
        color=color,
        fg_ratio_in_cutout=fg_ratio,
    )
