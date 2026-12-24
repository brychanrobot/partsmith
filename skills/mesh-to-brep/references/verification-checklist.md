# Reverse-Engineering & Export Verification Checklist

Run every check before handing off a `.step` / `.stl` to manufacturing:

1. **Source Scale Confirmed:** `.3mf` / scene transforms inspected; exported bounding box matches final build-plate/physical dimensions.
2. **Watertight & Manifold:** Every body reports `watertight: true` with expected body count (no accidental disconnected islands unless intended).
3. **Interference Free:** Solid kernel interference check reports `count: 0`, `pairs_below_threshold: 0`.
4. **Critical Clearances Match:** Measured radial/axial clearances across multiple cross-sections match the target spec within acceptable tolerance (`≤ ±0.02 mm` on analytic CAD vs reference STL).
5. **Coplanar Datum / Bed Contact:** Resting faces share exact `Z_min` (within `±0.001 mm`) for print-in-place stability.
6. **Overhang / Process Audit:** Run `check_overhangs.py --layer-sweep` (audits each body independently so small moving parts aren't masked by larger bodies or falsely supported by neighboring print-in-place bodies). Confirm `0` `[FLOATING]` islands, no unintended `[BRIDGE]` flaps/spline overshoots, and near-zero unsupported area shallower than the process limit (excluding intentional bridged cavities).
7. **Volumetric Similarity:** Regional IoU checked with `vol_diff.py` (explain any intentional aesthetic deviations).
8. **Multi-Angle `.step` Renders Inspected:** Isometric, side, bottom/bed, cutaway/section, top, and tight close-ups of every modified fillet, boss, and transition viewed with fresh eyes.
9. **Versioned Export Filenames:** Exported `.step`, `.stl`, `.3mf`, native CAD files, and renders include an explicit revision suffix (e.g., `part_v2.step`, not `part.step`) so revisions are never overwritten or confused.
10. **Interactive Viewport Updated:** Latest versioned `.step` / high-res tessellation synced to the viewer so the user can orbit freely underneath and confirm appearance.
