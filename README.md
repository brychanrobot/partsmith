# partsmith

An **Antigravity plugin** distilling practical lessons for parametric CAD reverse engineering, **Design for Manufacturing (DFM)** across additive and subtractive processes, generalized mesh/geometry analysis scripts, and high-resolution interactive 3D viewers.

MIT licensed.

## What's Inside

- **`rules/AGENTS.md`** — Always-on engineering guardrails (source transform checks, analytic CAD modeling, numeric + visual verification, fillet ordering, unobstructed 3D viewers).
- **`skills/mesh-to-brep/`**
  - End-to-end workflow for turning low-res `.3mf`/`.stl` meshes into clean, smooth parametric B-Rep models (`.step`, `.sc`, etc.).
  - `references/analytic-primitives.md` — Battle-tested B-Rep modeling techniques (analytic-core shelling, surface-concentric collars, fillet ordering, G2 transitions, spline overshoot prevention, zero-lip boolean ordering, unified lofted fairings).
  - `references/verification-checklist.md` — Quantitative acceptance checks.
  - `scripts/inspect_mesh.py` — Inspects STL/3MF/OBJ/PLY files (splits bodies, prints watertightness, volume, extents, bed coplanarity, and `.3mf` build transforms).
  - `scripts/vol_diff.py` — Fast 2D-slice XOR volumetric diff + regional IoU + optional radial bearing/journal clearance check + 4-panel visual diff PNG.
  - `scripts/check_overhangs.py` — Per-body overhang auditor with island clustering, start-band prior-layer support checks, and clustered `--layer-sweep` contour-start detection for any build axis and angle.
- **`skills/photo-measure/`**
  - Sub-pixel OpenCV/RANSAC curve & line fitting, periodic feature pitch extraction, and 3D orthographic un-foreshortening from reference photos, film stills, or cutouts.
  - `references/geometry-math.md` — Circle scale calibration, affine conjugate axes, parallel-plane un-foreshortening, and grazing-angle occlusion math.
  - `scripts/cv_measure.py` — Reusable CLI (`grid`, `fit-ellipse`, `fit-line`, `pitch`, `project`, `batch`) with nearest-neighbor zoomed verification overlays.
- **`skills/dfm-rules/`**
  - Process selection & design rules for **FDM 3D printing**, **SLA/SLS**, **CNC machining**, **sheet metal**, and **injection molding**.
- **`skills/model-viewer/`**
  - **Self-contained inline WebGL viewer** (`assets/viewer_template.html` + `scripts/pack_viewer_mesh.py`):
    - Per-model auto-fitted `uint16` quantization + delta-encoded face indices + `gzip -9` + base64 (packs high polygon counts tightly).
    - **Crease-angle-aware smooth CAD shading** (smooth curved faces, crisp hard edges).
    - Unobstructed 360° orbit (no opaque build-plate/floor grid blocking bottom views).
    - Multi-body support, optional spin axis, `X/Y/Z` cutaway clipping, overhang heatmap (`nz < -cos(angle)`), and safe typed-array alignment.
  - **Direct `.step` viewer scaffold** (`scripts/scaffold_step_viewer.py`): generates a minimal Vite + `online-3d-viewer` (OpenCASCADE WASM) + Portless web app for full B-Rep inspection.

## Installation

Add this repo directory to `~/.gemini/config/plugins.json`:

```json
{
  "$schema": "https://raw.githubusercontent.com/google/antigravity/main/schemas/plugins.json",
  "entries": [
    { "path": "plugins" },
    { "path": "/path/to/parent", "include_only": ["partsmith"] }
  ]
}
```

## License

[MIT](LICENSE)
