#!/usr/bin/env python3
"""Audit mesh overhang angles, connected overhang islands, and unsupported floating starts/bridges.

Works on any STL/3MF/OBJ with any build axis (--up) and minimum safe angle from horizontal (--min-angle).
When a mesh contains multiple bodies (e.g. print-in-place assemblies), audits each body independently
so small moving parts are never crowded out by large bodies and neighboring bodies never falsely act
as previous-layer support.

Groups bad faces into connected islands (using mesh face adjacency) so flat mid-air rings, spline
overshoots, and shallow conical shelves surface immediately as single high-visibility findings.
For any island with a flat or near-flat bottom start (avg angle < 20 deg OR min angle < 12 deg),
checks whether material exists directly beneath its bottom starting band on the previous print layer
(--layer-step mm below) to classify FLOATING mid-air starts, BRIDGES, and SUPPORTED ledges.
"""
import argparse
import json
import networkx as nx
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


def basis_from_up(up_vec):
    ref = np.array([1.0, 0.0, 0.0]) if abs(up_vec[0]) < 0.9 else np.array([0.0, 1.0, 0.0])
    u = np.cross(up_vec, ref)
    u /= np.linalg.norm(u)
    v = np.cross(up_vec, u)
    return u, v


def slice_support_fraction(mesh, plane_pt, up_vec, u_ax, v_ax, sample_pts, tol=0.55):
    """Estimate fraction of 3D sample_pts supported by cross-section segments on the layer just below."""
    segs = trimesh.intersections.mesh_plane(mesh, plane_normal=up_vec, plane_origin=plane_pt)
    if segs is None or len(segs) == 0:
        return 0.0
    p0 = segs[:, 0, :]
    p1 = segs[:, 1, :]
    lens = np.linalg.norm(p1 - p0, axis=1)
    seg_pts = []
    for a, b, L in zip(p0, p1, lens):
        n_sub = max(1, int(np.ceil(L / 0.35)))
        ts = np.linspace(0.0, 1.0, n_sub + 1)[:, None]
        seg_pts.append(a + ts * (b - a))
    if not seg_pts:
        return 0.0
    below_3d = np.vstack(seg_pts)
    bu = below_3d @ u_ax
    bv = below_3d @ v_ax
    su = sample_pts @ u_ax
    sv = sample_pts @ v_ax
    # Chunked min-distance check (pure numpy, zero extra deps)
    tol2 = tol * tol
    supported = 0
    chunk = 64
    for i in range(0, len(su), chunk):
        du = su[i:i + chunk, None] - bu[None, :]
        dv = sv[i:i + chunk, None] - bv[None, :]
        min_d2 = (du * du + dv * dv).min(axis=1)
        supported += int((min_d2 <= tol2).sum())
    return supported / max(len(su), 1)


def find_islands(mesh, bad_mask, cents, norms, areas, up_vec, layer_step, support_tol, min_island_area, max_islands):
    bad_idx = np.flatnonzero(bad_mask)
    if len(bad_idx) == 0:
        return []
    bad_set = set(bad_idx.tolist())
    g = nx.Graph()
    g.add_nodes_from(bad_idx.tolist())
    adj = mesh.face_adjacency
    for a, b in adj:
        ai, bi = int(a), int(b)
        if ai in bad_set and bi in bad_set:
            g.add_edge(ai, bi)

    u_ax, v_ax = basis_from_up(up_vec)
    proj_all = cents @ up_vec
    dot_up = norms @ up_vec
    angle_horiz = np.degrees(np.arccos(np.clip(-dot_up, -1.0, 1.0)))

    islands = []
    for comp in nx.connected_components(g):
        idxs = np.array(list(comp), dtype=np.int64)
        tot_a = float(areas[idxs].sum())
        if tot_a < min_island_area:
            continue
        p = proj_all[idxs]
        w = areas[idxs]
        c_mean = np.average(cents[idxs], axis=0, weights=w)
        ang_min = float(angle_horiz[idxs].min())
        ang_avg = float(np.average(angle_horiz[idxs], weights=w))
        info = {
            "area_mm2": round(tot_a, 2),
            "faces": int(len(idxs)),
            "z_min": round(float(p.min()), 2),
            "z_max": round(float(p.max()), 2),
            "center": [round(float(v), 2) for v in c_mean],
            "min_angle_deg": round(ang_min, 1),
            "avg_angle_deg": round(ang_avg, 1),
            "support_pct": None,
            "severity": "OVERHANG",
        }
        # For islands with flat or near-flat bottom starts (including curved flaps/overshoots whose
        # sides tilt steeper), verify whether previous layer supports their bottom starting band.
        if (ang_avg < 20.0 or ang_min < 12.0) and tot_a >= 1.5:
            z_lo_isl = float(p.min())
            band_mask = p <= (z_lo_isl + max(layer_step * 1.6, 0.50))
            band_idxs = idxs[band_mask] if band_mask.any() else idxs
            if len(band_idxs) > 200:
                step = max(1, len(band_idxs) // 200)
                spts = cents[band_idxs[::step]]
            else:
                spts = cents[band_idxs]
            plane_pt = c_mean + (z_lo_isl - layer_step - float(c_mean @ up_vec)) * up_vec
            sup = slice_support_fraction(mesh, plane_pt, up_vec, u_ax, v_ax, spts, tol=support_tol)
            info["support_pct"] = round(100.0 * sup, 1)
            if sup < 0.05:
                info["severity"] = "FLOATING"
            elif sup < 0.50:
                info["severity"] = "BRIDGE"
            else:
                info["severity"] = "SUPPORTED"
        islands.append(info)

    # Sort: FLOATING first, then BRIDGE, then largest area
    sev_rank = {"FLOATING": 0, "BRIDGE": 1, "OVERHANG": 2, "SUPPORTED": 3}
    islands.sort(key=lambda d: (sev_rank.get(d["severity"], 9), -d["area_mm2"]))
    return islands[:max_islands]


def analyze(name, mesh, cents, norms, areas, mask, up_vec, max_deg, bed_tol, layer_step, support_tol, min_island_area, max_islands):
    n = norms[mask]
    a = areas[mask]
    c = cents[mask]
    if len(n) == 0:
        return {"region": name, "triangles": 0, "downward_triangles": 0, "bad_area_mm2": 0.0, "islands": []}
    dot_up = n @ up_vec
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
            "islands": [],
        }
    angle_from_horiz = np.degrees(np.arccos(np.clip(-dot_up, -1.0, 1.0)))
    thresh = -np.cos(np.radians(max_deg))
    bad_local = down & (dot_up < thresh)
    bad_global = np.zeros(len(cents), dtype=bool)
    bad_global[np.flatnonzero(mask)[bad_local]] = True

    islands = find_islands(
        mesh, bad_global, cents, norms, areas, up_vec,
        layer_step=layer_step, support_tol=support_tol,
        min_island_area=min_island_area, max_islands=max_islands,
    )
    res = {
        "region": name,
        "triangles": int(mask.sum()),
        "downward_triangles": int(down.sum()),
        "downward_area_mm2": round(float(a[down].sum()), 2),
        "min_angle_from_horiz_deg": round(float(angle_from_horiz[down].min()), 1),
        "bad_area_mm2": round(float(a[bad_local].sum()), 2),
        "bad_ratio_pct": round(float(100.0 * a[bad_local].sum() / max(a[down].sum(), 1e-9)), 2),
        "islands": islands,
        "worst_examples": [],
    }
    if bad_local.any():
        bp, bn, ba = c[bad_local], n[bad_local], a[bad_local]
        idx = np.argsort(ba)[::-1][:5]
        for i in idx:
            res["worst_examples"].append({
                "area_mm2": round(float(ba[i]), 3),
                "pos": [round(float(v), 2) for v in bp[i]],
                "norm": [round(float(v), 2) for v in bn[i]],
            })
    return res


def cluster_unsupported_segments(mids, lens, cluster_dist=2.5, min_len=1.5):
    """Group nearby unsupported contour midpoints into localized findings with center & length."""
    if len(mids) == 0:
        return []
    g = nx.Graph()
    g.add_nodes_from(range(len(mids)))
    d2_lim = cluster_dist * cluster_dist
    if len(mids) <= 1200:
        diff = mids[:, None, :] - mids[None, :, :]
        d2 = (diff * diff).sum(axis=2)
        ii, jj = np.where((d2 <= d2_lim) & (np.triu(np.ones_like(d2, dtype=bool), k=1)))
        for i, j in zip(ii.tolist(), jj.tolist()):
            g.add_edge(i, j)
    else:
        # Simple chunked fallback for huge slices
        for i in range(0, len(mids), 128):
            diff = mids[i:i + 128, None, :] - mids[None, :, :]
            d2 = (diff * diff).sum(axis=2)
            ii, jj = np.where(d2 <= d2_lim)
            for a, b in zip(ii.tolist(), jj.tolist()):
                ga = i + a
                if ga < b:
                    g.add_edge(ga, b)
    clusters = []
    for comp in nx.connected_components(g):
        idxs = np.array(list(comp), dtype=np.int64)
        tot_l = float(lens[idxs].sum())
        if tot_l < min_len:
            continue
        ctr = np.average(mids[idxs], axis=0, weights=lens[idxs])
        clusters.append({
            "length_mm": round(tot_l, 2),
            "center": [round(float(v), 2) for v in ctr],
        })
    clusters.sort(key=lambda d: -d["length_mm"])
    return clusters


def sweep_body_layers(body_name, mesh, up_vec, u_ax, v_ax, bed_tol, support_tol, step_mm, min_unsup_len=1.5):
    """Sweep slices along --up for a single body to catch unsupported mid-air contour starts."""
    proj_all = mesh.vertices @ up_vec
    z_lo = float(proj_all.min()) + max(bed_tol, 0.5)
    z_hi = float(proj_all.max()) - 0.5
    c_mid = mesh.bounds.mean(axis=0)
    findings = []
    zs = np.arange(z_lo, z_hi, step_mm)
    prev_pts = None
    tol2 = (support_tol + step_mm * 1.15) ** 2
    for zv in zs:
        pt = c_mid + (float(zv) - float(c_mid @ up_vec)) * up_vec
        segs = trimesh.intersections.mesh_plane(mesh, plane_normal=up_vec, plane_origin=pt)
        if segs is None or len(segs) == 0:
            prev_pts = None
            continue
        p0, p1 = segs[:, 0, :], segs[:, 1, :]
        lens = np.linalg.norm(p1 - p0, axis=1)
        mids = 0.5 * (p0 + p1)
        if prev_pts is not None and len(mids) > 0:
            su, sv = mids @ u_ax, mids @ v_ax
            bu, bv = prev_pts @ u_ax, prev_pts @ v_ax
            ok_all = np.zeros(len(su), dtype=bool)
            chunk = 128
            for i in range(0, len(su), chunk):
                du = su[i:i + chunk, None] - bu[None, :]
                dv = sv[i:i + chunk, None] - bv[None, :]
                ok_all[i:i + chunk] = (du * du + dv * dv).min(axis=1) <= tol2
            bad_mask = ~ok_all
            if bad_mask.any():
                clusters = cluster_unsupported_segments(mids[bad_mask], lens[bad_mask], min_len=min_unsup_len)
                for cl in clusters:
                    findings.append({
                        "body": body_name,
                        "z": round(float(zv), 2),
                        "unsupported_mm": cl["length_mm"],
                        "center": cl["center"],
                    })
        sub = []
        for a, b, L in zip(p0, p1, lens):
            if L > 0.6:
                ts = np.linspace(0.0, 1.0, min(6, int(np.ceil(L / 0.5))) + 1)[:, None]
                sub.append(a + ts * (b - a))
            else:
                sub.append(np.vstack([a, b]))
        prev_pts = np.vstack(sub) if sub else None
    return findings


def main():
    ap = argparse.ArgumentParser(description="Check overhang angles, islands, and floating mid-air starts.")
    ap.add_argument("path", help="Path to mesh file")
    ap.add_argument("--up", choices=list(AXIS_MAP.keys()), default="z", help="Build up axis (default: z)")
    ap.add_argument("--min-angle", type=float, default=45.0, help="Minimum safe angle from horizontal in deg (default: 45)")
    ap.add_argument("--bed-tol", type=float, default=0.05, help="Ignore faces within this distance of build plate (mm)")
    ap.add_argument("--layer-step", type=float, default=0.35, help="Probe distance below flat islands for support check (mm)")
    ap.add_argument("--support-tol", type=float, default=0.55, help="Max XY distance to prior-layer wall to count as supported (mm)")
    ap.add_argument("--min-island-area", type=float, default=2.0, help="Hide overhang islands smaller than this area (mm^2)")
    ap.add_argument("--max-islands", type=int, default=12, help="Max islands to print per region")
    ap.add_argument("--layer-sweep", action="store_true", help="Sweep slices per body along --up to catch unsupported mid-air rims even at >= 45 deg")
    ap.add_argument("--layer-sweep-step", type=float, default=0.40, help="Z step for --layer-sweep (mm)")
    ap.add_argument("--min-unsup-len", type=float, default=1.5, help="Min clustered unsupported perimeter length (mm) for --layer-sweep")
    ap.add_argument("--body", type=int, default=-1, help="Check specific body index (-1 = audit each body separately)")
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
    up_vec = AXIS_MAP[args.up]
    u_ax, v_ax = basis_from_up(up_vec)

    if args.body >= 0:
        audit_targets = [(f"Body {args.body}", parts[args.body])]
    elif len(parts) > 1:
        audit_targets = [(f"Body {i}", p) for i, p in enumerate(parts)]
    else:
        audit_targets = [("Whole mesh", parts[0])]

    results = []
    # Always audit each target body independently so small moving parts never hide behind larger bodies
    # and separate print-in-place bodies never falsely count as support for each other!
    for label, bmesh in audit_targets:
        bc, bn, ba = bmesh.triangles_center, bmesh.face_normals, bmesh.area_faces
        whole_mask = np.ones(len(bc), dtype=bool)
        results.append(analyze(
            label, bmesh, bc, bn, ba, whole_mask, up_vec,
            args.min_angle, args.bed_tol, args.layer_step, args.support_tol,
            args.min_island_area, args.max_islands,
        ))
        for spec in args.region:
            rname, (x0, x1, y0, y1, z0, z1) = parse_region(spec)
            mask = (
                (bc[:, 0] >= x0) & (bc[:, 0] <= x1) &
                (bc[:, 1] >= y0) & (bc[:, 1] <= y1) &
                (bc[:, 2] >= z0) & (bc[:, 2] <= z1)
            )
            if mask.any():
                results.append(analyze(
                    f"{label} :: {rname}", bmesh, bc, bn, ba, mask, up_vec,
                    args.min_angle, args.bed_tol, args.layer_step, args.support_tol,
                    args.min_island_area, args.max_islands,
                ))

    unsupported_layers = []
    if args.layer_sweep:
        for label, bmesh in audit_targets:
            unsupported_layers.extend(sweep_body_layers(
                label, bmesh, up_vec, u_ax, v_ax,
                bed_tol=args.bed_tol, support_tol=args.support_tol,
                step_mm=args.layer_sweep_step, min_unsup_len=args.min_unsup_len,
            ))

    if args.json:
        print(json.dumps({"results": results, "unsupported_layers": unsupported_layers}, indent=2))
        return

    for r in results:
        print(f"=== {r['region']} ===")
        print(f"  Triangles: {r['triangles']}, downward (off-bed): {r['downward_triangles']}")
        if r["downward_triangles"] == 0:
            print("  No downward-facing triangles.")
            continue
        print(f"  Min angle from horizontal: {r['min_angle_from_horiz_deg']:.1f} deg")
        print(f"  Area shallower than {args.min_angle:.0f} deg: {r['bad_area_mm2']:.2f} mm^2 / {r['downward_area_mm2']:.2f} mm^2 ({r['bad_ratio_pct']:.2f}%)")
        if r["islands"]:
            print(f"  Connected overhang islands (>= {args.min_island_area:.1f} mm^2):")
            for isl in r["islands"]:
                sup = f" support={isl['support_pct']:.1f}%" if isl["support_pct"] is not None else ""
                print(
                    f"    [{isl['severity']}] area={isl['area_mm2']:.2f} mm^2 "
                    f"z=[{isl['z_min']:.2f}, {isl['z_max']:.2f}] "
                    f"angle={isl['min_angle_deg']:.1f}..{isl['avg_angle_deg']:.1f} deg "
                    f"center={isl['center']}{sup}"
                )
    if args.layer_sweep:
        print(f"=== Unsupported layer-start sweep (step={args.layer_sweep_step:.2f} mm, per-body) ===")
        if not unsupported_layers:
            print(f"  No unsupported contour starts >= {args.min_unsup_len:.1f} mm found.")
        else:
            by_body = {}
            for ul in unsupported_layers:
                by_body.setdefault(ul["body"], []).append(ul)
            for bname, items in by_body.items():
                items_sorted = sorted(items, key=lambda d: -d["unsupported_mm"])[:10]
                items_sorted.sort(key=lambda d: d["z"])
                for ul in items_sorted:
                    print(
                        f"  [UNSUP_START] {ul['body']} z={ul['z']:.2f} mm "
                        f"len={ul['unsupported_mm']:.2f} mm center={ul['center']}"
                    )


if __name__ == "__main__":
    main()
