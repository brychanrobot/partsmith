# CAD & DFM Guardrails

These rules apply whenever designing, reverse-engineering, reviewing, or exporting 3D mechanical CAD models for manufacturing.

- **Always verify source transforms before measuring.** When reverse-engineering a `.3mf`, `.obj`, or assembly container, inspect its scene/build transform (`scale`, rotation, translation) first. Print-plate scales (e.g. `1.09×`) change bearing clearances and overall envelope.
- **Keep geometry analytic where possible.** Prefer cylinders, spheres, true arcs, and `solid.shell` / constant-radius fillets over dense spline approximations. Reserve periodic spline lofts for genuinely organic fairings, casings, and transitions.
- **Verify numerically before declaring a revision done.** Check watertightness, body count, coplanar bed contact (for print-in-place parts), exact mating/journal clearances, zero solid interference (`count: 0`), and process-specific overhang/feature limits.
- **Inspect visually from multiple angles.** Render isometric, side, bottom/belly, cutaway/section, and close-up views of every changed transition or fillet—numeric checks alone miss aesthetic defects (like sharp fillet terminations, "bat-wing" flares, or awkward steps).
- **Prefer real CAD features over fake chamfers or ad-hoc approximations.** Use real fillets, chamfers, and shells. When combining a fillet and a chamfer at a corner, choose the order deliberately so tangent chains wrap cleanly without narrowing a face to a zero-width point.
- **Match the design language across the whole part.** When upgrading one visible component (e.g., smoothing a sail or rounding portholes), verify adjacent surfaces (deck, fairings, transitions) don't read as mismatched slabs or raw seams.
- **Keep inline 3D viewers unobstructed.** Never draw opaque floor/build-plate planes that block orbiting underneath the part; auto-fit quantization bounds per model; and slice binary buffers (`ab.slice(off, off + len)`) before constructing multi-byte typed arrays (`Uint32Array` / `Float32Array`) to avoid alignment errors.
