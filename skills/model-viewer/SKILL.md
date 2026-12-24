---
name: model-viewer
description: Create interactive 3D viewers for CAD models — either a self-contained high-resolution inline WebGL viewer (auto-fitted uint16 quantization, delta-encoded indices, crease-angle CAD shading, no opaque floor grid) or a live Vite + online-3d-viewer + Portless direct STEP viewer.
---

# Interactive CAD 3D Viewers

Use this skill whenever the user wants to orbit, inspect overhangs, cut sections, or review `.step`/`.stl`/`.3mf` models interactively.

## Option 1: Self-Contained Inline WebGL Viewer (Fast, Offline, Side-Pane Ready)

Best for embedding directly inside Antigravity chat or the side pane (works strictly under sandboxed CSP with zero external WASM/CDN dependencies except optional Tailwind).

**Features built into `assets/viewer_template.html`:**
- **No opaque floor/build-plate grid** — unobstructed 360° orbit including straight underneath overhangs, brackets, and moving assemblies.
- **Auto-fitted per-model `uint16` quantization + vertex welding + delta-encoded index stream + `gzip -9` + base64** — shrinks high-poly meshes dramatically so `100k–250k+` triangles stay compact.
- **Crease-angle-aware smooth CAD shading** — computes smooth normals across curves/fillets while preserving razor-sharp edges beyond a configurable crease angle (e.g., `32°`).
- **Safe binary decoding** — always slices `ArrayBuffer` (`ab.slice(off, off + len)`) before constructing `Uint16Array` / `Uint32Array` / `Float32Array` views so odd vertex counts never throw offset alignment errors.
- **Interactive controls:** Orbit/zoom/pan/double-click reset, view presets (`Iso`, `Side`, `Top`, `Bottom`, `Front`, `Rear`), `Cutaway` (`X=0` toggle), `Overhang` heatmap (`nz < -0.7071`), `Edges`/smooth shading toggle, and optional `Spin` animation for a secondary rotating body (e.g. rotor/wheel/impeller).

**Usage:**
```bash
uv run --no-project --with numpy --with trimesh --with networkx python3 \
  <skill-dir>/scripts/pack_viewer_mesh.py \
  --input model.stl \
  --out-html /path/to/model_viewer.html \
  --title "My Part" \
  --crease-deg 32
```
Optional flags:
- `--spin-axis 0,-6.258` (enables `Spin` button for the 2nd body around `(x, y)` parallel to Z)
- `--colors "#f2cf1d,#f5dc42,#60a5fa"` (per-body hex colors, sorted largest-to-smallest)
- `--overhang-angle 45` (default `45°` from horizontal)
- `--max-bodies 8`

## Option 2: Direct `.step` Viewer (Full B-Rep + Edge Lines via Portless)

Best when the user wants **zero tessellation export step** and exact B-Rep edge rendering directly from `.step` / `.stp` using `online-3d-viewer` (OpenCASCADE WASM via OpenCASCADE.js / `occt-import-js`).

**Usage:**
```bash
python3 <skill-dir>/scripts/scaffold_step_viewer.py \
  --step /path/to/model.step \
  --out-dir /path/to/step-viewer \
  --name my-model-viewer
```
Then install and launch with **Portless** (single-level `<name>.localhost` hostname, daemon mode):
```bash
cd /path/to/step-viewer && pnpm install && pnpm run dev
```
Surface all URLs printed by `portless` (`->` and `also ->`).
