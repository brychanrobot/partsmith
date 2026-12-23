#!/usr/bin/env python3
"""Generalized 2D-slice XOR volumetric diff + optional radial clearance audit + 4-panel visual diff."""
import argparse
import os
import numpy as np
import trimesh
from PIL import Image, ImageDraw
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt


def load_combined_and_split(path, min_faces=20):
    loaded = trimesh.load(path)
    if isinstance(loaded, trimesh.Scene):
        parts = []
        for g in loaded.geometry.values():
            parts.extend(g.split(only_watertight=False))
        combined = trimesh.util.concatenate(parts)
    else:
        combined = loaded
        parts = loaded.split(only_watertight=False)
    parts = [p for p in parts if len(p.faces) >= min_faces]
    parts.sort(key=lambda m: abs(m.volume) if m.is_watertight else len(m.faces), reverse=True)
    return combined, parts


def rasterize_slice(mesh, z, x0, y0, dx, dy, nx, ny):
    sec = mesh.section(plane_origin=[0, 0, z], plane_normal=[0, 0, 1])
    if sec is None:
        return np.zeros((ny, nx), dtype=bool)
    occ = np.zeros((ny, nx), dtype=bool)
    verts = sec.vertices
    for ent in sec.entities:
        pts = verts[ent.points][:, :2]
        if len(pts) < 3:
            continue
        px = (pts[:, 0] - x0) / dx
        py = (pts[:, 1] - y0) / dy
        img = Image.new("1", (nx, ny), 0)
        ImageDraw.Draw(img).polygon(list(zip(px.tolist(), py.tolist())), fill=1)
        occ ^= np.asarray(img, dtype=bool)
    return occ


def check_radial_clearance(ref_outer, ref_inner, our_outer, our_inner, axis_xy, zs, max_r):
    ax, ay = axis_xy
    print("\n=== RADIAL CLEARANCE CHECK ===")
    print(f"Axis (X, Y) = ({ax:.4f}, {ay:.4f}), max_r = {max_r:.2f} mm")
    print(f"{'z':>7s} | {'ref_in':>8s} {'ref_out':>8s} {'ref_clr':>8s} | {'our_in':>8s} {'our_out':>8s} {'our_clr':>8s} | {'diff':>8s}")
    for z in zs:
        def stats(mesh, want_inner):
            s = mesh.section(plane_origin=[0, 0, z], plane_normal=[0, 0, 1])
            if s is None:
                return np.nan, np.nan
            p = s.vertices[:, :2]
            r = np.hypot(p[:, 0] - ax, p[:, 1] - ay)
            if want_inner:
                sub = r[r < max_r]
                if len(sub) == 0:
                    return np.nan, np.nan
                return float(np.percentile(sub, 5)), float(np.percentile(sub, 95))
            return float(r.mean()), float(r.max())

        ri, _ = stats(ref_inner, False)
        ro, _ = stats(ref_outer, True)
        oi, _ = stats(our_inner, False)
        oo, _ = stats(our_outer, True)
        rc = ro - ri
        oc = oo - oi
        print(f"{z:7.2f} | {ri:8.3f} {ro:8.3f} {rc:8.3f} | {oi:8.3f} {oo:8.3f} {oc:8.3f} | {oc - rc:+8.3f}")


def main():
    ap = argparse.ArgumentParser(description="Volumetric diff between reference and rebuilt 3D meshes.")
    ap.add_argument("--ref", required=True, help="Reference mesh (.stl, .3mf, .obj)")
    ap.add_argument("--our", required=True, help="Rebuilt mesh (.stl, .3mf, .obj)")
    ap.add_argument("--pitch-xy", type=float, default=0.45, help="Voxel pitch in X/Y (mm)")
    ap.add_argument("--pitch-z", type=float, default=0.90, help="Slice spacing in Z (mm)")
    ap.add_argument("--out-png", default="", help="Optional 4-panel visual diff PNG output path")
    ap.add_argument("--region", action="append", default=[], help="Optional axial region name:zmin,zmax (repeatable)")
    ap.add_argument("--clearance-axis", default="", help="Optional X,Y shaft axis for radial clearance check")
    ap.add_argument("--clearance-z", default="", help="Comma-separated Z slice positions for clearance check")
    ap.add_argument("--clearance-max-r", type=float, default=5.0, help="Max radius for inner-bore sampling (mm)")
    ap.add_argument("--pad", type=float, default=1.0, help="Bounding-box padding (mm)")
    args = ap.parse_args()

    ref_all, ref_parts = load_combined_and_split(args.ref)
    our_all, our_parts = load_combined_and_split(args.our)
    print(f"Reference: {len(ref_parts)} bodies, bbox={np.round(ref_all.bounds, 2).tolist()}")
    print(f"Rebuilt:   {len(our_parts)} bodies, bbox={np.round(our_all.bounds, 2).tolist()}")

    bmin = np.minimum(ref_all.bounds[0], our_all.bounds[0]) - args.pad
    bmax = np.maximum(ref_all.bounds[1], our_all.bounds[1]) + args.pad
    x0, y0, z0 = float(bmin[0]), float(bmin[1]), float(bmin[2])
    x1, y1, z1 = float(bmax[0]), float(bmax[1]), float(bmax[2])
    dx = dy = args.pitch_xy
    dz = args.pitch_z
    nx = int(np.ceil((x1 - x0) / dx))
    ny = int(np.ceil((y1 - y0) / dy))
    zs = np.arange(z0 + 0.5 * dz, z1, dz)
    dv = dx * dy * dz
    print(f"Voxelizing on {nx}x{ny}x{len(zs)} grid (dx=dy={dx}, dz={dz} mm)...")

    regions = []
    for spec in args.region:
        name, span = spec.split(":", 1)
        za, zb = [float(v) for v in span.split(",")]
        regions.append((name, za, zb))
    reg_stats = {name: [0, 0, 0, 0] for name, _, _ in regions}
    tot = [0, 0, 0, 0]

    yz_miss = np.zeros((ny, len(zs)), dtype=np.float32)
    yz_extra = np.zeros((ny, len(zs)), dtype=np.float32)
    zx_miss = np.zeros((nx, len(zs)), dtype=np.float32)
    zx_extra = np.zeros((nx, len(zs)), dtype=np.float32)

    mid_ix = int(np.clip(round(((x0 + x1) * 0.5 - x0) / dx), 0, nx - 1))
    axis_y = float(args.clearance_axis.split(",")[1]) if args.clearance_axis else (y0 + y1) * 0.5
    mid_iy = int(np.clip(round((axis_y - y0) / dy), 0, ny - 1))
    sl_ref_yz = np.zeros((ny, len(zs)), dtype=np.int8)
    sl_our_yz = np.zeros((ny, len(zs)), dtype=np.int8)
    sl_ref_zx = np.zeros((nx, len(zs)), dtype=np.int8)
    sl_our_zx = np.zeros((nx, len(zs)), dtype=np.int8)

    for k, z in enumerate(zs):
        r = rasterize_slice(ref_all, z, x0, y0, dx, dy, nx, ny)
        o = rasterize_slice(our_all, z, x0, y0, dx, dy, nx, ny)
        rs = int(r.sum())
        os_ = int(o.sum())
        inter = int((r & o).sum())
        union = int((r | o).sum())
        tot[0] += rs
        tot[1] += os_
        tot[2] += inter
        tot[3] += union
        for name, za, zb in regions:
            if za <= z < zb:
                reg_stats[name][0] += rs
                reg_stats[name][1] += os_
                reg_stats[name][2] += inter
                reg_stats[name][3] += union
        miss = r & (~o)
        extra = o & (~r)
        yz_miss[:, k] = miss.sum(axis=1) * dx
        yz_extra[:, k] = extra.sum(axis=1) * dx
        zx_miss[:, k] = miss.sum(axis=0) * dx
        zx_extra[:, k] = extra.sum(axis=0) * dx
        sl_ref_yz[:, k] = r[:, mid_ix].astype(np.int8)
        sl_our_yz[:, k] = o[:, mid_ix].astype(np.int8)
        sl_ref_zx[:, k] = r[mid_iy, :].astype(np.int8)
        sl_our_zx[:, k] = o[mid_iy, :].astype(np.int8)

    def show_row(label, s):
        vr, vo, vi, vu = [c * dv for c in s]
        iou = 100.0 * vi / vu if vu > 0 else 0.0
        miss_v = vr - vi
        extra_v = vo - vi
        sym_pct = 100.0 * (miss_v + extra_v) / vr if vr > 0 else 0.0
        print(f"  {label:28s}: ref={vr:9.1f}  our={vo:9.1f}  IoU={iou:6.2f}%  miss={miss_v:8.1f}  extra={extra_v:8.1f}  sym/ref={sym_pct:5.2f}%")

    print("\n=== VOLUMETRIC DIFF SUMMARY (mm^3) ===")
    show_row("TOTAL (combined)", tot)
    for name, _, _ in regions:
        show_row(name, reg_stats[name])

    if args.clearance_axis and args.clearance_z and len(ref_parts) >= 2 and len(our_parts) >= 2:
        ax, ay = [float(v) for v in args.clearance_axis.split(",")]
        czs = [float(v) for v in args.clearance_z.split(",")]
        check_radial_clearance(ref_parts[0], ref_parts[1], our_parts[0], our_parts[1], (ax, ay), czs, args.clearance_max_r)

    if args.out_png:
        fig, axes = plt.subplots(2, 2, figsize=(16, 10))
        extent_yz = [z0, z1, y0, y1]
        extent_zx = [z0, z1, x0, x1]

        def make_rgb(sr, so):
            rgb = np.ones((sr.shape[0], sr.shape[1], 3), dtype=np.float32) * 0.96
            rgb[(sr == 1) & (so == 1)] = [0.55, 0.72, 0.55]
            rgb[(sr == 1) & (so == 0)] = [0.90, 0.18, 0.18]
            rgb[(sr == 0) & (so == 1)] = [0.15, 0.35, 0.92]
            return rgb

        axes[0, 0].imshow(make_rgb(sl_ref_yz, sl_our_yz), origin="lower", extent=extent_yz, aspect="equal")
        axes[0, 0].set_title("Centerline YZ Diff (Green=match, Red=missing, Blue=extra)")
        axes[0, 0].grid(True, alpha=0.25)

        axes[0, 1].imshow(make_rgb(sl_ref_zx, sl_our_zx), origin="lower", extent=extent_zx, aspect="equal")
        axes[0, 1].set_title(f"Horizontal XZ Diff at Y={axis_y:.2f}")
        axes[0, 1].grid(True, alpha=0.25)

        diff_yz = yz_extra - yz_miss
        vmax = max(1.0, float(np.percentile(np.abs(diff_yz), 99.5)))
        im = axes[1, 0].imshow(diff_yz, origin="lower", extent=extent_yz, aspect="equal", cmap="bwr_r", vmin=-vmax, vmax=vmax)
        axes[1, 0].set_title("Integrated YZ Error (mm): Red=Missing, Blue=Extra")
        fig.colorbar(im, ax=axes[1, 0], fraction=0.025)
        axes[1, 0].grid(True, alpha=0.25)

        diff_zx = zx_extra - zx_miss
        im2 = axes[1, 1].imshow(diff_zx, origin="lower", extent=extent_zx, aspect="equal", cmap="bwr_r", vmin=-vmax, vmax=vmax)
        axes[1, 1].set_title("Integrated XZ Error (mm): Red=Missing, Blue=Extra")
        fig.colorbar(im2, ax=axes[1, 1], fraction=0.025)
        axes[1, 1].grid(True, alpha=0.25)

        fig.tight_layout()
        os.makedirs(os.path.dirname(os.path.abspath(args.out_png)), exist_ok=True)
        fig.savefig(args.out_png, dpi=160)
        print(f"\nSaved visual diff: {args.out_png}")


if __name__ == "__main__":
    main()
