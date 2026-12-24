# Analytic Primitives & B-Rep Construction Patterns

Hard-won CAD kernel lessons for smooth, reliable, error-free parametric models.

## 1. Shelling Strategy (`solid.shell`)
- **Problem:** Offset/shell operations frequently fail on bodies containing multi-patch spline lofts or non-tangent circular-arc creases (`bridge across a gap`).
- **Solution:** Shell **only the pure analytic core** (cylinder + G1-tangent spherical dome + flat cut plane), removing both the opening face and the bulkhead cap. Then join separately revolved curved sections (stern/nose bulkheads) whose inner profile is explicitly offset by `wall_thickness`.

## 2. Smooth Bosses & Bezels on Curved Cylinders (Avoiding "Bat-Wings")
- **Problem:** Projecting a straight axis-X `45°` cone onto a curved Z-axis cylinder causes massive flaring on the steeply sloped top/bottom flanks ("bat-wing" distortion), because the cone travels farther before hitting the curved wall.
- **Solution (Hull-Concentric Concave Collar + Base Fillet):**
  1. Intersect the boss cylinder (`R_outer`) with a **hull-concentric cylinder** (`R_hull + protrusion`) so the boss protrudes uniformly around the curved body.
  2. Join it to the hull.
  3. Add a **concave `45°` chamfer** (`solid.chamfer`) along the boss-to-hull intersection edge—this adds material uniformly around the curve with zero bat-wings.
  4. Add a **base fillet** (`solid.fillet`, `fit: "reduce"`) along the new `135°` hull-to-collar seam. Its normal sweeps strictly from `90°` (hull) to `45°` (collar) — **smooth organic blend AND mathematically zero overhang shallower than `45°`!**

## 3. Continuous Perimeter Fillets (No Sharp Corner Points)
- **Problem:** Setting `tangent_chain: false` on a side edge stops the fillet abruptly at angle breaks. Adding a front-edge fillet onto a sharp miter corner leaves pointed horns, or fails where a deck lip intersects a curved cylinder tangentially (`face narrows to a point`).
- **Solution:**
  1. Replace tight polyline bevels with tangent arcs in the sketch itself whenever possible.
  2. Ensure the front/end lip clears the top of the underlying cylinder (`y_lip > y_cyl(x=0)`), or tapers cleanly into the dome via a loft.
  3. Apply **vertical corner fillets FIRST** (`DeckFrontCornerFillet`), then apply the **wrapped perimeter fillet SECOND** with `tangent_chain: true` and `fit: "reduce"`.

## 4. Unified Sculpted Lofts Beat Patched Slabs
- **Problem:** Extruding a flat rectangular deck and patching a separate rear fairing onto it creates visible seams, mismatched corner fillet radii, and jarring contrast next to organic curved components (like a lofted sail or boat-tail).
- **Solution:** Model the entire casing as **one continuous multi-station periodic-spline loft**:
  - Start the first and last sections strictly **inside** the curved hull/dome (`y_top < y_hull(x=0)`) so the casing melts seamlessly out of the body at both ends with zero blunt walls.
  - Keep `y_bot` strictly **above** the interior cavity ceiling (`y_bot > y_inner_max`) so nothing bulges into internal mechanisms or rubber-band bays.
  - Keep `hw_bot` strictly **inside** the outer hull cylinder width at `y_bot` (`hw_bot < sqrt(R_hull^2 - (y_bot - y_axis)^2)`) so zero underside overhang ever appears.
  - Use a shared cross-section helper (consistent tumblehome angle, shoulder radius, and top crown camber) across deck, fairings, and sail so every element reads as one product family.

## 5. Continuous Chamfers on Curved Openings
- **Problem:** Separate front/rear chamfer cuts or non-tangent creases break a chamfer chain and leave sharp V-ridges or unchamfered flats.
- **Solution:** Cut the opening with **one closed periodic spline loop**, positioned where the vertical inner wall height comfortably exceeds `chamfer_distance`, then apply **one unbroken `solid.chamfer`**.

## 6. Protecting Moving Clearances After Joining Fins
- **Problem:** Extruded fins, struts, or rudders joined across a curved shroud or bore often poke slightly into rotating clearances.
- **Solution:** Always run a final revolved bore-clearance cut (`operation: "cut"`) matching the exact inner shroud/bearing profile *after* all fins and ribs are joined, then confirm with `inspect.interference`.

## 7. Print-in-Place Journal Bearings
- Avoid full-contact cylindrical sleeves for small clearances—stiction welds layers together.
- Use a **6-fluted journal bore**: 6 narrow lands (e.g. `±15°` at `0°, 60°, ...`) holding the tight radial clearance (`~0.18–0.22 mm` for FDM), alternating with 6 deeper relief grooves (`+0.5 to +1.0 mm` radial clearance) plus a rear relief pocket to shed stray seam blobs and drain debris.

## 8. Periodic-Spline Overshoot Traps
- **Problem:** A periodic `fit_point` spline bridging a straight edge between two sharp turns (e.g., the flat bottom of an eyelet profile) **bulges past its control points** — creating hidden overhanging flaps outside downstream trim cuts or uneven bed contact.
- **Solution:** Use **pure revolved analytic profiles** (lines + true circular arcs) for axisymmetric hubs, collars, domes, and eyelets. Whenever a spline loft *must* sit flush on a datum (such as the print bed `Z_min`), finish with an explicit flat planar trim cut at that datum.

## 9. Continuous Support-Free Diffuser Cones, Arch Windows & Fin Roots
- **Problem:** Separate radial struts joined onto a curved hub/shroud leave either sharp polygonal crease seams or curved `>= 45°` mid-air rim gaps between spokes that print poorly without supports.
- **Solution:**
  1. Revolve a **continuous `>= 45°` diffuser cone** straight from the hub into the solid shroud wall (buried slightly inside the parent hub surface so no tiny step face caps the fillet radius).
  2. Apply a generous **hourglass root fillet** (`tangent_chain: true`, `fit: "exact"`).
  3. Cut **smooth-spline arch windows** through the cone later in the timeline and fillet both inner and outer arch rims (`fit: "reduce"`). Keep spokes uniform by spacing arch shoulders evenly.
- **Fin-to-shroud valleys:** Place a fin's innermost loft station slightly below the shroud's rounded crest rather than tangent to it — this removes pointed V-valleys and prevents tangency-pinch fillet failures.

## 10. Wear-Part Slots & Symmetric Extrusion Checks
- For slots carrying rubber bands, cables, or cords, replace sharp rectangular cutouts with **stadium/pill slots** (semicircular top/bottom saddles) and wrap both outer entry openings with generous fillets (`fit: "reduce"`). This eliminates sharp chafing edges and narrows flat top bridges.
- **Verify `symmetric` extrude distance convention:** Some CAD kernels treat `distance` with `direction: "symmetric"` as **total width** (`±d/2`), not half-width (`±d`). An undersized cut leaves a watertight **internal hollow void** instead of a through-hole — always confirm expected body count in `inspect_mesh.py`!

## 11. G2-Continuous Cylinder-to-Tail Transitions
- **Problem:** Joining a circular arc onto a cylinder with even a modest non-zero tangent angle (e.g. `14°`) creates a visible crease/band that even a large fillet cannot hide.
- **Solution:** Replace the arc with an open **G2-quintic boat-tail spline** (`dr/dz = 0`, `d²r/dz² = 0` at the cylinder seam), tightly clustering control points near the cylinder join so a natural cubic `fit_point` spline preserves sub-degree tangency and curvature continuity. Offset the inner cavity wall along the exact inward normal (`(-1, dr/dz) / hypot(1, dr/dz)`) to maintain uniform wall thickness.

## 12. Zero-Lip Outer Shroud Join Order
- **Problem:** Clipping internal spoke/arch cutouts with a straight cylinder inside a curved nozzle/shroud bellmouth leaves a thin residual step ring (`0.03–0.9 mm`) wherever the shroud flares wider than the clip radius, causing flow turbulence.
- **Solution:** Remove the clip cylinder, cut internal windows cleanly all the way past the diffuser cone, apply rim fillets **first**, and join the revolved outer shroud **last** — keeping the entire curved inner shroud surface pure, unbroken, and lip-free.
