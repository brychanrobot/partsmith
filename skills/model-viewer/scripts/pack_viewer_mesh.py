#!/usr/bin/env python3
"""Pack any STL/3MF/OBJ into a self-contained high-res inline WebGL HTML viewer.

Uses per-body auto-fitted uint16 vertex quantization, vertex welding, spatial vertex sorting,
delta-encoded int32 face indices, gzip -9, and base64 embedding.
"""
import argparse
import base64
import gzip
import json
import os
import struct
import numpy as np
import trimesh

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_TEMPLATE = os.path.normpath(os.path.join(SCRIPT_DIR, "..", "assets", "viewer_template.html"))
DEFAULT_COLORS = ["#60a5fa", "#34d399", "#fb923c", "#a78bfa", "#f472b6", "#facc15", "#38bdf8", "#94a3b8"]


def load_parts(path, min_faces=10, max_bodies=8):
    loaded = trimesh.load(path)
    if isinstance(loaded, trimesh.Scene):
        parts = []
        for g in loaded.geometry.values():
            parts.extend(g.split(only_watertight=False))
    else:
        parts = loaded.split(only_watertight=False)
    parts = [p for p in parts if len(p.faces) >= min_faces]
    parts.sort(key=lambda m: len(m.faces), reverse=True)
    return parts[:max_bodies]


def pack_body(mesh):
    mesh.merge_vertices(merge_tex=True, merge_norm=True)
    verts = mesh.vertices.astype(np.float32)
    faces = mesh.faces.astype(np.int64)

    bmin = verts.min(axis=0)
    bmax = verts.max(axis=0)
    span = np.maximum(bmax - bmin, 1e-6)
    bscale = span / 65535.0

    q = np.clip(np.round((verts - bmin) / bscale), 0, 65535).astype(np.uint16)

    # Spatially sort vertices along Morton-like bucketed coordinates for tighter delta+gzip!
    key = (
        (q[:, 2].astype(np.uint64) >> 10) << 12 |
        (q[:, 1].astype(np.uint64) >> 10) << 6 |
        (q[:, 0].astype(np.uint64) >> 10)
    )
    order = np.argsort(key, kind="mergesort")
    inv = np.empty_like(order)
    inv[order] = np.arange(len(order))

    q_sorted = q[order]
    f_remapped = inv[faces].astype(np.int32).reshape(-1)
    # Sort triangles slightly by first vertex to keep index deltas tiny
    f_tri = f_remapped.reshape(-1, 3)
    tri_order = np.argsort(f_tri[:, 0], kind="mergesort")
    f_flat = f_tri[tri_order].reshape(-1)

    df = np.empty_like(f_flat)
    df[0] = f_flat[0]
    df[1:] = f_flat[1:] - f_flat[:-1]

    meta = {
        "bmin": [round(float(v), 5) for v in bmin],
        "bscale": [float(v) for v in bscale],
    }
    return q_sorted.tobytes(), df.tobytes(), len(verts), len(faces), meta


def main():
    ap = argparse.ArgumentParser(description="Build a self-contained inline WebGL 3D viewer HTML.")
    ap.add_argument("--input", required=True, help="Input .stl, .obj, or .3mf file")
    ap.add_argument("--out-html", required=True, help="Output HTML file path")
    ap.add_argument("--template", default=DEFAULT_TEMPLATE, help="HTML template path")
    ap.add_argument("--title", default="CAD Model", help="Viewer page title")
    ap.add_argument("--colors", default="", help="Comma-separated hex colors per body")
    ap.add_argument("--spin-axis", default="", help="Optional X,Y spin axis (parallel to Z) for 2nd body")
    ap.add_argument("--crease-deg", type=float, default=32.0, help="Crease angle for smooth CAD normals (deg)")
    ap.add_argument("--overhang-angle", type=float, default=45.0, help="Overhang heatmap threshold (deg)")
    ap.add_argument("--max-bodies", type=int, default=8, help="Max bodies to include")
    args = ap.parse_args()

    parts = load_parts(args.input, max_bodies=args.max_bodies)
    if not parts:
        raise SystemExit(f"No valid bodies found in {args.input}")

    colors = [c.strip() for c in args.colors.split(",") if c.strip()] if args.colors else DEFAULT_COLORS
    all_min = np.min([p.bounds[0] for p in parts], axis=0)
    all_max = np.max([p.bounds[1] for p in parts], axis=0)
    center = 0.5 * (all_min + all_max)
    extents = all_max - all_min
    radius = float(0.5 * np.linalg.norm(extents))

    blob = bytearray(struct.pack("<I", len(parts)))
    body_metas = []
    total_tris = 0
    for idx, p in enumerate(parts):
        qb, dfb, nv, nf, bm = pack_body(p)
        blob.extend(struct.pack("<II", nv, nf))
        blob.extend(qb)
        if len(blob) % 4 != 0:
            blob.extend(b"\x00" * (4 - (len(blob) % 4)))
        blob.extend(dfb)
        bm["color"] = colors[idx % len(colors)]
        body_metas.append(bm)
        total_tris += nf
        print(f"  Body {idx}: {nv} verts, {nf} tris, color={bm['color']}")

    gz = gzip.compress(bytes(blob), compresslevel=9)
    b64 = base64.b64encode(gz).decode("ascii")

    spin_axis = None
    if args.spin_axis:
        sx, sy = [float(v) for v in args.spin_axis.split(",")]
        spin_axis = [sx, sy]

    viewer_meta = {
        "bodies": body_metas,
        "center": [round(float(v), 4) for v in center],
        "extents": [round(float(v), 4) for v in extents],
        "radius": round(radius, 4),
        "creaseDeg": args.crease_deg,
        "overhangAngle": args.overhang_angle,
        "spinAxis": spin_axis,
    }

    with open(args.template, "r", encoding="utf-8") as f:
        html = f.read()
    html = html.replace("__TITLE__", args.title)
    html = html.replace("__META_JSON__", json.dumps(viewer_meta))
    html = html.replace("__MESH_B64__", b64)

    os.makedirs(os.path.dirname(os.path.abspath(args.out_html)), exist_ok=True)
    with open(args.out_html, "w", encoding="utf-8") as f:
        f.write(html)

    print(
        f"Total: {total_tris} tris | raw={len(blob)/1024:.1f} KB | "
        f"gzip={len(gz)/1024:.1f} KB | HTML={len(html)/1024:.1f} KB -> {args.out_html}"
    )


if __name__ == "__main__":
    main()
