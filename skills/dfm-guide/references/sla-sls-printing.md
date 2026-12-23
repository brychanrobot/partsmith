# SLA / SLS / MJF 3D Printing DFM

## SLA / MSLA (Resin)
- **Hollowing & drainage:** Hollow thick solids (`wall ≥ 1.8–2.5 mm`). Place **≥ 2 drain/vent holes (`Ø ≥ 3.0 mm`)**—one near the build-plate side to prevent suction cupping, one at the opposite extreme to let resin drain.
- **Clearances:** Print-in-place/moving fits `0.20–0.35 mm` radial (allow for UV cure bleed and wash access); tight press fits `0.05–0.10 mm`.
- **Small features:** Supported pins `Ø ≥ 0.8 mm`, unsupported overhangs `≤ 2–3 mm`, embossed detail `≥ 0.25–0.4 mm`.
- **Orientation:** Tilt large flat faces `15°–35°` to shrink peel forces and avoid stepping artifacts.

## SLS / MJF (Powder Bed Fusion)
- **No supports needed** for overhangs, enabling complex internal channels and living assemblies.
- **Powder escape holes:** Hollow parts require **≥ 2 escape holes (`Ø ≥ 5.0–8.0 mm`)** for depowdering.
- **Wall thickness:** Minimum `0.8 mm` (nylon PA12); structural walls `≥ 1.5–2.0 mm` to resist warping during cool-down.
- **Clearances:** Moving/interlocking assemblies **`0.35–0.50 mm` radial** (up to `0.7 mm` inside deep narrow channels so sintered powder can be blasted out).
- **Large flat plates:** Add ribs or break up large thin planes (`> 100 mm`) to reduce thermal curl.
