# Analytic Primitives & B-Rep Construction Patterns

Universal CAD kernel and feature-ordering patterns for smooth, reliable, manufacturable parametric models.

## 1. Shelling Strategy
- **Problem:** Offset/shell operations frequently fail on bodies containing multi-patch spline lofts or non-tangent curve creases (`bridge across a gap`).
- **Solution:** Shell **only the pure analytic core** (cylinders, spheres, tangent arcs, planes), removing the open faces. Join separately revolved or lofted organic end sections whose inner wall profile is explicitly offset along the surface normal by `wall_thickness`.

## 2. Bosses & Holes on Curved Surfaces (Avoiding Flare Artifacts)
- **Problem:** Projecting a fixed-angle cone along a boss axis onto a curved cylinder flares heavily on the steeply sloped flanks, because the cone travels farther before intersecting the curved wall.
- **Solution (Concentric Cap + Concave Chamfer + Base Fillet):**
  1. Intersect the cylindrical boss (`R_outer`) with a surface-concentric offset (`R_parent + protrusion`) so protrusion height stays uniform around the curvature.
  2. Join the boss to the parent body.
  3. Add a **concave `45°` chamfer** along the boss-to-body intersection seam to build material uniformly without flank flaring.
  4. Apply a **base fillet** (`fit: "reduce"`) along the new outer chamfer seam. For additive builds, its surface normal sweeps strictly between `90°` and `45°` — smooth blending with zero overhang shallower than `45°`.

## 3. Continuous Perimeter Fillets (No Sharp Corner Points)
- **Problem:** Disabling `tangent_chain` stops a fillet abruptly at angle breaks. Running a perimeter fillet across unfilleted sharp vertical corners leaves pointed horns or fails where edges meet a curved wall tangentially (`face narrows to a point`).
- **Solution:**
  1. Replace tight polyline bevels with tangent arcs inside the sketch whenever possible.
  2. Keep lips/ledges clear of tangential intersections with underlying curved faces, or loft cleanly into them.
  3. Apply **vertical/transition corner fillets FIRST**, then apply the **wrapped perimeter fillet SECOND** with `tangent_chain: true` and `fit: "reduce"`.

## 4. Unified Lofted Fairings Beat Patched Primitives
- **Problem:** Joining flat slabs with patched-on transition blocks creates visible seams, mismatched corner radii, and inconsistent visual style next to curved geometry.
- **Solution:** Model connected housings, fairings, and risers as **one continuous multi-station loft**:
  - Bury the first and last stations slightly **inside** the parent surface so the feature emerges smoothly with zero blunt end walls.
  - Keep base profiles strictly **above** internal cavity walls so nothing protrudes into working clearances.
  - Keep outer base widths within the parent surface footprint (`half_w < sqrt(R^2 - offset^2)` on cylinders) to avoid unintended underside overhangs.
  - Reuse a shared cross-section helper (consistent draft angle, corner radius, and crown curvature) across adjacent features so the part reads as one cohesive system.

## 5. Continuous Chamfers on Curved Openings
- **Problem:** Separate chamfer segments or non-tangent creases break chamfer propagation and leave sharp ridges or unchamfered flats.
- **Solution:** Cut the opening with **one closed smooth loop** (e.g., periodic spline or tangent lines + arcs) where wall height exceeds `chamfer_distance`, then apply **one unbroken chamfer**.

## 6. Protect Functional Clearances After Joins
- **Problem:** Joining ribs, vanes, mounts, or external features across a curved bore or housing often leaves small protrusions inside moving clearances.
- **Solution:** Run a final clearance cut matching the exact mating bore or swept volume *after* joining structural features, then confirm zero interference with the kernel's interference checker.

## 7. Print-in-Place Journal Bearings
- Avoid full-contact cylindrical sleeves for tight clearances—layer seams and stiction can fuse rotating parts.
- Use a **fluted journal bore**: narrow evenly spaced contact lands (e.g., `6× ±15°`) holding the target radial clearance (`~0.18–0.22 mm` for FDM), alternating with deeper relief grooves (`+0.5 to +1.0 mm` radial clearance) plus a recessed relief pocket to isolate seam blobs and clear debris.

## 8. Periodic-Spline Overshoot Traps
- **Problem:** A periodic `fit_point` spline connecting a flat segment between sharp turns bulges outward past its control points, creating unintended overhangs, steps, or uneven mating faces outside downstream trim cuts.
- **Solution:** Use **analytic revolve profiles** (lines + true circular arcs) for axisymmetric hubs, collars, domes, and bosses. Whenever a spline loft must meet a flat datum (e.g., a build plate or mounting plane), finish with an explicit planar trim cut at that datum.

## 9. Self-Supporting Internal Bridges & Curved Junctions
- **Problem:** Isolated radial spokes or struts meeting an unsupported floating ring create either flat mid-air starts or curved `≥ 45°` rim gaps between spokes that sag during additive builds.
- **Solution:**
  1. Model a **continuous self-supporting transition web** (`≥ 45°` from the build plane) spanning from the outer wall to the inner hub, buried slightly inside the parent body so tiny step faces do not cap root fillet radii.
  2. Apply the hub-to-web root fillet (`tangent_chain: true`, `fit: "exact"`).
  3. Cut **smooth arched openings** through the web later in the timeline and fillet both sides of each rim (`fit: "reduce"`). Keep remaining ribs uniform by matching cutout spacing to the circumference.
- **Tangency-pinch junctions:** Avoid placing a lofted rib's root station exactly tangent to the crest of a curved parent wall; inset it slightly below the crest so fillets avoid degenerating and intersections stay smooth.

## 10. Wear-Part Slots & Symmetric Extrusion Checks
- For slots or eyes carrying cords, straps, cables, or elastic bands, prefer **stadium/pill profiles** (semicircular ends) with generous entry fillets on both faces (`fit: "reduce"`). This removes chafing edges and shrinks flat horizontal bridges.
- **Check `symmetric` extrude conventions:** Some kernels interpret `distance` with `direction: "symmetric"` as **total span** (`±d/2`) rather than half-span (`±d`). An undersized cut creates a hidden watertight **internal cavity** instead of a through-hole—always verify expected body count after mesh export.

## 11. Curvature-Continuous (G2) Analytic-to-Organic Transitions
- **Problem:** Joining a circular arc or spline onto a straight cylinder/plane with any non-zero slope mismatch creates a visible shading crease or flat band that even a large fillet rarely hides completely.
- **Solution:** Define the transition curve with **matched position, tangent (`G1`), and zero end curvature (`G2`)** at the analytic seam (e.g., a quintic Hermite/Bezier curve). If your kernel uses `fit_point` splines without explicit tangent handles, cluster several sample points tightly near the analytic boundary so a natural cubic spline holds sub-degree tangency. Offset thin-walled interiors along the curve's **inward normal** rather than radially to preserve uniform wall thickness.

## 12. Boolean Order for Pure Curved Walls
- **Problem:** Trimming internal cutout tools with a simplified primitive (like a straight cylinder) inside a curved or flared wall leaves thin step rings wherever the true wall diverges from the clip shape, disrupting flow, assembly fit, or aesthetics.
- **Solution:** Keep curved inner/outer walls untouched by cutting internal features cleanly **past** the joining core (and applying their edge fillets) **before** joining the final revolved/lofted bounding wall.
