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
