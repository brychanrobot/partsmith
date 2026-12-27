---
name: photo-measure
description: >-
  Measure real-world part dimensions and proportions from reference photos,
  film stills, or cutouts for CAD modeling using sub-pixel OpenCV/RANSAC
  ellipse and line fitting, 3D un-foreshortening, periodic feature pitch
  extraction, and high-zoom visual verification overlays.
---

# CV Photo Measurement & 3D Un-Foreshortening

Use this skill whenever extracting dimensions, proportions, angles, or feature pitches from reference images, film stills, or transparent cutouts for CAD modeling.

## Core Rule: Strict VLM / CV Role Split

Never read final edge coordinates or ratios off a pixel grid by eye—manual picks drift `5–12 px` on tilted circles and shadowed grooves (`+10%+` diameter error).
- **VLM handles:** identifying landmarks, reading coarse initial guesses/ROIs from a grid, specifying distractor masks, choosing channel/polarity, and visually auditing zoomed verification overlays.
- **`scripts/cv_measure.py` handles:** all sub-pixel snapping, RANSAC fitting, periodic pitch detection, and 3D projection math.

Run via:
```bash
uv run --no-project --with opencv-python-headless --with numpy --with scipy --with pillow \
  python3 <skill-dir>/scripts/cv_measure.py <subcommand> ...
```
Use `=` syntax for negative CLI values (`--init=534,1089,34,21.5,-52`, `--vec=-12,4`). For `--angle-between V1 V2`, avoid a leading `-` on `V2` (or run `batch`, since `argparse` `nargs=2` treats `-x,y` as an option).

## Step-by-Step Workflow

1. **Generate a tight coordinate grid (`grid`).**
   Render a cropped grid around the target feature (RGBA images are automatically alpha-composited onto a neutral background). Read coarse initial ellipses/line endpoints and note nearby distractors (inner painted panels, corner joins, cables, shadows).
2. **Fit calibration circles, edges, and periodic features (`fit-ellipse`, `fit-line`, `pitch`, or `batch`).**
   - Pick the highest-contrast scalar channel (`gray`, `r`, `g`, `b`, `green-diff`, `red-diff`, `blue-diff`, `sat`, `alpha`, or `rgb:wr,wg,wb`).
   - Mask distractors explicitly with `--keep-box`, `--exclude-box`, `--exclude-angle`, or `--exclude-ellipse` (in `batch`, use `{"ref": "<name>", "scale": 1.18}` to exclude inner concentric features).
   - For multi-feature analyses, prefer a declarative JSON spec via `batch` (see [references/batch-schema.md](references/batch-schema.md)) so fits, derived spans, and combined verification overlays stay reproducible. Overlay `out` paths in `batch` resolve relative to the spec directory; `--out-json` resolves relative to CWD.
3. **Mandatory High-Zoom Visual Verification Gate.**
   Render `2×–6×` nearest-neighbor zoomed overlays (`--crop`, `--zoom`, `--out-overlay` or `batch` `overlays`) and inspect every overlay with `read_file` at high resolution **before** reporting any number.
   - Check that every cyan inlier chain and curve/line lands dead-on the physical edge (not a parallel bevel, inner panel, or shadow crease). Red dots mark RANSAC outliers; `pitch` draws a yellow scan axis with orange peak circles.
   - Typical clean RMS: `< 0.5 px` on sharp grooves/edges, `< 0.8 px` on painted trim rings. If any fit drifts or snaps onto the wrong parallel feature, tighten `--search-half` (JSON `search_half`), masks, channel, or `mode` and re-run.
4. **Convert pixels to 3D un-foreshortened millimeters (`project` or `batch` `measurements`).**
   See [references/geometry-math.md](references/geometry-math.md) for the exact formulas:
   - Calibrate scale from a known 3D circle's major axis (`2a = s · D_true`) and cross-check across ≥ 2 concentric/known features.
   - Compute exact conjugate axes on planar faces and measure line-to-line spans along them (100% immune to yaw/pitch foreshortening).
   - Prefer directly snapping a visible edge along the target axis over inferring it from an orthogonal tilt angle; check `angle_3d_deg ≈ 90°` as a sanity gate.
5. **Cross-check across ≥ 2 independent photos/angles.**
   Note physical corrections (grazing-angle recess occlusion, chamfer/bevel inset on outer silhouettes, perspective depth factor between planes, and articulated part pose) and report uncertainty alongside values.

## CLI Subcommands

| Subcommand | Purpose |
| --- | --- |
| `grid` | Render cropped coordinate grid (`--crop`, `--step`, `--zoom`) for coarse ROI selection. |
| `fit-ellipse` | Multi-pass bilinear radial normal snapping + `cv2.fitEllipseDirect` Sampson RANSAC + IRLS (`--init` or `--points`). |
| `fit-line` | Multi-pass bilinear normal snapping (`dark_valley`, `bright_peak`, `grad_pos`, `grad_neg`, `grad_abs`) + 2-pt RANSAC + SVD TLS. |
| `pitch` | Parallel-averaged, Gaussian-detrended scanline + `find_peaks` parabolic refinement for ribs/grooves/treads. |
| `project` | 3D orthographic circle calibration, affine conjugate directions, parallel-plane lengths, and in-plane 3D angles. |
| `batch` | Execute a JSON spec with ordered `ellipses`, `lines`, `pitches`, derived `measurements`, and combined zoomed `overlays`. |

## Reference Files
- [references/geometry-math.md](references/geometry-math.md) — Orthographic circle scale, conjugate axes, parallel-plane un-foreshortening, and occlusion corrections.
- [references/batch-schema.md](references/batch-schema.md) — Declarative JSON spec schema and minimal example for `batch`.
- [scripts/cv_measure.py](./scripts/cv_measure.py) — Reusable OpenCV + SciPy CLI tool.

## Edge Cases & Pitfalls
- **Never use `map_coordinates(..., order=3)` inside sampling loops:** Cubic spline prefiltering re-runs over the full image per ray (`~2 min` stall). `cv_measure.py` uses `order=1` bilinear interpolation on a Gaussian-smoothed field (`< 0.5 s`).
- **Line normal sign convention:** Normal `n = (-t_y, t_x)` points +90° clockwise from `p1 -> p2` in image coords (`+Y` down for a left-to-right line). Check `grad_pos` (dark → bright along `+n`) vs `grad_neg` (bright → dark along `+n`) if an edge snaps to the wrong side.
- **Concentric distractor rings & corner joins:** Always mask out inner hub/panel areas (e.g. `scale: 1.18`) when fitting outer trim stripes, and exclude angular arcs where straight bars meet circles.
- **Shaded undersides inflate flat-face heights:** Snap the actual flat-face bevel/crease rather than the shaded curved bottom silhouette—or verify against a concentric feature center.
- **Indirect axis inference amplifies tilt noise:** A `±2°` error on a tilted edge can skew an inferred orthogonal width by `> 30%`. Directly snap a visible edge along the target axis and check 3D orthogonality (`≈ 90°`).
- **Alpha cutouts carry stray pixels:** Constrain `--keep-box` when measuring outer silhouettes so cables, antennas, or brackets do not shift bounding tangents.
