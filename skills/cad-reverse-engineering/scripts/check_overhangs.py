#!/usr/bin/env python3
"""Audit mesh overhang angles against any build axis and max overhang limit (default 45 deg from horizontal)."""
import argparse
import json
import numpy as np
import trimesh

AXIS_MAP = {
    "z": np.array([0.0, 0.0, 1.0]),
    "-z": np.array([0.0, 0.0, -1.0]),
    "y": np.array([0.0, 1.0, 0.0]),
    "-y": np.array([0.0, -1.0, 0.0]),
    "x": np.array([1.0, 0.0, 0.0]),
    "-x": np.array([-1.0, 0.0, 0.0]),
}


def parse_region(spec):
    name, vals = spec.split(":", 1)
    xmin, xmax, ymin, ymax, zmin, zmax = [float(v) for v in vals.split(",")]
    return name, (xmin, xmax, ymin, ymax, zmin, zmax)


def analyze(name, cents, norms, areas, mask, up_vec, max_deg, bed_tol):
    n = norms[mask]
    a = areas[mask]
    c = cents[mask]
    if len(n) == 0:
        return {"region": name, "triangles": 0, "downward_triangles": 0, "bad_area_mm2": 0.0}
    dot_up = n @ up_vec
    # Ignore faces resting directly on build plate (lowest coordinate along up_vec)
    proj = cents @ up_vec
    bed_min = proj.min()
    on_bed = (cents[mask] @ up_vec) <= (bed_min + bed_tol)
    down = (dot_up < -0.05) & (~on_bed)
    if not down.any():
        return {
            "region": name,
            "triangles": int(mask.sum()),
            "downward_triangles": 0,
            "downward_area_mm2": 0.0,
            "bad_area_mm2": 0.0,
        }
    # Angle from horizontal plane: 90 deg = vertical wall, 45 deg = 45 deg overhang, 0 deg = flat downward face
    angle_from_horiz = np.degrees(np.arccos(np.clip(-dot_up, -1.0, 1.0)))
    thresh = -np.cos(np.radians(max_deg))
    bad = down & (dot_up < thresh)
    res = {
        "region": name,
        "triangles": int(mask.sum()),
        "downward_triangles": int(down.sum()),
        "downward_area_mm2": round(float(a[down].sum()), 2),
        "min_angle_from_horiz_deg": round(float(angle_from_horiz[down].min()), 1),
        "bad_area_mm2": round(float(a[bad].sum()), 2),
        "bad_ratio_pct": round(float(100.0 * a[bad].sum() / max(a[down].sum(), 1e-9)), 2),
        "worst_examples": [],
    }
    if bad.any():
        bp, bn, ba = c[bad], n[bad], a[bad]
        idx = np.argsort(ba)[::-1][:5]
        for i in idx:
            res["worst_examples"].append({
                "area_mm2": round(float(ba[i]), 3),
                "pos": [round(float(v), 2) for v in bp[i]],
                "norm": [round(float(v), 2) for v in bn[i]],
            })
    return res


def main():
    ap = argparse.ArgumentParser(description="Check overhang angles on an STL/3MF/OBJ mesh.")
    ap.add_argument("path", help="Path to mesh file")
    ap.add_argument("--up", choices=list(AXIS_MAP.keys()), default="z", help="Build up axis (default: z)")
    ap.add_argument("--min-angle", type=float, default=45.0, help="Minimum safe angle from horizontal in deg (default: 45)")
    ap.add_argument("--bed-tol", type=float, default=0.05, help="Ignore faces within this distance of build plate (mm)")
    ap.add_argument("--body", type=int, default=-1, help="Check specific body index (-1 = all bodies)")
    ap.add_argument("--region", action="append", default=[], help="Filter box name:xmin,xmax,ymin,ymax,zmin,zmax")
    ap.add_argument("--json", action="store_true", help="Emit JSON output")
    args = ap.parse_args()

    loaded = trimesh.load(args.path)
    if isinstance(loaded, trimesh.Scene):
        parts = []
        for g in loaded.geometry.values():
            parts.extend(g.split(only_watertight=False))
    else:
        parts = loaded.split(only_watertight=False)
    parts.sort(key=lambda p: len(p.faces), reverse=True)
    mesh = parts[args.body] if args.body >= 0 else trimesh.util.concatenate(parts)

    cents = mesh.triangles_center
    norms = mesh.face_normals
    areas = mesh.area_faces
    up_vec = AXIS_MAP[args.up]

    results = []
    if args.region:
        for spec in args.region:
            name, (x0, x1, y0, y1, z0, z1) = parse_region(spec)
            mask = (
                (cents[:, 0] >= x0) & (cents[:, 0] <= x1) &
                (cents[:, 1] >= y0) & (cents[:, 1] <= y1) &
                (cents[:, 2] >= z0) & (cents[:, 2] <= z1)
            )
            results.append(analyze(name, cents, norms, areas, mask, up_vec, args.min_angle, args.bed_tol))
    else:
        mask = np.ones(len(cents), dtype=bool)
        results.append(analyze("Whole mesh", cents, norms, areas, mask, up_vec, args.min_angle, args.bed_tol))

    if args.json:
        print(json.dumps(results, indent=2))
        return

    for r in results:
        print(f"=== {r['region']} ===")
        print(f"  Triangles: {r['triangles']}, downward (off-bed): {r['downward_triangles']}")
        if r["downward_triangles"] == 0:
            print("  No downward-facing triangles.")
            continue
        print(f"  Min angle from horizontal: {r['min_angle_from_horiz_deg']:.1f} deg")
        print(f"  Area shallower than {args.min_angle:.0f} deg: {r['bad_area_mm2']:.2f} mm^2 / {r['downward_area_mm2']:.2f} mm^2 ({r['bad_ratio_pct']:.2f}%)")
        for ex in r["worst_examples"]:
            print(f"    area={ex['area_mm2']:.3f} pos={ex['pos']} norm={ex['norm']}")


if __name__ == "__main__":
    main()
