# CNC Machining DFM (3- & 5-Axis)

## Internal Corners & Pocket Depths
- **Never specify sharp 90° internal vertical corners.** Always add internal corner fillets **larger than the cutter radius**—ideally `R_corner ≥ 1.25 × R_tool` (e.g., `R ≥ 3.2 mm` for a `Ø 6 mm` end mill) so the tool doesn't stall and chatter.
- **Pocket depth limit:** Keep pocket depth **`≤ 4 × tool diameter`** (absolute practical max `6 ×` with specialized tooling). For a given depth `D`, require `R_corner ≥ D / 6` (better `D / 4`).
- **Floor fillets:** Keep bottom pocket corners sharp (flat end mill) or match a standard bull-nose radius (`0.5, 1.0, 1.5, 2.0 mm`). Don't casually add arbitrary 3D curved floor fillets unless you want expensive ball-nose finishing.

## Chamfers vs Fillets
- **External top/perimeter edges:** Prefer **45° chamfers** (`0.5–1.5 mm`) over 3D fillets—chamfer mills cut them in a single fast pass; fillets require slow multi-pass ball-nose surfacing.

## Setups, Undercuts & Fixturing
- **Minimize setups:** Design features accessible along the `6` cardinal axes (ideally `1–2` setups on 3-axis).
- **Undercuts:** Avoid hidden T-slots or dovetails unless strictly needed; use standard T-slot/woodruff cutter sizes if unavoidable.
- **Holes & threads:**
  - Use **standard drill/tap sizes** (metric ISO / UNC).
  - Keep hole depth **`≤ 4–6 × Ø`** (deep gun-drilling costs more).
  - Keep **threaded depth `≤ 3 × Ø`** (beyond `1.5–2 × Ø` adds minimal pullout strength).
  - Leave thread relief / clearance from blind-hole bottoms and nearby walls.
- **Thin walls:** Metals `≥ 0.8–1.0 mm` (prefer `≥ 1.5 mm`); plastics `≥ 1.5–2.0 mm` to avoid chatter and deflection.
- **Tolerances:** Default `±0.10–0.15 mm` (ISO 2768-m). Call out tight tolerances (`±0.025 mm` or GD&T) **only** on functional mating surfaces.
