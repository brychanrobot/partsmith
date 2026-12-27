#!/usr/bin/env python3
"""Sub-pixel OpenCV/RANSAC curve & line fitting, periodic pitch, and 3D un-foreshortening CLI.

Run via:
  uv run --no-project --with opencv-python-headless --with numpy --with scipy --with pillow \\
    python3 cv_measure.py <subcommand> [options]

Coordinate & sign conventions (image space, +X right, +Y down, pixel centers at integers):
  - Ellipses: (cx, cy, a, b, theta_deg) with a >= b > 0 and theta_deg in (-90, 90]
    clockwise from +X to the major axis u_maj = (cos(theta), sin(theta)).
  - Lines: unit tangent t = (p2 - p1) / ||p2 - p1||, canonical unit normal
    n = (-t_y, t_x) (+90 deg clockwise from p1 -> p2; for a left-to-right line,
    +n points downward +Y), normalized implicit equation n_x*x + n_y*y + c = 0.
  - Gradient modes along normal n:
      grad_pos: dark-to-bright transition along +n (positive dI/ds)
      grad_neg: bright-to-dark transition along +n (negative dI/ds)
      grad_abs: strongest edge regardless of sign
      dark_valley / bright_peak: local minimum / maximum along normal
"""
import argparse
import json
import math
import sys
from pathlib import Path

import cv2
import numpy as np
from PIL import Image, ImageDraw, ImageOps
from scipy.ndimage import gaussian_filter1d, map_coordinates
from scipy.signal import find_peaks


# ==============================================================================
# Parsing & Validation Helpers
# ==============================================================================

def require_finite(val, label="value"):
    v = float(val)
    if not math.isfinite(v):
        raise ValueError(f"{label} must be finite, got {val!r}")
    return v


def require_positive(val, label="value"):
    v = require_finite(val, label)
    if v <= 0.0:
        raise ValueError(f"{label} must be > 0, got {val!r}")
    return v


def require_non_negative(val, label="value"):
    v = require_finite(val, label)
    if v < 0.0:
        raise ValueError(f"{label} must be >= 0, got {val!r}")
    return v


def parse_floats(text, count=None, label="values"):
    parts = [p.strip() for p in text.split(",") if p.strip() != ""]
    vals = [require_finite(p, label) for p in parts]
    if count is not None and len(vals) != count:
        raise ValueError(f"Expected {count} comma-separated {label}, got {len(vals)}: {text!r}")
    return vals


def validate_rgb(vals, label="bg"):
    if not isinstance(vals, (list, tuple)) or len(vals) != 3:
        raise ValueError(f"{label} must be a 3-element RGB sequence [r, g, b], got {vals!r}")
    out = []
    for v in vals:
        fv = require_finite(v, label)
        if not (0.0 <= fv <= 255.0):
            raise ValueError(f"{label} channel must be in [0, 255], got {v!r}")
        out.append(int(round(fv)))
    return tuple(out)


def parse_rgb(text):
    return validate_rgb(parse_floats(text, 3, "RGB r,g,b"), label="bg")


def parse_point(seq, label="point"):
    if not isinstance(seq, (list, tuple)) or len(seq) != 2:
        raise ValueError(f"{label} must be a 2-element [x, y] sequence, got {seq!r}")
    return [require_finite(seq[0], f"{label}.x"), require_finite(seq[1], f"{label}.y")]


def parse_box(seq, label="box"):
    if not isinstance(seq, (list, tuple)) or len(seq) != 4:
        raise ValueError(f"{label} must be a 4-element [x0, y0, x1, y1] sequence, got {seq!r}")
    vals = [require_finite(v, label) for v in seq]
    if vals[2] <= vals[0] or vals[3] <= vals[1]:
        raise ValueError(f"{label} must satisfy x1 > x0 and y1 > y0, got {vals}")
    return vals


def parse_points(text):
    pts = []
    for tok in text.split(";"):
        tok = tok.strip()
        if not tok:
            continue
        x, y = parse_floats(tok, 2, "point x,y")
        pts.append([x, y])
    if len(pts) < 5:
        raise ValueError(f"Expected at least 5 boundary points separated by ';', got {len(pts)}")
    return np.asarray(pts, dtype=np.float64)


def normalize_angle_rad(th):
    """Normalize ellipse orientation to (-pi/2, pi/2]."""
    th = (th + math.pi / 2.0) % math.pi - math.pi / 2.0
    if th <= -math.pi / 2.0:
        th += math.pi
    return float(th)


def parse_ellipse_tuple(values):
    if not isinstance(values, (list, tuple)) or len(values) != 5:
        raise ValueError(f"Ellipse requires 5 values (cx,cy,a,b,theta_deg), got {values!r}")
    cx, cy, a, b, th_deg = [require_finite(v, "ellipse") for v in values]
    if a <= 0.0 or b <= 0.0:
        raise ValueError(f"Ellipse semi-axes must be positive, got a={a}, b={b}")
    if b > a:
        a, b = b, a
        th_deg += 90.0
    th_rad = normalize_angle_rad(math.radians(th_deg))
    return (cx, cy, a, b, th_rad)


def ellipse_to_dict(ell, extra=None):
    cx, cy, a, b, th = ell
    ratio = float(np.clip(b / a, 0.0, 1.0)) if a > 0 else 0.0
    out = {
        "cx": round(float(cx), 4),
        "cy": round(float(cy), 4),
        "a": round(float(a), 4),
        "b": round(float(b), 4),
        "major_px": round(float(2.0 * a), 4),
        "minor_px": round(float(2.0 * b), 4),
        "axis_ratio": round(ratio, 5),
        "theta_deg": round(float(math.degrees(th)), 4),
        "tilt_deg": round(float(math.degrees(math.acos(ratio))), 4),
    }
    if extra:
        out.update(extra)
    return out


def default_max_axis(im_size, override=None):
    if override is not None:
        return require_positive(override, "max_axis")
    return float(max(4000.0, 4.0 * max(im_size)))


def require_key(mapping, key, ctx):
    if not isinstance(mapping, dict) or key not in mapping:
        raise ValueError(f"{ctx}: missing required key {key!r}")
    return mapping[key]


# ==============================================================================
# Image Loading & Scalar Field Extraction
# ==============================================================================

def load_image_rgba(path):
    with Image.open(path) as raw:
        return ImageOps.exif_transpose(raw).convert("RGBA")


def composite_rgb(im_rgba, bg=(240, 240, 240)):
    """Alpha-composite RGBA image onto a flat RGB background to avoid transparent RGB garbage."""
    bg_im = Image.new("RGBA", im_rgba.size, (int(bg[0]), int(bg[1]), int(bg[2]), 255))
    bg_im.alpha_composite(im_rgba)
    return np.asarray(bg_im.convert("RGB"), dtype=np.uint8)


def extract_field(im_rgba, channel="gray", blur_sigma=0.8, bg=(240, 240, 240)):
    """Extract a 2D float32 scalar field and apply Gaussian smoothing once."""
    blur_sigma = require_non_negative(blur_sigma, "blur_sigma")
    ch = channel.strip().lower()
    if ch == "alpha":
        field = np.asarray(im_rgba, dtype=np.float32)[..., 3]
    else:
        rgb = composite_rgb(im_rgba, bg=bg).astype(np.float32)
        r, g, b = rgb[..., 0], rgb[..., 1], rgb[..., 2]
        if ch == "gray":
            field = 0.299 * r + 0.587 * g + 0.114 * b
        elif ch == "r":
            field = r
        elif ch == "g":
            field = g
        elif ch == "b":
            field = b
        elif ch == "green-diff":
            field = g - 0.55 * r - 0.45 * b
        elif ch == "red-diff":
            field = r - 0.50 * g - 0.50 * b
        elif ch == "blue-diff":
            field = b - 0.50 * r - 0.50 * g
        elif ch == "sat":
            hsv = cv2.cvtColor(rgb.astype(np.uint8), cv2.COLOR_RGB2HSV)
            field = hsv[..., 1].astype(np.float32)
        elif ch.startswith("rgb:"):
            wr, wg, wb = parse_floats(ch[4:], 3, "rgb weights wr,wg,wb")
            field = wr * r + wg * g + wb * b
        else:
            raise ValueError(
                f"Unknown channel {channel!r}. Expected gray, r, g, b, green-diff, "
                "red-diff, blue-diff, sat, alpha, or rgb:wr,wg,wb."
            )
    if blur_sigma > 0.0:
        field = cv2.GaussianBlur(field, (0, 0), sigmaX=blur_sigma)
    return np.ascontiguousarray(field, dtype=np.float32)


def clamp_crop(crop, width, height):
    """Validate crop intersects [0, width] x [0, height] and return clamped integer box."""
    if crop is None:
        return (0, 0, width, height)
    rx0, ry0, rx1, ry1 = parse_box(crop, "crop")
    x0 = int(round(rx0))
    y0 = int(round(ry0))
    x1 = int(round(rx1))
    y1 = int(round(ry1))
    if x1 <= x0 or y1 <= y0:
        raise ValueError(f"crop rounded to empty region: {(x0, y0, x1, y1)}")
    cx0 = max(0, x0)
    cy0 = max(0, y0)
    cx1 = min(width, x1)
    cy1 = min(height, y1)
    if cx1 <= cx0 or cy1 <= cy0:
        raise ValueError(
            f"crop {(x0, y0, x1, y1)} does not intersect image bounds [0,{width}] x [0,{height}]"
        )
    return (cx0, cy0, cx1, cy1)


# ==============================================================================
# 1D Sub-Pixel Feature Localization
# ==============================================================================

VALID_MODES = ("dark_valley", "bright_peak", "grad_pos", "grad_neg", "grad_abs")


def locate_subpixel_feature(prof, offsets, mode="dark_valley", min_prom=6.0):
    """Find dominant local peak along sampled offsets with 3-point parabolic refinement."""
    if len(prof) < 5:
        return None
    step = float(offsets[1] - offsets[0])
    if not math.isfinite(step) or step <= 0.0:
        return None
    if mode == "dark_valley":
        sig = -prof
    elif mode == "bright_peak":
        sig = prof
    elif mode == "grad_pos":
        sig = np.gradient(prof, step)
    elif mode == "grad_neg":
        sig = -np.gradient(prof, step)
    elif mode == "grad_abs":
        sig = np.abs(np.gradient(prof, step))
    else:
        raise ValueError(f"Unknown mode {mode!r}; expected one of {VALID_MODES}")

    if not np.all(np.isfinite(sig)):
        return None
    peaks, _ = find_peaks(sig, prominence=max(0.0, float(min_prom)))
    if len(peaks) == 0:
        return None
    k = int(peaks[int(np.argmax(sig[peaks]))])
    if k <= 0 or k >= len(sig) - 1:
        return None
    ym, y0v, yp = float(sig[k - 1]), float(sig[k]), float(sig[k + 1])
    denom = ym - 2.0 * y0v + yp
    if y0v >= ym and y0v >= yp and denom < -1e-6:
        delta = float(np.clip(0.5 * (ym - yp) / denom, -0.5, 0.5))
    else:
        delta = 0.0
    return float(offsets[k] + delta * step)


def sample_profile(field, xs, ys):
    """Fast bilinear sampling on a pre-smoothed scalar field (never order=3 in loops)."""
    return map_coordinates(field, [ys, xs], order=1, mode="nearest")


# ==============================================================================
# Distractor Mask Builder
# ==============================================================================

def build_mask_fn(keep_box=None, exclude_boxes=None, exclude_angles=None,
                  exclude_ellipses=None, ref_center=None):
    keep = tuple(parse_box(keep_box, "keep_box")) if keep_box is not None else None
    ex_boxes = [tuple(parse_box(b, "exclude_box")) for b in (exclude_boxes or [])]
    ex_angles = []
    for rng in (exclude_angles or []):
        if not isinstance(rng, (list, tuple)) or len(rng) != 2:
            raise ValueError(f"exclude_angle must be [deg0, deg1], got {rng!r}")
        a0, a1 = require_finite(rng[0], "exclude_angle"), require_finite(rng[1], "exclude_angle")
        if a1 - a0 >= 360.0:
            ex_angles.append((0.0, 360.0, True))
        else:
            ex_angles.append((a0 % 360.0, a1 % 360.0, False))
    ex_ells = []
    for e in (exclude_ellipses or []):
        cx, cy, a, b, th, scale = e
        ex_ells.append((float(cx), float(cy), float(a), float(b), float(th), require_positive(scale, "exclude_ellipse.scale")))

    def mask_fn(x, y):
        if keep is not None:
            if not (keep[0] <= x <= keep[2] and keep[1] <= y <= keep[3]):
                return False
        for bx0, by0, bx1, by1 in ex_boxes:
            if bx0 <= x <= bx1 and by0 <= y <= by1:
                return False
        if ex_angles and ref_center is not None:
            ang = math.degrees(math.atan2(y - ref_center[1], x - ref_center[0])) % 360.0
            for a0, a1, full in ex_angles:
                if full:
                    return False
                if a0 <= a1:
                    if a0 <= ang <= a1:
                        return False
                else:
                    if ang >= a0 or ang <= a1:
                        return False
        for ecx, ecy, ea, eb, eth, escale in ex_ells:
            dx, dy = x - ecx, y - ecy
            c, s = math.cos(eth), math.sin(eth)
            u = dx * c + dy * s
            v = -dx * s + dy * c
            if math.hypot(u / ea, v / eb) < escale:
                return False
        return True

    return mask_fn


# ==============================================================================
# Ellipse Fitting (cv2.fitEllipseDirect + Sampson RANSAC + IRLS)
# ==============================================================================

def cv_fit_ellipse(pts, max_axis=None, min_axis=0.5):
    """Fit ellipse via Fitzgibbon direct solver. Returns (cx, cy, a, b, theta_rad) with a >= b."""
    pts = np.asarray(pts, dtype=np.float32)
    if len(pts) < 5 or not np.all(np.isfinite(pts)):
        return None
    try:
        (cx, cy), (w, h), angle_deg = cv2.fitEllipseDirect(pts)
    except Exception:
        return None
    if not np.isfinite([cx, cy, w, h, angle_deg]).all() or w <= 0 or h <= 0:
        return None
    if w >= h:
        a, b = w / 2.0, h / 2.0
        th = math.radians(angle_deg)
    else:
        a, b = h / 2.0, w / 2.0
        th = math.radians(angle_deg + 90.0)
    if max_axis is not None and a > max_axis:
        return None
    if min_axis is not None and b < min_axis:
        return None
    th = normalize_angle_rad(th)
    return (float(cx), float(cy), float(a), float(b), float(th))


def sampson_dist(pts, ell):
    """First-order orthogonal (Sampson) distance from points to an ellipse in pixels."""
    cx, cy, a, b, th = ell
    dx, dy = pts[:, 0] - cx, pts[:, 1] - cy
    c, s = math.cos(th), math.sin(th)
    u = dx * c + dy * s
    v = -dx * s + dy * c
    f = (u / a) ** 2 + (v / b) ** 2 - 1.0
    gn = 2.0 * np.sqrt((u / (a * a)) ** 2 + (v / (b * b)) ** 2 + 1e-12)
    return np.abs(f) / gn


def ransac_ellipse(pts, thresh=1.5, n_iter=600, max_axis=4000.0, min_axis=2.0, seed=42):
    """6-point RANSAC ellipse fit scored by inlier count then mean Sampson error + 4 IRLS refits."""
    pts = np.asarray(pts, dtype=np.float64)
    if len(pts) < 6:
        return None, np.zeros(len(pts), dtype=bool), float("nan")
    rng = np.random.default_rng(seed)
    best_inl = np.zeros(len(pts), dtype=bool)
    best_cnt = 0
    best_ell = None
    best_err = 1e9
    for _ in range(n_iter):
        ell = cv_fit_ellipse(pts[rng.choice(len(pts), 6, replace=False)], max_axis=max_axis, min_axis=min_axis)
        if ell is None:
            continue
        d = sampson_dist(pts, ell)
        inl = d < thresh
        cnt = int(inl.sum())
        if cnt < 6:
            continue
        err = float(d[inl].mean())
        if cnt > best_cnt or (cnt == best_cnt and err < best_err):
            best_inl, best_cnt, best_ell, best_err = inl, cnt, ell, err
    if best_ell is None:
        return None, np.zeros(len(pts), dtype=bool), float("nan")
    for _ in range(4):
        if int(best_inl.sum()) < 6:
            break
        ell = cv_fit_ellipse(pts[best_inl], max_axis=max_axis, min_axis=min_axis)
        if ell is None:
            break
        best_ell = ell
        new_inl = sampson_dist(pts, best_ell) < thresh
        if int(new_inl.sum()) >= 6:
            best_inl = new_inl
    rms = float(np.sqrt(np.mean(sampson_dist(pts[best_inl], best_ell) ** 2)))
    return best_ell, best_inl, rms


def snap_radial_profile(field, ell0, n_angles=240, search_half=14.0,
                        mode="dark_valley", min_prom=6.0, mask_fn=None):
    """Sample 1D profiles along outward ellipse normals and localize sub-pixel features."""
    search_half = require_positive(search_half, "search_half")
    cx0, cy0, a0, b0, th0 = ell0
    c, s = math.cos(th0), math.sin(th0)
    n_steps = max(9, int(round(search_half * 8.0)) + 1)
    dr = np.linspace(-search_half, search_half, n_steps)
    pts = []
    for phi in np.linspace(0.0, 2.0 * math.pi, n_angles, endpoint=False):
        u0, v0 = a0 * math.cos(phi), b0 * math.sin(phi)
        x0 = cx0 + u0 * c - v0 * s
        y0 = cy0 + u0 * s + v0 * c
        if mask_fn is not None and not mask_fn(x0, y0):
            continue
        nu, nv = u0 / (a0 * a0), v0 / (b0 * b0)
        nx, ny = nu * c - nv * s, nu * s + nv * c
        nrm = math.hypot(nx, ny)
        if nrm < 1e-12:
            continue
        nx, ny = nx / nrm, ny / nrm
        prof = sample_profile(field, x0 + dr * nx, y0 + dr * ny)
        r_best = locate_subpixel_feature(prof, dr, mode=mode, min_prom=min_prom)
        if r_best is not None:
            sx, sy = x0 + r_best * nx, y0 + r_best * ny
            if mask_fn is not None and not mask_fn(sx, sy):
                continue
            pts.append([sx, sy])
    return np.asarray(pts, dtype=np.float64).reshape(-1, 2)


def fit_ellipse_iterative(field, ell0, n_angles=240, search_half=14.0, refine_half=None,
                          mode="dark_valley", min_prom=6.0, thresh=1.5, refine_thresh=None,
                          passes=4, mask_fn=None, n_iter=600, max_axis=4000.0, min_axis=2.0,
                          seed=42):
    """Multi-pass radial snap + RANSAC ellipse fit shrinking search_half and thresh after pass 0."""
    search_half = require_positive(search_half, "search_half")
    thresh = require_positive(thresh, "thresh")
    if refine_half is None:
        refine_half = max(3.5, search_half * 0.45)
    else:
        refine_half = require_positive(refine_half, "refine_half")
    if refine_thresh is None:
        refine_thresh = max(0.6, thresh * 0.65)
    else:
        refine_thresh = require_positive(refine_thresh, "refine_thresh")
    ell = ell0
    inl = np.zeros(0, dtype=bool)
    pts = np.zeros((0, 2), dtype=np.float64)
    rms = float("nan")
    warnings = []
    fitted = False
    passes = max(1, int(passes))
    for it in range(passes):
        sh = search_half if it == 0 else refine_half
        th_px = thresh if it == 0 else refine_thresh
        cand_pts = snap_radial_profile(
            field, ell, n_angles=n_angles, search_half=sh,
            mode=mode, min_prom=min_prom, mask_fn=mask_fn,
        )
        if len(cand_pts) < 6:
            warnings.append(f"pass {it}: only {len(cand_pts)} snapped points (< 6); stopping early")
            break
        cand_ell, cand_inl, cand_rms = ransac_ellipse(
            cand_pts, thresh=th_px, n_iter=n_iter,
            max_axis=max_axis, min_axis=min_axis, seed=seed + it,
        )
        if cand_ell is None:
            warnings.append(f"pass {it}: RANSAC failed to find valid ellipse; stopping early")
            break
        ell, pts, inl, rms = cand_ell, cand_pts, cand_inl, cand_rms
        fitted = True
    return ell, pts, inl, rms, warnings, fitted


# ==============================================================================
# Line Fitting (2-Point RANSAC + SVD Total Least Squares)
# ==============================================================================

def fit_line_tls(pts, ref_dir=None):
    """Fit normalized line (nx, ny, c) via SVD TLS with canonical sign n = (-t_y, t_x)."""
    pts = np.asarray(pts, dtype=np.float64)
    ctr = pts.mean(axis=0)
    _, _, vt = np.linalg.svd(pts - ctr, full_matrices=False)
    t = vt[0]
    if ref_dir is not None and float(np.dot(t, ref_dir)) < 0.0:
        t = -t
    n = np.array([-t[1], t[0]], dtype=np.float64)
    n /= np.linalg.norm(n)
    c = -float(np.dot(n, ctr))
    return (float(n[0]), float(n[1]), float(c)), t, n


def line_point_dist(pts, line):
    nx, ny, c = line
    return np.abs(pts[:, 0] * nx + pts[:, 1] * ny + c)


def project_point_to_line(pt, line):
    nx, ny, c = line
    d = nx * pt[0] + ny * pt[1] + c
    return np.array([pt[0] - d * nx, pt[1] - d * ny], dtype=np.float64)


def ransac_line(pts, ref_dir, thresh=0.8, n_iter=400, seed=42):
    """2-point RANSAC line fit + 3 IRLS TLS refits."""
    pts = np.asarray(pts, dtype=np.float64)
    if len(pts) < 2:
        return None, np.zeros(len(pts), dtype=bool), float("nan")
    rng = np.random.default_rng(seed)
    best_inl = np.zeros(len(pts), dtype=bool)
    best_cnt = 0
    best_err = 1e9
    best_line = None
    for _ in range(n_iter):
        i, j = rng.choice(len(pts), 2, replace=False)
        d = pts[j] - pts[i]
        ln = float(np.hypot(d[0], d[1]))
        if ln < 1e-6:
            continue
        n = np.array([-d[1] / ln, d[0] / ln], dtype=np.float64)
        c = -float(np.dot(n, pts[i]))
        dist = np.abs(pts[:, 0] * n[0] + pts[:, 1] * n[1] + c)
        inl = dist < thresh
        cnt = int(inl.sum())
        if cnt < 2:
            continue
        err = float(dist[inl].mean())
        if cnt > best_cnt or (cnt == best_cnt and err < best_err):
            best_inl, best_cnt, best_err = inl, cnt, err
            best_line = (float(n[0]), float(n[1]), float(c))
    if best_line is None:
        return None, np.zeros(len(pts), dtype=bool), float("nan")
    for _ in range(3):
        if int(best_inl.sum()) < 2:
            break
        best_line, _, _ = fit_line_tls(pts[best_inl], ref_dir=ref_dir)
        new_inl = line_point_dist(pts, best_line) < thresh
        if int(new_inl.sum()) >= 2:
            best_inl = new_inl
    rms = float(np.sqrt(np.mean(line_point_dist(pts[best_inl], best_line) ** 2)))
    return best_line, best_inl, rms


def snap_line(field, p1, p2, n_samples=80, search_half=7.0, mode="dark_valley", min_prom=4.0):
    search_half = require_positive(search_half, "search_half")
    p1 = np.asarray(p1, dtype=np.float64)
    p2 = np.asarray(p2, dtype=np.float64)
    d = p2 - p1
    length = float(np.hypot(d[0], d[1]))
    if length < 1e-6:
        raise ValueError("Line endpoints p1 and p2 must be distinct")
    t = d / length
    n = np.array([-t[1], t[0]], dtype=np.float64)
    n_steps = max(9, int(round(search_half * 8.0)) + 1)
    ds = np.linspace(-search_half, search_half, n_steps)
    pts = []
    for alpha in np.linspace(0.05, 0.95, n_samples):
        bp = p1 + alpha * d
        prof = sample_profile(field, bp[0] + ds * n[0], bp[1] + ds * n[1])
        s_best = locate_subpixel_feature(prof, ds, mode=mode, min_prom=min_prom)
        if s_best is not None:
            pts.append(bp + s_best * n)
    return np.asarray(pts, dtype=np.float64).reshape(-1, 2)


def fit_line_iterative(field, p1, p2, n_samples=80, search_half=7.0, refine_half=None,
                       mode="dark_valley", min_prom=4.0, thresh=0.8, refine_thresh=None,
                       passes=2, n_iter=400, seed=42):
    search_half = require_positive(search_half, "search_half")
    thresh = require_positive(thresh, "thresh")
    p1_cur = np.asarray(parse_point(p1, "p1"), dtype=np.float64)
    p2_cur = np.asarray(parse_point(p2, "p2"), dtype=np.float64)
    d = p2_cur - p1_cur
    ln = float(np.hypot(d[0], d[1]))
    if ln < 1e-6:
        raise ValueError("Line endpoints p1 and p2 must be distinct")
    ref_dir = d / ln
    if refine_half is None:
        refine_half = max(2.5, search_half * 0.5)
    else:
        refine_half = require_positive(refine_half, "refine_half")
    if refine_thresh is None:
        refine_thresh = max(0.4, thresh * 0.7)
    else:
        refine_thresh = require_positive(refine_thresh, "refine_thresh")
    line = None
    pts = np.zeros((0, 2), dtype=np.float64)
    inl = np.zeros(0, dtype=bool)
    rms = float("nan")
    warnings = []
    for it in range(max(1, int(passes))):
        sh = search_half if it == 0 else refine_half
        th_px = thresh if it == 0 else refine_thresh
        cand_pts = snap_line(
            field, p1_cur, p2_cur, n_samples=n_samples,
            search_half=sh, mode=mode, min_prom=min_prom,
        )
        if len(cand_pts) < 2:
            warnings.append(f"pass {it}: only {len(cand_pts)} snapped points (< 2); stopping early")
            break
        cand_line, cand_inl, cand_rms = ransac_line(
            cand_pts, ref_dir=ref_dir, thresh=th_px, n_iter=n_iter, seed=seed + it,
        )
        if cand_line is None:
            warnings.append(f"pass {it}: RANSAC failed to fit line; stopping early")
            break
        line, pts, inl, rms = cand_line, cand_pts, cand_inl, cand_rms
        next_p1 = project_point_to_line(p1_cur, line)
        next_p2 = project_point_to_line(p2_cur, line)
        if float(np.linalg.norm(next_p2 - next_p1)) < 1e-3:
            warnings.append(f"pass {it}: projected endpoints collapsed; keeping previous fit")
            break
        p1_cur, p2_cur = next_p1, next_p2
    return line, p1_cur, p2_cur, pts, inl, rms, warnings


def line_to_dict(line, p1, p2, extra=None):
    nx, ny, c = line
    tx, ty = ny, -nx
    out = {
        "nx": round(float(nx), 6),
        "ny": round(float(ny), 6),
        "c": round(float(c), 4),
        "dir": [round(float(tx), 6), round(float(ty), 6)],
        "normal": [round(float(nx), 6), round(float(ny), 6)],
        "angle_deg": round(float(math.degrees(math.atan2(ty, tx))), 4),
        "p1": [round(float(p1[0]), 3), round(float(p1[1]), 3)],
        "p2": [round(float(p2[0]), 3), round(float(p2[1]), 3)],
    }
    if extra:
        out.update(extra)
    return out


# ==============================================================================
# Periodic Pitch Measurement
# ==============================================================================

def measure_pitch(field, p1, p2, half_width=4.0, n_strips=11, detrend_sigma=10.0,
                  mode="dark_valley", min_dist=3.0, min_prom=3.0):
    half_width = require_non_negative(half_width, "half_width")
    detrend_sigma = require_non_negative(detrend_sigma, "detrend_sigma")
    min_dist = require_positive(min_dist, "min_dist")
    min_prom = require_non_negative(min_prom, "min_prom")
    p1 = np.asarray(parse_point(p1, "p1"), dtype=np.float64)
    p2 = np.asarray(parse_point(p2, "p2"), dtype=np.float64)
    d = p2 - p1
    length = float(np.hypot(d[0], d[1]))
    if length < 2.0:
        raise ValueError("Pitch segment length must be >= 2 px")
    t = d / length
    n = np.array([-t[1], t[0]], dtype=np.float64)
    step = 0.25
    s_grid = np.linspace(0.0, length, max(9, int(round(length / step)) + 1))
    actual_step = float(s_grid[1] - s_grid[0])
    offsets = np.array([0.0]) if n_strips <= 1 else np.linspace(-half_width, half_width, int(n_strips))
    profs = []
    for off in offsets:
        base = p1 + off * n
        xs = base[0] + s_grid * t[0]
        ys = base[1] + s_grid * t[1]
        profs.append(sample_profile(field, xs, ys))
    mean_prof = np.mean(profs, axis=0)
    if detrend_sigma > 0.0:
        trend = gaussian_filter1d(mean_prof, sigma=detrend_sigma / actual_step, mode="nearest")
        detrended = mean_prof - trend
    else:
        detrended = mean_prof - np.median(mean_prof)
    if mode == "dark_valley":
        sig = -detrended
    elif mode == "bright_peak":
        sig = detrended
    else:
        raise ValueError(f"Pitch mode must be 'dark_valley' or 'bright_peak', got {mode!r}")

    dist_samples = max(1, int(round(min_dist / actual_step)))
    idx, _ = find_peaks(sig, distance=dist_samples, prominence=min_prom)
    peak_s = []
    for k in idx:
        if 0 < k < len(sig) - 1:
            ym, y0v, yp = float(sig[k - 1]), float(sig[k]), float(sig[k + 1])
            denom = ym - 2.0 * y0v + yp
            if y0v >= ym and y0v >= yp and denom < -1e-6:
                delta = float(np.clip(0.5 * (ym - yp) / denom, -0.5, 0.5))
            else:
                delta = 0.0
            peak_s.append(float(s_grid[k] + delta * actual_step))
        else:
            peak_s.append(float(s_grid[k]))
    peak_pts = [p1 + s * t for s in peak_s]
    spacings = np.diff(peak_s) if len(peak_s) >= 2 else np.zeros(0, dtype=np.float64)
    result = {
        "count": int(len(peak_s)),
        "p1": [round(float(p1[0]), 3), round(float(p1[1]), 3)],
        "p2": [round(float(p2[0]), 3), round(float(p2[1]), 3)],
        "dir": [round(float(t[0]), 6), round(float(t[1]), 6)],
        "peak_positions_px": [round(float(s), 3) for s in peak_s],
        "peak_points": [[round(float(p[0]), 3), round(float(p[1]), 3)] for p in peak_pts],
        "spacings_px": [round(float(v), 3) for v in spacings],
        "median_px": round(float(np.median(spacings)), 4) if len(spacings) else None,
        "mean_px": round(float(np.mean(spacings)), 4) if len(spacings) else None,
        "std_px": round(float(np.std(spacings)), 4) if len(spacings) else None,
        "iqr_px": round(float(np.percentile(spacings, 75) - np.percentile(spacings, 25)), 4) if len(spacings) else None,
    }
    return result, peak_pts


# ==============================================================================
# 3D Orthographic Projection & Conjugate Axis Math
# ==============================================================================

def ellipse_axes(ell):
    _, _, a, b, th = ell
    u_maj = np.array([math.cos(th), math.sin(th)], dtype=np.float64)
    u_min = np.array([-math.sin(th), math.cos(th)], dtype=np.float64)
    return a, b, u_maj, u_min


def ellipse_radius_along(ell, u):
    """Radius of ellipse from its center along direction u (auto-normalized)."""
    u = np.asarray(u, dtype=np.float64)
    nrm = float(np.linalg.norm(u))
    if nrm < 1e-12:
        raise ValueError("Direction vector must be non-zero")
    u = u / nrm
    a, b, u_maj, u_min = ellipse_axes(ell)
    denom = math.hypot(float(np.dot(u, u_maj)) / a, float(np.dot(u, u_min)) / b)
    return 1.0 / denom


def conjugate_direction(ell, u):
    """Unit direction in the image corresponding to 90 deg rotation in the circle's 3D plane."""
    u = np.asarray(u, dtype=np.float64)
    nrm = float(np.linalg.norm(u))
    if nrm < 1e-12:
        raise ValueError("Direction vector must be non-zero")
    u = u / nrm
    a, b, u_maj, u_min = ellipse_axes(ell)
    w_maj = float(np.dot(u, u_maj)) / a
    w_min = float(np.dot(u, u_min)) / b
    v_perp = (-w_min) * a * u_maj + w_maj * b * u_min
    v_perp /= np.linalg.norm(v_perp)
    return v_perp


def unproject_vector_mm(ell, diam_mm, v):
    """True 3D length (mm) of vector v lying parallel to the plane of calibrated ellipse ell."""
    diam_mm = require_positive(diam_mm, "diam_mm")
    v = np.asarray(v, dtype=np.float64)
    a, b, u_maj, u_min = ellipse_axes(ell)
    return (diam_mm / 2.0) * math.hypot(
        float(np.dot(v, u_maj)) / a,
        float(np.dot(v, u_min)) / b,
    )


def angle_3d_in_plane(ell, v1, v2):
    """True 3D angle (deg) between vectors v1 and v2 lying parallel to the plane of ellipse ell."""
    a, b, u_maj, u_min = ellipse_axes(ell)
    w1 = np.array([np.dot(v1, u_maj) / a, np.dot(v1, u_min) / b], dtype=np.float64)
    w2 = np.array([np.dot(v2, u_maj) / a, np.dot(v2, u_min) / b], dtype=np.float64)
    n1, n2 = float(np.linalg.norm(w1)), float(np.linalg.norm(w2))
    if n1 < 1e-12 or n2 < 1e-12:
        raise ValueError("Vectors must be non-zero")
    cos_a = float(np.clip(np.dot(w1, w2) / (n1 * n2), -1.0, 1.0))
    return math.degrees(math.acos(cos_a))


def line_intersect(l1, l2):
    a1, b1, c1 = l1
    a2, b2, c2 = l2
    det = a1 * b2 - a2 * b1
    if abs(det) < 1e-9:
        raise ValueError("Lines are parallel or nearly parallel; no unique intersection")
    x = (b1 * c2 - b2 * c1) / det
    y = (c1 * a2 - c2 * a1) / det
    return np.array([x, y], dtype=np.float64)


def line_span_along(l1, l2, eval_pt, u_dir):
    """Intersect ray eval_pt + s * u_dir with l1 and l2, returning pA, pB, vector, and signed_px."""
    u = np.asarray(u_dir, dtype=np.float64)
    nrm = float(np.linalg.norm(u))
    if nrm < 1e-12:
        raise ValueError("dir_vec must be non-zero")
    u = u / nrm
    p0 = np.asarray(eval_pt, dtype=np.float64)

    def hit(line):
        nx, ny, c = line
        denom = nx * u[0] + ny * u[1]
        if abs(denom) < 1e-9:
            raise ValueError("Direction vector is parallel to target line")
        s = -(nx * p0[0] + ny * p0[1] + c) / denom
        return p0 + s * u, s

    p_a, s_a = hit(l1)
    p_b, s_b = hit(l2)
    return p_a, p_b, p_b - p_a, float(s_b - s_a)


# ==============================================================================
# High-Zoom Overlay & Grid Rendering (pixel-center aligned)
# ==============================================================================

def clip_line_to_rect(line, x0, y0, x1, y1):
    """Intersect implicit line n_x*x + n_y*y + c = 0 with rectangle [x0, x1] x [y0, y1]."""
    nx, ny, c = line
    pts = []
    if abs(ny) > 1e-9:
        for x in (x0, x1):
            y = -(nx * x + c) / ny
            if y0 - 1e-6 <= y <= y1 + 1e-6:
                pts.append((float(x), float(np.clip(y, y0, y1))))
    if abs(nx) > 1e-9:
        for y in (y0, y1):
            x = -(ny * y + c) / nx
            if x0 - 1e-6 <= x <= x1 + 1e-6:
                pts.append((float(np.clip(x, x0, x1)), float(y)))
    uniq = []
    for p in pts:
        if all(math.hypot(p[0] - q[0], p[1] - q[1]) > 1e-3 for q in uniq):
            uniq.append(p)
    if len(uniq) < 2:
        return None
    best = (uniq[0], uniq[1])
    best_d = math.hypot(uniq[1][0] - uniq[0][0], uniq[1][1] - uniq[0][1])
    for i in range(len(uniq)):
        for j in range(i + 1, len(uniq)):
            d = math.hypot(uniq[j][0] - uniq[i][0], uniq[j][1] - uniq[i][1])
            if d > best_d:
                best = (uniq[i], uniq[j])
                best_d = d
    return best


def to_zoom_xy(px, py, x0, y0, zoom):
    """Map source image pixel-center coords to nearest-neighbor zoomed canvas coords."""
    return ((px - x0 + 0.5) * zoom - 0.5, (py - y0 + 0.5) * zoom - 0.5)


def render_grid(im_rgba, out_path, crop=None, step=50, zoom=1, bg=(240, 240, 240)):
    rgb = composite_rgb(im_rgba, bg=bg)
    h, w = rgb.shape[:2]
    x0, y0, x1, y1 = clamp_crop(crop, w, h)
    zoom = max(1, int(zoom))
    cropped = Image.fromarray(rgb[y0:y1, x0:x1])
    if zoom > 1:
        cropped = cropped.resize((cropped.width * zoom, cropped.height * zoom), Image.NEAREST)
    draw = ImageDraw.Draw(cropped)
    step = max(5, int(step))
    first_x = int(math.ceil(x0 / step) * step)
    for x in range(first_x, x1, step):
        sx, _ = to_zoom_xy(x, y0, x0, y0, zoom)
        label = str(x)
        tw = max(24, len(label) * 7 + 6)
        draw.line([(sx, 0), (sx, cropped.height)], fill=(255, 60, 60), width=1)
        draw.rectangle([sx + 1, 1, sx + tw, 13], fill=(20, 24, 30))
        draw.text((sx + 3, 2), label, fill=(255, 255, 255))
    first_y = int(math.ceil(y0 / step) * step)
    for y in range(first_y, y1, step):
        _, sy = to_zoom_xy(x0, y, x0, y0, zoom)
        label = str(y)
        tw = max(24, len(label) * 7 + 6)
        draw.line([(0, sy), (cropped.width, sy)], fill=(60, 140, 255), width=1)
        draw.rectangle([1, sy + 1, tw, sy + 13], fill=(20, 24, 30))
        draw.text((3, sy + 2), label, fill=(255, 255, 255))
    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    cropped.save(out_path)


def render_overlay(im_rgba, out_path, crop=None, zoom=1, bg=(240, 240, 240),
                   ellipses=None, lines=None, pitches=None,
                   show_inliers=True, show_outliers=True):
    """Render nearest-neighbor zoomed pixels with pixel-center-aligned sub-pixel vector overlays."""
    rgb = composite_rgb(im_rgba, bg=bg)
    h, w = rgb.shape[:2]
    x0, y0, x1, y1 = clamp_crop(crop, w, h)
    zoom = max(1, int(zoom))
    canvas = Image.fromarray(rgb[y0:y1, x0:x1])
    if zoom > 1:
        canvas = canvas.resize((canvas.width * zoom, canvas.height * zoom), Image.NEAREST)
    draw = ImageDraw.Draw(canvas)

    def to_xy(px, py):
        return to_zoom_xy(px, py, x0, y0, zoom)

    stroke_w = 1 if zoom >= 2 else 2

    ell_colors = [(0, 230, 0), (255, 0, 220), (255, 180, 0), (0, 200, 255)]
    for idx, item in enumerate(ellipses or []):
        ell = item["ell"]
        col = tuple(item.get("color", ell_colors[idx % len(ell_colors)]))
        cx, cy, a, b, th = ell
        c, s = math.cos(th), math.sin(th)
        poly = []
        for phi in np.linspace(0.0, 2.0 * math.pi, 361):
            u, v = a * math.cos(phi), b * math.sin(phi)
            poly.append(to_xy(cx + u * c - v * s, cy + u * s + v * c))
        draw.line(poly, fill=col, width=stroke_w)
        cxz, cyz = to_xy(cx, cy)
        draw.line([(cxz - 4, cyz), (cxz + 4, cyz)], fill=col, width=1)
        draw.line([(cxz, cyz - 4), (cxz, cyz + 4)], fill=col, width=1)
        pts = item.get("pts")
        inl = item.get("inl")
        if pts is not None and len(pts) > 0:
            r = 2 if zoom >= 2 else 1
            for k, p in enumerate(pts):
                is_in = bool(inl[k]) if inl is not None and k < len(inl) else True
                if is_in and show_inliers:
                    px, py = to_xy(p[0], p[1])
                    draw.ellipse([px - r, py - r, px + r, py + r], fill=(0, 255, 255))
                elif (not is_in) and show_outliers:
                    px, py = to_xy(p[0], p[1])
                    draw.ellipse([px - r, py - r, px + r, py + r], fill=(255, 50, 50))

    line_colors = [(255, 0, 255), (0, 180, 255), (255, 165, 0), (140, 255, 0)]
    for idx, item in enumerate(lines or []):
        line = item["line"]
        col = tuple(item.get("color", line_colors[idx % len(line_colors)]))
        seg = clip_line_to_rect(line, x0 - 0.5, y0 - 0.5, x1 - 0.5, y1 - 0.5)
        if seg is not None:
            draw.line([to_xy(*seg[0]), to_xy(*seg[1])], fill=col, width=stroke_w)
        pts = item.get("pts")
        inl = item.get("inl")
        if pts is not None and len(pts) > 0:
            r = 2 if zoom >= 3 else 1
            for k, p in enumerate(pts):
                is_in = bool(inl[k]) if inl is not None and k < len(inl) else True
                if is_in and show_inliers:
                    px, py = to_xy(p[0], p[1])
                    draw.ellipse([px - r, py - r, px + r, py + r], fill=(0, 255, 255))
                elif (not is_in) and show_outliers:
                    px, py = to_xy(p[0], p[1])
                    draw.ellipse([px - r, py - r, px + r, py + r], fill=(255, 50, 50))

    for item in (pitches or []):
        p1, p2 = item["p1"], item["p2"]
        col = tuple(item.get("color", (255, 220, 0)))
        draw.line([to_xy(*p1), to_xy(*p2)], fill=col, width=1)
        for p in item.get("peaks", []):
            px, py = to_xy(p[0], p[1])
            r = 3 if zoom >= 2 else 2
            draw.ellipse([px - r, py - r, px + r, py + r], outline=(255, 60, 0), width=1)

    Path(out_path).parent.mkdir(parents=True, exist_ok=True)
    canvas.save(out_path)


# ==============================================================================
# JSON Output & Subcommand Handlers
# ==============================================================================

def emit_json(payload, out_json=None):
    text = json.dumps(payload, indent=2, allow_nan=False)
    if out_json:
        Path(out_json).parent.mkdir(parents=True, exist_ok=True)
        Path(out_json).write_text(text + "\n", encoding="utf-8")
    print(text)


def cmd_grid(args):
    im = load_image_rgba(args.image)
    crop = parse_floats(args.crop, 4, "crop x0,y0,x1,y1") if args.crop else None
    bg = parse_rgb(args.bg)
    render_grid(im, args.out, crop=crop, step=args.step, zoom=args.zoom, bg=bg)
    emit_json({"out": args.out, "size": list(im.size), "crop": crop, "zoom": int(args.zoom)})


def cmd_fit_ellipse(args):
    im = load_image_rgba(args.image)
    bg = parse_rgb(args.bg)
    field = extract_field(im, channel=args.channel, blur_sigma=args.blur, bg=bg)
    max_ax = default_max_axis(im.size, args.max_axis)
    if args.init:
        ell0 = parse_ellipse_tuple(parse_floats(args.init, 5, "init cx,cy,a,b,theta_deg"))
    else:
        seed_pts = parse_points(args.points)
        ell0 = cv_fit_ellipse(seed_pts, max_axis=max_ax, min_axis=2.0)
        if ell0 is None:
            raise ValueError("Could not fit a valid initial ellipse from --points (check collinearity/scale)")

    keep_box = parse_floats(args.keep_box, 4, "keep-box x0,y0,x1,y1") if args.keep_box else None
    ex_boxes = [parse_floats(b, 4, "exclude-box x0,y0,x1,y1") for b in (args.exclude_box or [])]
    ex_angles = [parse_floats(a, 2, "exclude-angle deg0,deg1") for a in (args.exclude_angle or [])]
    ex_ells = []
    for spec in (args.exclude_ellipse or []):
        vals = parse_floats(spec, 6, "exclude-ellipse cx,cy,a,b,theta_deg,scale")
        ecx, ecy, ea, eb, eth = parse_ellipse_tuple(vals[:5])
        ex_ells.append((ecx, ecy, ea, eb, eth, require_positive(vals[5], "exclude-ellipse scale")))
    mask_fn = build_mask_fn(keep_box, ex_boxes, ex_angles, ex_ells, ref_center=(ell0[0], ell0[1]))

    ell, pts, inl, rms, warnings, fitted = fit_ellipse_iterative(
        field, ell0, n_angles=args.n_angles, search_half=args.search_half,
        refine_half=args.refine_half, mode=args.mode, min_prom=args.min_prom,
        thresh=args.thresh, refine_thresh=args.refine_thresh, passes=args.passes,
        mask_fn=mask_fn, n_iter=args.ransac_iters, max_axis=max_ax, seed=args.seed,
    )
    if not fitted:
        raise RuntimeError(f"Ellipse fit failed: {warnings}")
    extra = {
        "inliers": int(inl.sum()),
        "total_pts": int(len(pts)),
        "rms_px": round(rms, 4) if math.isfinite(rms) else None,
        "channel": args.channel,
        "mode": args.mode,
    }
    if args.diam_mm is not None:
        diam = require_positive(args.diam_mm, "--diam-mm")
        extra["diam_mm"] = diam
        extra["px_per_mm"] = round(float(2.0 * ell[2] / diam), 5)
    if warnings:
        extra["warnings"] = warnings
    payload = ellipse_to_dict(ell, extra)
    if args.out_overlay:
        crop = parse_floats(args.crop, 4, "crop x0,y0,x1,y1") if args.crop else None
        render_overlay(
            im, args.out_overlay, crop=crop, zoom=args.zoom, bg=bg,
            ellipses=[{"ell": ell, "pts": pts, "inl": inl}],
        )
        payload["overlay"] = args.out_overlay
    emit_json(payload, args.out_json)


def cmd_fit_line(args):
    im = load_image_rgba(args.image)
    bg = parse_rgb(args.bg)
    field = extract_field(im, channel=args.channel, blur_sigma=args.blur, bg=bg)
    p1 = parse_floats(args.p1, 2, "p1 x,y")
    p2 = parse_floats(args.p2, 2, "p2 x,y")
    line, p1_fit, p2_fit, pts, inl, rms, warnings = fit_line_iterative(
        field, p1, p2, n_samples=args.n_samples, search_half=args.search_half,
        refine_half=args.refine_half, mode=args.mode, min_prom=args.min_prom,
        thresh=args.thresh, refine_thresh=args.refine_thresh, passes=args.passes,
        n_iter=args.ransac_iters, seed=args.seed,
    )
    if line is None:
        raise RuntimeError(f"Line fit failed: {warnings}")
    extra = {
        "inliers": int(inl.sum()),
        "total_pts": int(len(pts)),
        "rms_px": round(rms, 4) if math.isfinite(rms) else None,
        "channel": args.channel,
        "mode": args.mode,
    }
    if warnings:
        extra["warnings"] = warnings
    payload = line_to_dict(line, p1_fit, p2_fit, extra)
    if args.out_overlay:
        crop = parse_floats(args.crop, 4, "crop x0,y0,x1,y1") if args.crop else None
        render_overlay(
            im, args.out_overlay, crop=crop, zoom=args.zoom, bg=bg,
            lines=[{"line": line, "pts": pts, "inl": inl}],
        )
        payload["overlay"] = args.out_overlay
    emit_json(payload, args.out_json)


def cmd_pitch(args):
    if (args.ellipse is None) != (args.diam_mm is None):
        raise ValueError("--ellipse and --diam-mm must be provided together")
    if args.px_per_mm is not None and args.ellipse is not None:
        raise ValueError("Provide either --px-per-mm or --ellipse/--diam-mm, not both")

    im = load_image_rgba(args.image)
    bg = parse_rgb(args.bg)
    field = extract_field(im, channel=args.channel, blur_sigma=args.blur, bg=bg)
    p1 = parse_floats(args.p1, 2, "p1 x,y")
    p2 = parse_floats(args.p2, 2, "p2 x,y")
    payload, peak_pts = measure_pitch(
        field, p1, p2, half_width=args.half_width, n_strips=args.n_strips,
        detrend_sigma=args.detrend_sigma, mode=args.mode,
        min_dist=args.min_dist, min_prom=args.min_prom,
    )
    payload["channel"] = args.channel
    payload["mode"] = args.mode
    scale_px_per_mm = None
    if args.px_per_mm is not None:
        scale_px_per_mm = require_positive(args.px_per_mm, "--px-per-mm")
        payload["scale_source"] = "px_per_mm"
    elif args.ellipse is not None:
        ell = parse_ellipse_tuple(parse_floats(args.ellipse, 5, "ellipse cx,cy,a,b,theta_deg"))
        diam = require_positive(args.diam_mm, "--diam-mm")
        r_dir = ellipse_radius_along(ell, payload["dir"])
        scale_px_per_mm = 2.0 * r_dir / diam
        payload["scale_source"] = "ellipse_directional"
    if scale_px_per_mm is not None and payload["median_px"] is not None:
        payload["px_per_mm"] = round(scale_px_per_mm, 5)
        payload["median_mm"] = round(float(payload["median_px"] / scale_px_per_mm), 4)
        payload["mean_mm"] = round(float(payload["mean_px"] / scale_px_per_mm), 4)
    if args.out_overlay:
        crop = parse_floats(args.crop, 4, "crop x0,y0,x1,y1") if args.crop else None
        render_overlay(
            im, args.out_overlay, crop=crop, zoom=args.zoom, bg=bg,
            pitches=[{"p1": p1, "p2": p2, "peaks": peak_pts}],
        )
        payload["overlay"] = args.out_overlay
    emit_json(payload, args.out_json)


def cmd_project(args):
    if (args.p1 is None) != (args.p2 is None):
        raise ValueError("--p1 and --p2 must be provided together")
    ell = parse_ellipse_tuple(parse_floats(args.ellipse, 5, "ellipse cx,cy,a,b,theta_deg"))
    diam_mm = require_positive(args.diam_mm, "--diam-mm")
    payload = ellipse_to_dict(ell, {
        "diam_mm": diam_mm,
        "px_per_mm": round(float(2.0 * ell[2] / diam_mm), 5),
    })
    if args.vec:
        vecs = []
        for spec in args.vec:
            dx, dy = parse_floats(spec, 2, "vec dx,dy")
            px_len = math.hypot(dx, dy)
            r_dir = ellipse_radius_along(ell, [dx, dy])
            vecs.append({
                "vec": [dx, dy],
                "len_px": round(px_len, 4),
                "dir_px_per_mm": round(2.0 * r_dir / diam_mm, 5),
                "len_mm": round(unproject_vector_mm(ell, diam_mm, [dx, dy]), 4),
            })
        payload["vectors"] = vecs
    if args.p1 and args.p2:
        p1 = np.asarray(parse_floats(args.p1, 2, "p1 x,y"), dtype=np.float64)
        p2 = np.asarray(parse_floats(args.p2, 2, "p2 x,y"), dtype=np.float64)
        v = p2 - p1
        payload["segment"] = {
            "p1": p1.tolist(),
            "p2": p2.tolist(),
            "len_px": round(float(np.linalg.norm(v)), 4),
            "len_mm": round(unproject_vector_mm(ell, diam_mm, v), 4),
        }
    if args.conj_of:
        conjs = []
        for spec in args.conj_of:
            u = parse_floats(spec, 2, "conj-of dx,dy")
            up = conjugate_direction(ell, u)
            conjs.append({
                "of": u,
                "conj_dir": [round(float(up[0]), 6), round(float(up[1]), 6)],
                "conj_angle_deg": round(float(math.degrees(math.atan2(up[1], up[0]))), 4),
                "conj_diam_px": round(float(2.0 * ellipse_radius_along(ell, up)), 4),
            })
        payload["conjugates"] = conjs
    if args.angle_between:
        v1 = parse_floats(args.angle_between[0], 2, "v1 dx,dy")
        v2 = parse_floats(args.angle_between[1], 2, "v2 dx,dy")
        payload["angle_3d_deg"] = round(angle_3d_in_plane(ell, v1, v2), 4)
    emit_json(payload, args.out_json)


def cmd_batch(args):
    spec_path = Path(args.spec).resolve()
    spec = json.loads(spec_path.read_text(encoding="utf-8"))
    if not isinstance(spec, dict):
        raise ValueError("Batch spec root must be a JSON object")
    base_dir = spec_path.parent
    default_img = spec.get("image")
    default_bg = validate_rgb(spec.get("bg", [240, 240, 240]), "bg")

    def resolve_path(p):
        pp = Path(p)
        return str((pp if pp.is_absolute() else (base_dir / pp)).resolve())

    img_cache = {}
    field_cache = {}

    def get_im(resolved_path):
        if resolved_path not in img_cache:
            img_cache[resolved_path] = load_image_rgba(resolved_path)
        return img_cache[resolved_path]

    def get_field(resolved_path, channel, blur_sigma, bg):
        ch_norm = channel.strip().lower()
        bg_key = None if ch_norm == "alpha" else bg
        key = (resolved_path, ch_norm, float(blur_sigma), bg_key)
        if key not in field_cache:
            field_cache[key] = extract_field(get_im(resolved_path), channel=channel, blur_sigma=blur_sigma, bg=bg)
        return field_cache[key]

    ell_objs = {}
    ell_out = {}
    for name, cfg in (spec.get("ellipses") or {}).items():
        ctx = f"ellipse {name!r}"
        img_raw = cfg.get("image", default_img)
        if not img_raw:
            raise ValueError(f"{ctx}: missing image path")
        res_img = resolve_path(img_raw)
        im = get_im(res_img)
        bg = validate_rgb(cfg.get("bg", default_bg), f"{ctx}.bg")
        channel = str(cfg.get("channel", "gray"))
        mode = str(cfg.get("mode", "dark_valley"))
        field = get_field(res_img, channel, cfg.get("blur", 0.8), bg)
        max_ax = default_max_axis(im.size, cfg.get("max_axis"))
        if "init" in cfg:
            ell0 = parse_ellipse_tuple(cfg["init"])
        elif "init_ref" in cfg:
            ref_name = cfg["init_ref"]
            if ref_name not in ell_objs:
                raise ValueError(f"{ctx}: unknown init_ref {ref_name!r}")
            rcx, rcy, ra, rb, rth = ell_objs[ref_name]["ell"]
            off = parse_point(cfg.get("init_offset", [0.0, 0.0]), f"{ctx}.init_offset")
            sc = require_positive(cfg.get("init_scale", 1.0), f"{ctx}.init_scale")
            ell0 = (rcx + off[0], rcy + off[1], ra * sc, rb * sc, rth)
        elif "points" in cfg:
            pts_seed = np.asarray([parse_point(p, f"{ctx}.points") for p in cfg["points"]], dtype=np.float64)
            if len(pts_seed) < 5:
                raise ValueError(f"{ctx}: 'points' requires at least 5 boundary points")
            ell0 = cv_fit_ellipse(pts_seed, max_axis=max_ax, min_axis=2.0)
            if ell0 is None:
                raise ValueError(f"{ctx}: could not fit a valid initial ellipse from points")
        else:
            raise ValueError(f"{ctx}: provide 'init', 'init_ref', or 'points'")
        ex_ells = []
        for ex in (cfg.get("exclude_ellipses") or []):
            if isinstance(ex, dict):
                rn = require_key(ex, "ref", f"{ctx}.exclude_ellipses")
                if rn not in ell_objs:
                    raise ValueError(f"{ctx}: unknown exclude_ellipses ref {rn!r}")
                ecx, ecy, ea, eb, eth = ell_objs[rn]["ell"]
                ex_ells.append((ecx, ecy, ea, eb, eth, require_positive(ex.get("scale", 1.0), f"{ctx}.exclude_ellipses.scale")))
            elif isinstance(ex, (list, tuple)) and len(ex) == 6:
                ecx, ecy, ea, eb, eth = parse_ellipse_tuple(ex[:5])
                ex_ells.append((ecx, ecy, ea, eb, eth, require_positive(ex[5], f"{ctx}.exclude_ellipses.scale")))
            else:
                raise ValueError(f"{ctx}: exclude_ellipses entry must be {{'ref', 'scale'}} or [cx,cy,a,b,theta_deg,scale]")
        mask_fn = build_mask_fn(
            keep_box=cfg.get("keep_box"),
            exclude_boxes=cfg.get("exclude_boxes"),
            exclude_angles=cfg.get("exclude_angles"),
            exclude_ellipses=ex_ells,
            ref_center=(ell0[0], ell0[1]),
        )
        ell, pts, inl, rms, warnings, fitted = fit_ellipse_iterative(
            field, ell0,
            n_angles=int(cfg.get("n_angles", 240)),
            search_half=float(cfg.get("search_half", 14.0)),
            refine_half=cfg.get("refine_half"),
            mode=mode,
            min_prom=float(cfg.get("min_prom", 6.0)),
            thresh=float(cfg.get("thresh", 1.5)),
            refine_thresh=cfg.get("refine_thresh"),
            passes=int(cfg.get("passes", 4)),
            mask_fn=mask_fn,
            n_iter=int(cfg.get("ransac_iters", 600)),
            max_axis=max_ax,
            seed=int(cfg.get("seed", 42)),
        )
        if not fitted:
            raise RuntimeError(f"{ctx}: fit failed: {warnings}")
        ell_objs[name] = {"ell": ell, "pts": pts, "inl": inl, "image": res_img}
        extra = {
            "inliers": int(inl.sum()),
            "total_pts": int(len(pts)),
            "rms_px": round(rms, 4) if math.isfinite(rms) else None,
            "channel": channel,
            "mode": mode,
        }
        if "diam_mm" in cfg:
            diam = require_positive(cfg["diam_mm"], f"{ctx}.diam_mm")
            extra["diam_mm"] = diam
            extra["px_per_mm"] = round(float(2.0 * ell[2] / diam), 5)
        if warnings:
            extra["warnings"] = warnings
        ell_out[name] = ellipse_to_dict(ell, extra)

    line_objs = {}
    line_out = {}
    for name, cfg in (spec.get("lines") or {}).items():
        ctx = f"line {name!r}"
        img_raw = cfg.get("image", default_img)
        if not img_raw:
            raise ValueError(f"{ctx}: missing image path")
        res_img = resolve_path(img_raw)
        bg = validate_rgb(cfg.get("bg", default_bg), f"{ctx}.bg")
        channel = str(cfg.get("channel", "gray"))
        mode = str(cfg.get("mode", "dark_valley"))
        field = get_field(res_img, channel, cfg.get("blur", 0.8), bg)
        p1 = require_key(cfg, "p1", ctx)
        p2 = require_key(cfg, "p2", ctx)
        line, p1f, p2f, pts, inl, rms, warnings = fit_line_iterative(
            field, p1, p2,
            n_samples=int(cfg.get("n_samples", 80)),
            search_half=float(cfg.get("search_half", 7.0)),
            refine_half=cfg.get("refine_half"),
            mode=mode,
            min_prom=float(cfg.get("min_prom", 4.0)),
            thresh=float(cfg.get("thresh", 0.8)),
            refine_thresh=cfg.get("refine_thresh"),
            passes=int(cfg.get("passes", 2)),
            n_iter=int(cfg.get("ransac_iters", 400)),
            seed=int(cfg.get("seed", 42)),
        )
        if line is None:
            raise RuntimeError(f"{ctx}: fit failed: {warnings}")
        line_objs[name] = {"line": line, "pts": pts, "inl": inl, "image": res_img}
        extra = {
            "inliers": int(inl.sum()),
            "total_pts": int(len(pts)),
            "rms_px": round(rms, 4) if math.isfinite(rms) else None,
            "channel": channel,
            "mode": mode,
        }
        if warnings:
            extra["warnings"] = warnings
        line_out[name] = line_to_dict(line, p1f, p2f, extra)

    pitch_objs = {}
    pitch_out = {}
    for name, cfg in (spec.get("pitches") or {}).items():
        ctx = f"pitch {name!r}"
        img_raw = cfg.get("image", default_img)
        if not img_raw:
            raise ValueError(f"{ctx}: missing image path")
        res_img = resolve_path(img_raw)
        bg = validate_rgb(cfg.get("bg", default_bg), f"{ctx}.bg")
        channel = str(cfg.get("channel", "gray"))
        mode = str(cfg.get("mode", "dark_valley"))
        field = get_field(res_img, channel, cfg.get("blur", 0.5), bg)
        p1 = require_key(cfg, "p1", ctx)
        p2 = require_key(cfg, "p2", ctx)
        res, peaks = measure_pitch(
            field, p1, p2,
            half_width=float(cfg.get("half_width", 4.0)),
            n_strips=int(cfg.get("n_strips", 11)),
            detrend_sigma=float(cfg.get("detrend_sigma", 10.0)),
            mode=mode,
            min_dist=float(cfg.get("min_dist", 3.0)),
            min_prom=float(cfg.get("min_prom", 3.0)),
        )
        res["channel"] = channel
        res["mode"] = mode
        has_ell = "ellipse" in cfg
        has_diam = "diam_mm" in cfg
        if has_ell != has_diam:
            raise ValueError(f"{ctx}: 'ellipse' and 'diam_mm' must be provided together")
        if has_ell and "px_per_mm" in cfg:
            raise ValueError(f"{ctx}: provide either 'px_per_mm' or 'ellipse'/'diam_mm', not both")
        sc = None
        if has_ell:
            en = cfg["ellipse"]
            if en not in ell_objs:
                raise ValueError(f"{ctx}: unknown ellipse {en!r}")
            r_dir = ellipse_radius_along(ell_objs[en]["ell"], res["dir"])
            sc = 2.0 * r_dir / require_positive(cfg["diam_mm"], f"{ctx}.diam_mm")
            res["scale_source"] = "ellipse_directional"
        elif "px_per_mm" in cfg:
            sc = require_positive(cfg["px_per_mm"], f"{ctx}.px_per_mm")
            res["scale_source"] = "px_per_mm"
        if sc is not None and res["median_px"] is not None:
            res["px_per_mm"] = round(sc, 5)
            res["median_mm"] = round(float(res["median_px"] / sc), 4)
            res["mean_mm"] = round(float(res["mean_px"] / sc), 4)
        pitch_objs[name] = {"p1": p1, "p2": p2, "peaks": peaks, "image": res_img}
        pitch_out[name] = res

    def resolve_dir(dspec, ctx):
        if isinstance(dspec, dict):
            if "line" in dspec:
                ln = dspec["line"]
                if ln not in line_objs:
                    raise ValueError(f"{ctx}: unknown line ref {ln!r}")
                nx, ny, _ = line_objs[ln]["line"]
                return np.array([ny, -nx], dtype=np.float64)
            if "conj_of" in dspec:
                en = require_key(dspec, "ellipse", ctx)
                if en not in ell_objs:
                    raise ValueError(f"{ctx}: unknown ellipse ref {en!r}")
                return conjugate_direction(ell_objs[en]["ell"], resolve_dir(dspec["conj_of"], ctx))
            raise ValueError(f"{ctx}: unrecognized direction object {dspec!r}")
        return np.asarray(parse_point(dspec, f"{ctx}.dir"), dtype=np.float64)

    def resolve_pt(pspec, ctx):
        if isinstance(pspec, dict):
            if "ellipse_center" in pspec:
                en = pspec["ellipse_center"]
                if en not in ell_objs:
                    raise ValueError(f"{ctx}: unknown ellipse ref {en!r}")
                ecx, ecy, *_ = ell_objs[en]["ell"]
                return np.array([ecx, ecy], dtype=np.float64)
            if "intersect" in pspec:
                pair = pspec["intersect"]
                if not isinstance(pair, (list, tuple)) or len(pair) != 2:
                    raise ValueError(f"{ctx}: 'intersect' must be [line1, line2]")
                l1n, l2n = pair
                if l1n not in line_objs or l2n not in line_objs:
                    raise ValueError(f"{ctx}: unknown line ref in intersect {pair!r}")
                return line_intersect(line_objs[l1n]["line"], line_objs[l2n]["line"])
            raise ValueError(f"{ctx}: unrecognized point object {pspec!r}")
        return np.asarray(parse_point(pspec, f"{ctx}.point"), dtype=np.float64)

    def get_ell(en, ctx):
        if en not in ell_objs:
            raise ValueError(f"{ctx}: unknown ellipse {en!r}")
        return ell_objs[en]["ell"]

    def get_line(ln, ctx):
        if ln not in line_objs:
            raise ValueError(f"{ctx}: unknown line {ln!r}")
        return line_objs[ln]["line"]

    meas_out = {}
    for name, cfg in (spec.get("measurements") or {}).items():
        ctx = f"measurement {name!r}"
        mtype = require_key(cfg, "type", ctx)
        if mtype == "scale":
            en = require_key(cfg, "ellipse", ctx)
            diam = require_positive(require_key(cfg, "diam_mm", ctx), f"{ctx}.diam_mm")
            ell = get_ell(en, ctx)
            meas_out[name] = {
                "type": "scale",
                "ellipse": en,
                "diam_mm": diam,
                "px_per_mm": round(float(2.0 * ell[2] / diam), 5),
                "tilt_deg": round(float(math.degrees(math.acos(np.clip(ell[3] / ell[2], 0.0, 1.0)))), 4),
            }
        elif mtype == "vector_in_plane":
            ell = get_ell(require_key(cfg, "ellipse", ctx), ctx)
            diam = require_positive(require_key(cfg, "diam_mm", ctx), f"{ctx}.diam_mm")
            v = resolve_dir(require_key(cfg, "vec", ctx), ctx)
            meas_out[name] = {
                "type": "vector_in_plane",
                "len_px": round(float(np.linalg.norm(v)), 4),
                "len_mm": round(unproject_vector_mm(ell, diam, v), 4),
            }
        elif mtype == "line_span":
            l1 = get_line(require_key(cfg, "line1", ctx), ctx)
            l2 = get_line(require_key(cfg, "line2", ctx), ctx)
            u = resolve_dir(require_key(cfg, "dir", ctx), ctx)
            p_eval = resolve_pt(require_key(cfg, "eval_point", ctx), ctx)
            p_a, p_b, vec, signed_px = line_span_along(l1, l2, p_eval, u)
            entry = {
                "type": "line_span",
                "p_a": [round(float(p_a[0]), 3), round(float(p_a[1]), 3)],
                "p_b": [round(float(p_b[0]), 3), round(float(p_b[1]), 3)],
                "dist_px": round(abs(signed_px), 4),
                "signed_px": round(signed_px, 4),
            }
            has_ell = "ellipse" in cfg
            has_diam = "diam_mm" in cfg
            if has_ell != has_diam:
                raise ValueError(f"{ctx}: 'ellipse' and 'diam_mm' must be provided together")
            if has_ell and "px_per_mm" in cfg:
                raise ValueError(f"{ctx}: provide either 'px_per_mm' or 'ellipse'/'diam_mm', not both")
            if has_ell:
                diam = require_positive(cfg["diam_mm"], f"{ctx}.diam_mm")
                entry["dist_mm"] = round(unproject_vector_mm(get_ell(cfg["ellipse"], ctx), diam, vec), 4)
            elif "px_per_mm" in cfg:
                sc = require_positive(cfg["px_per_mm"], f"{ctx}.px_per_mm")
                entry["dist_mm"] = round(abs(signed_px) / sc, 4)
            meas_out[name] = entry
        elif mtype == "axis_angle":
            ell = get_ell(require_key(cfg, "ellipse", ctx), ctx)
            v1 = resolve_dir(require_key(cfg, "v1", ctx), ctx)
            v2 = resolve_dir(require_key(cfg, "v2", ctx), ctx)
            meas_out[name] = {
                "type": "axis_angle",
                "angle_3d_deg": round(angle_3d_in_plane(ell, v1, v2), 4),
            }
        else:
            raise ValueError(f"{ctx}: unknown type {mtype!r}")

    def select_overlay_items(ov, key, objs, res_img, ctx):
        colors_map = ov.get("colors") or {}
        if key not in ov or ov[key] is None:
            names = [n for n, obj in objs.items() if obj["image"] == res_img]
        else:
            names = ov[key]
        items = []
        for n in names:
            if n not in objs:
                raise ValueError(f"{ctx}: unknown {key} item {n!r}")
            item = dict(objs[n])
            if n in colors_map:
                item["color"] = validate_rgb(colors_map[n], f"{ctx}.colors.{n}")
            items.append(item)
        return items

    overlay_paths = []
    for idx, ov in enumerate(spec.get("overlays") or []):
        ctx = f"overlay[{idx}]"
        img_raw = ov.get("image", default_img)
        if not img_raw:
            raise ValueError(f"{ctx}: missing image path")
        res_img = resolve_path(img_raw)
        out_p = resolve_path(require_key(ov, "out", ctx))
        bg = validate_rgb(ov.get("bg", default_bg), f"{ctx}.bg")
        ov_ells = select_overlay_items(ov, "ellipses", ell_objs, res_img, ctx)
        ov_lines = select_overlay_items(ov, "lines", line_objs, res_img, ctx)
        ov_pitches = select_overlay_items(ov, "pitches", pitch_objs, res_img, ctx)
        render_overlay(
            get_im(res_img), out_p,
            crop=ov.get("crop"),
            zoom=int(ov.get("zoom", 1)),
            bg=bg,
            ellipses=ov_ells,
            lines=ov_lines,
            pitches=ov_pitches,
            show_inliers=bool(ov.get("show_inliers", True)),
            show_outliers=bool(ov.get("show_outliers", True)),
        )
        overlay_paths.append(out_p)

    emit_json({
        "ellipses": ell_out,
        "lines": line_out,
        "pitches": pitch_out,
        "measurements": meas_out,
        "overlays": overlay_paths,
    }, args.out_json)


def build_parser():
    ap = argparse.ArgumentParser(
        description="Sub-pixel OpenCV/RANSAC measurement and 3D un-foreshortening tool for reference images."
    )
    sub = ap.add_subparsers(dest="cmd", required=True)

    p_grid = sub.add_parser("grid", help="Render cropped coordinate grid for coarse ROI selection.")
    p_grid.add_argument("--image", required=True)
    p_grid.add_argument("--out", required=True)
    p_grid.add_argument("--crop", help="x0,y0,x1,y1")
    p_grid.add_argument("--step", type=int, default=50)
    p_grid.add_argument("--zoom", type=int, default=1)
    p_grid.add_argument("--bg", default="240,240,240")
    p_grid.set_defaults(func=cmd_grid)

    p_ell = sub.add_parser("fit-ellipse", help="Multi-pass radial snapping + RANSAC direct ellipse fit.")
    p_ell.add_argument("--image", required=True)
    ell_src = p_ell.add_mutually_exclusive_group(required=True)
    ell_src.add_argument("--init", help="Initial ellipse cx,cy,a,b,theta_deg (use = for negatives)")
    ell_src.add_argument("--points", help="Seed ellipse from >=5 boundary points 'x1,y1;...' (RANSAC needs >=6 snapped pts)")
    p_ell.add_argument("--channel", default="gray", help="gray|r|g|b|green-diff|red-diff|blue-diff|sat|alpha|rgb:wr,wg,wb")
    p_ell.add_argument("--blur", type=float, default=0.8)
    p_ell.add_argument("--mode", choices=VALID_MODES, default="dark_valley")
    p_ell.add_argument("--n-angles", type=int, default=240)
    p_ell.add_argument("--search-half", type=float, default=14.0)
    p_ell.add_argument("--refine-half", type=float)
    p_ell.add_argument("--min-prom", type=float, default=6.0)
    p_ell.add_argument("--thresh", type=float, default=1.5)
    p_ell.add_argument("--refine-thresh", type=float)
    p_ell.add_argument("--passes", type=int, default=4)
    p_ell.add_argument("--ransac-iters", type=int, default=600)
    p_ell.add_argument("--max-axis", type=float, help="Maximum allowed semi-major axis in px (default: max(4000, 4*dim))")
    p_ell.add_argument("--seed", type=int, default=42)
    p_ell.add_argument("--keep-box", help="x0,y0,x1,y1")
    p_ell.add_argument("--exclude-box", action="append", help="Repeatable x0,y0,x1,y1")
    p_ell.add_argument("--exclude-angle", action="append", help="Repeatable deg0,deg1 (CW from +X, 0..360)")
    p_ell.add_argument("--exclude-ellipse", action="append", help="Repeatable cx,cy,a,b,theta_deg,scale")
    p_ell.add_argument("--diam-mm", type=float, help="Known true diameter (mm) for scale calibration")
    p_ell.add_argument("--out-overlay")
    p_ell.add_argument("--crop", help="x0,y0,x1,y1")
    p_ell.add_argument("--zoom", type=int, default=1)
    p_ell.add_argument("--bg", default="240,240,240")
    p_ell.add_argument("--out-json")
    p_ell.set_defaults(func=cmd_fit_ellipse)

    p_line = sub.add_parser("fit-line", help="Multi-pass normal snapping + 2-pt RANSAC SVD TLS line fit.")
    p_line.add_argument("--image", required=True)
    p_line.add_argument("--p1", required=True, help="Start point x,y")
    p_line.add_argument("--p2", required=True, help="End point x,y")
    p_line.add_argument("--channel", default="gray")
    p_line.add_argument("--blur", type=float, default=0.8)
    p_line.add_argument("--mode", choices=VALID_MODES, default="dark_valley")
    p_line.add_argument("--n-samples", type=int, default=80)
    p_line.add_argument("--search-half", type=float, default=7.0)
    p_line.add_argument("--refine-half", type=float)
    p_line.add_argument("--min-prom", type=float, default=4.0)
    p_line.add_argument("--thresh", type=float, default=0.8)
    p_line.add_argument("--refine-thresh", type=float)
    p_line.add_argument("--passes", type=int, default=2)
    p_line.add_argument("--ransac-iters", type=int, default=400)
    p_line.add_argument("--seed", type=int, default=42)
    p_line.add_argument("--out-overlay")
    p_line.add_argument("--crop", help="x0,y0,x1,y1")
    p_line.add_argument("--zoom", type=int, default=1)
    p_line.add_argument("--bg", default="240,240,240")
    p_line.add_argument("--out-json")
    p_line.set_defaults(func=cmd_fit_line)

    p_pitch = sub.add_parser("pitch", help="Detrended averaged scanline pitch measurement for periodic features.")
    p_pitch.add_argument("--image", required=True)
    p_pitch.add_argument("--p1", required=True, help="Start point x,y")
    p_pitch.add_argument("--p2", required=True, help="End point x,y")
    p_pitch.add_argument("--half-width", type=float, default=4.0)
    p_pitch.add_argument("--n-strips", type=int, default=11)
    p_pitch.add_argument("--channel", default="gray")
    p_pitch.add_argument("--blur", type=float, default=0.5)
    p_pitch.add_argument("--detrend-sigma", type=float, default=10.0)
    p_pitch.add_argument("--mode", choices=("dark_valley", "bright_peak"), default="dark_valley")
    p_pitch.add_argument("--min-dist", type=float, default=3.0)
    p_pitch.add_argument("--min-prom", type=float, default=3.0)
    p_pitch.add_argument("--px-per-mm", type=float)
    p_pitch.add_argument("--ellipse", help="Optional calibration ellipse cx,cy,a,b,theta_deg")
    p_pitch.add_argument("--diam-mm", type=float, help="True diameter (mm) for --ellipse directional scaling")
    p_pitch.add_argument("--out-overlay")
    p_pitch.add_argument("--crop", help="x0,y0,x1,y1")
    p_pitch.add_argument("--zoom", type=int, default=1)
    p_pitch.add_argument("--bg", default="240,240,240")
    p_pitch.add_argument("--out-json")
    p_pitch.set_defaults(func=cmd_pitch)

    p_proj = sub.add_parser("project", help="3D orthographic circle un-foreshortening and conjugate axis calculator.")
    p_proj.add_argument("--ellipse", required=True, help="cx,cy,a,b,theta_deg")
    p_proj.add_argument("--diam-mm", required=True, type=float)
    p_proj.add_argument("--vec", action="append", help="Repeatable vector dx,dy lying parallel to circle plane")
    p_proj.add_argument("--p1", help="Optional segment start x,y")
    p_proj.add_argument("--p2", help="Optional segment end x,y")
    p_proj.add_argument("--conj-of", action="append", help="Repeatable direction dx,dy to compute conjugate axis")
    p_proj.add_argument("--angle-between", nargs=2, metavar=("V1", "V2"), help="Compute 3D angle between dx1,dy1 and dx2,dy2")
    p_proj.add_argument("--out-json")
    p_proj.set_defaults(func=cmd_project)

    p_batch = sub.add_parser("batch", help="Run declarative JSON measurement spec and render verification overlays.")
    p_batch.add_argument("--spec", required=True, help="Path to JSON spec file")
    p_batch.add_argument("--out-json")
    p_batch.set_defaults(func=cmd_batch)

    return ap


def main():
    args = build_parser().parse_args()
    try:
        args.func(args)
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
