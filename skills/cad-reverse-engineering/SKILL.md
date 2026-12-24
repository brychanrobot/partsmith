---
name: cad-reverse-engineering
description: Reverse-engineer low-resolution meshes (3MF, STL, OBJ) into clean, smooth parametric B-Rep CAD models (.step, SolidCraft, OtterCAD, Onshape) with volumetric diffs, clearance audits, overhang checks, and multi-angle verification renders.
---

# CAD Reverse Engineering

Use this skill whenever reconstructing a mesh (`.3mf`, `.stl`, `.obj`) as a clean, parametric, manufacturable solid CAD model.

## Step-by-Step Workflow

1. **Inspect source container and transforms FIRST.**
   Run `scripts/inspect_mesh.py <input.3mf|stl>` via `uv run --no-project --with numpy --with trimesh --with networkx python3`.
   - For `.3mf` files, inspect `3D/3dmodel.model` build item transforms (`scale`, rotation, translation). Build at final **print/manufacturing scale** (never assume 1.0×).
   - Separate bodies and identify mating mechanisms (shafts, journal bearings, snap fits, threads, captive hinges) and critical clearances.
2. **Extract analytic profiles before sketching.**
   - Slice orthogonal planes (`XY`, `XZ`, `YZ`) and fit true geometric primitives: cylinders, spheres, circular arcs (`scipy.optimize.least_squares`), planar datums, and radial patterns.
   - Check symmetry planes and print-bed contact planes (e.g., coplanar `Z = Z_min` across all resting bodies).
   - Measure **critical clearances** across multiple axial slices (e.g., bearing land vs shaft radius, relief grooves, labyrinth undercuts).
3. **Model parametrically with real CAD features.**
   - Declare named parameters for every key envelope dimension, wall thickness, fillet/chamfer radius, and **functional clearance** (`bearing_land_clr`, `shaft_r`, etc.).
   - Follow [references/analytic-primitives.md](references/analytic-primitives.md) for shelling, fillet ordering, hull-concentric bosses/bezels, and unified lofted fairings.
   - Export both native parametric file (e.g. `.sc`), slicer-ready **`.step`**, and verification **`.stl`** — **always with a version suffix** (e.g. `part_v12.sc`, `part_v12.step`, `part_v12.stl`, `part_v12_iso.png`) instead of overwriting unversioned filenames.
4. **Verify quantitatively.**
   - Run `scripts/vol_diff.py` comparing reference vs rebuilt mesh (overall & regional IoU, missing/extra volume, and optional radial clearance check along any axis).
   - Run `scripts/check_overhangs.py --layer-sweep` against the manufacturing build axis and target angle (e.g. `45°` for FDM) — multi-body meshes are audited per body so small moving parts never hide behind large bodies or count neighbors as support.
   - Run the CAD kernel's interference check (`count: 0` overlapping solids, `pairs_below_threshold: 0`).
   - Walk through [references/verification-checklist.md](references/verification-checklist.md).
5. **Inspect visually from multiple angles.**
   - Render directly from the exported **`.step`** (isometric, side, bottom/bed, cutaway/section, top, and tight close-ups of every fillet, boss, and transition).
   - Numeric IoU never catches ugly bat-wing intersections, sharp fillet dead-ends, protruding ears, or mismatched design languages.
   - Deliver an interactive 3D viewport using the `cad-viewer` skill so the user can orbit underneath and inspect transitions directly.

## Reference Files
- [references/analytic-primitives.md](references/analytic-primitives.md) — Proven B-Rep construction patterns & kernel pitfalls.
- [references/verification-checklist.md](references/verification-checklist.md) — Acceptance criteria before shipping a `.step`.
- `scripts/inspect_mesh.py` — Body splitter, watertightness/volume/bed checker, and `.3mf` build-transform extractor.
- `scripts/vol_diff.py` — Fast 2D-slice XOR volumetric diff, regional IoU, radial clearance checker, and 4-panel diff image.
- `scripts/check_overhangs.py` — Per-body overhang analyzer with connected island clustering, start-band prior-layer support checks, and clustered `--layer-sweep` contour-start detection for any build axis and angle.

## Edge Cases & Pitfalls
- **Volumetric diff & clearance CLI flags with negative values:** Use `=` syntax (`--clearance-z="-55,-49,-43.5"`, `--region="tail:-74,-60"`) so `argparse` doesn't interpret leading minus signs as flags.
- **Standard `solid.shell` fails on spline/blended faces:** Shell pure analytic primitives (cylinder + sphere + plane) first, then join lofted/curved stern or nose bulkheads with matching offset inner arcs.
- **Hidden blade/fin root poke-through:** After joining radial fins or struts onto a curved shroud, run a clean revolved bore-clearance cut matching the inner shroud surface so nothing grazes moving parts.
- **Fillet/chamfer order creates zero-width faces:** Check `tangent_chain` explicitly and round vertical corners before running a wrapped perimeter fillet.
- **Small gaps between loft sections and parent solids:** Verify section bounding radii against the actual parent surface equation so lofts neither leave protruding ears nor pinch into the interior cavity.
