# Sheet Metal DFM

Assume sheet thickness **`T`** (e.g., `1.0–3.0 mm` steel/aluminum).

- **Minimum inside bend radius:** **`R_in ≥ 1.0 × T`** (aluminum 6061-T6 often needs `≥ 1.5–2.0 × T` to prevent cracking). Standardize all bends on one part to the **same radius** to avoid die swaps.
- **Minimum flange length:** **`L_flange ≥ 4 × T + R_in`** so the sheet sits reliably on the V-die shoulders without slipping inside.
- **Hole-to-bend distance:** Keep hole edges **`≥ 2.5 × T + R_in`** from the bend line (slots `≥ 4 × T + R_in`) to prevent oval distortion during bending.
- **Minimum hole / slot width:** **`D ≥ 1.0 × T`** (laser/punch; `≥ 1.5 × T` preferred for punch longevity).
- **Bend reliefs:** Always add rectangular/round reliefs at bend ends where a flange meets a straight edge: width `≥ T`, depth `≥ T + R_in`.
- **Corner fillets:** Round sharp external tabs (`R ≥ 1–2 mm`) for safety and deburring efficiency.
- **K-factor & flat pattern:** Verify K-factor (`~0.33–0.45` depending on `R_in/T` and material) before releasing DXF flat patterns.
- **Edge distance:** Keep cut holes `≥ 2 × T` from outer sheet edges to prevent bulging.
