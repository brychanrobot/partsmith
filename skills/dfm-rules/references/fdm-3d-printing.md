# FDM / FFF 3D Printing DFM

Assumptions: typical `0.4 mm` nozzle, `0.16–0.20 mm` layer height (scale minimums proportionally for other nozzles).

## Overhangs & Bridging
- **Self-supporting limit:** Keep downward-facing slopes **≥ 45° from horizontal** (`|nz| ≤ 0.7071`). Prefer `50°+` for crisp cosmetic surfaces.
- **90°→45° base-fillet rule:** A concave fillet directly between a vertical wall and a horizontal ledge hits `0°` overhang near the ledge. Instead, add a **concave `45°` chamfer collar first**, then fillet the `135°` seam between the vertical wall and collar—normal sweeps strictly `90° → 45°` with zero horizontal overhang.
- **Circular horizontal holes/bores:** Use a teardrop top, chamfered bottom bevel, or surface-concentric `45°` collared boss to prevent drooping bottom rims.
- **Bridges:** Straight flat bridges print cleanly up to `~15–25 mm` when anchored on both ends. Avoid unsupported curved arches or cantilevered lips.

## Clearances & Print-in-Place Mechanisms
| Fit Type | Radial Clearance | Diametral Clearance | Notes |
| --- | --- | --- | --- |
| Press / interference | `0.00–0.05 mm` | `0.00–0.10 mm` | Material- & printer-dependent |
| Snug sliding / alignment | `0.10–0.15 mm` | `0.20–0.30 mm` | Smooth linear fit |
| **Print-in-place rotating** | **`0.18–0.25 mm`** | **`0.36–0.50 mm`** | Use **6-fluted lands** + deeper relief grooves to prevent seam welding! |
| Loose / free-spinning | `0.30–0.50 mm` | `0.60–1.00 mm` | Tolerates rough first layers |

- Add **labyrinth/undercut clearance** at rotating shoulders facing the build plate (`Z_min`).
- Include **internal clearance cuts** after joining ribs, vanes, or mounts near moving clearances.

## Build-Plate Contact & Edges
- **Bottom edges (`Z = Z_min`):** Always use a **`0.6–1.5 mm` chamfer** (not a fillet!) on faces resting on the build plate—fillets start horizontally (`0°` overhang) and curl badly on layer 1–3, while chamfers print crisply and suppress elephant's foot.
- **Vertical edges & top edges:** Use real **fillets** for aesthetics, strength, and smooth outer perimeters.
- **Large openings touching the plate:** Add a generous continuous chamfer (`1.5–2.5 mm`) for easy access, clean bridging/first layers, and reduced warping.

## Walls, Ribs & Strength
- **Minimum structural wall:** `≥ 1.2–1.6 mm` (3–4 perimeters); waterproof/buoyant shells `≥ 2.4–4.5 mm`.
- **Anisotropy:** Layer adhesion (Z) is significantly weaker than XY—orient bending loads across continuous XY perimeters, and avoid thin vertical pins under shear.
- **Fine details:** Embossed text/features `≥ 0.6–0.8 mm` wide, `≥ 0.4–0.6 mm` deep.
- **Step/STL export:** Export **`.step`** for modern slicers (PrusaSlicer, OrcaSlicer, Bambu Studio) or fine STL (`chord ≤ 0.05 mm`) so curves don't facet.
