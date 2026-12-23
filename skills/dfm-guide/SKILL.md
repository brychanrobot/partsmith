---
name: dfm-guide
description: Design for Manufacturing (DFM) rules, tolerances, clearances, and best practices across FDM 3D printing, SLA/SLS, CNC machining, sheet metal, and injection molding. Use when designing new parts, reviewing geometry, or fixing manufacturability issues.
---

# Design for Manufacturing (DFM) Guide

Route to the matching process reference before finalizing dimensions, wall thicknesses, clearances, fillets, or part orientation:

| Process | Reference | Primary Cost / Failure Drivers |
| --- | --- | --- |
| **FDM / FFF 3D Printing** | [references/fdm-3d-printing.md](references/fdm-3d-printing.md) | Overhangs `< 45°`, bed adhesion, print-in-place stiction, Z-axis weakness, elephant's foot |
| **SLA / SLS / MJF Printing** | [references/sla-sls-printing.md](references/sla-sls-printing.md) | Suction cupping, resin/powder trapping, warping of thin walls, minimum escape holes |
| **CNC Machining (3- & 5-axis)** | [references/cnc-machining.md](references/cnc-machining.md) | Sharp internal corners, deep narrow pockets, extra setups/undercuts, non-standard holes |
| **Sheet Metal Bending/Cutting** | [references/sheet-metal.md](references/sheet-metal.md) | Bend radius too tight, holes near bend lines, missing bend reliefs, flange too short |
| **Injection Molding** | [references/injection-molding.md](references/injection-molding.md) | Missing draft, uneven wall thickness (sink/warp), side-action undercuts, sharp roots |

## Universal DFM Workflow
1. **Confirm manufacturing process, material, and build/datum orientation first**—a fillet that saves a CNC pocket can cause a nasty overhang in FDM.
2. **Design clearances parametrically** so tolerances can be dialed in after test prints or first articles without rebuilding features.
3. **Prefer self-locating, self-supporting geometry** (chamfered bed contacts, consistent wall thicknesses, generous fillets at stress risers).
4. **Minimize secondary operations** (supports, extra setups, EDM, side actions, post-machining).
5. **Audit numerically and visually** (use `cad-reverse-engineering/scripts/check_overhangs.py` for additive, section cuts for uniform walls/reliefs, interference checks for assemblies).
