#!/usr/bin/env python3
"""Inspect STL, OBJ, PLY, or 3MF files: build transforms, bodies, watertightness, volume, bed contact."""
import argparse
import json
import xml.etree.ElementTree as ET
import zipfile
import numpy as np
import trimesh


def inspect_3mf_transforms(path):
    """Extract build item transform matrices from a .3mf archive."""
    transforms = []
    try:
        with zipfile.ZipFile(path, "r") as zf:
            if "3D/3dmodel.model" not in zf.namelist():
                return transforms
            root = ET.fromstring(zf.read("3D/3dmodel.model"))
            for elem in root.iter():
                if elem.tag.endswith("item"):
                    transforms.append({
                        "objectid": elem.attrib.get("objectid"),
                        "transform": elem.attrib.get("transform", "identity"),
                    })
    except Exception as exc:
        transforms.append({"error": str(exc)})
    return transforms


def load_bodies(path):
    loaded = trimesh.load(path)
    bodies = []
    if isinstance(loaded, trimesh.Scene):
        for g in loaded.geometry.values():
            bodies.extend(g.split(only_watertight=False))
    else:
        bodies = loaded.split(only_watertight=False)
    bodies.sort(key=lambda m: len(m.faces), reverse=True)
    return bodies


def main():
    ap = argparse.ArgumentParser(description="Inspect 3D mesh bodies and 3MF build transforms.")
    ap.add_argument("path", help="Path to .stl, .obj, .ply, or .3mf file")
    ap.add_argument("--min-faces", type=int, default=10, help="Ignore tiny debris bodies below this face count")
    ap.add_argument("--json", action="store_true", help="Emit JSON output")
    args = ap.parse_args()

    transforms = inspect_3mf_transforms(args.path) if args.path.lower().endswith(".3mf") else []
    bodies = [b for b in load_bodies(args.path) if len(b.faces) >= args.min_faces]

    report = {
        "path": args.path,
        "transforms": transforms,
        "body_count": len(bodies),
        "bodies": [],
    }
    for i, b in enumerate(bodies):
        bmin, bmax = b.bounds
        ext = bmax - bmin
        report["bodies"].append({
            "index": i,
            "vertices": int(len(b.vertices)),
            "faces": int(len(b.faces)),
            "watertight": bool(b.is_watertight),
            "volume_mm3": round(float(b.volume), 3) if b.is_watertight else None,
            "bbox_min": [round(float(v), 4) for v in bmin],
            "bbox_max": [round(float(v), 4) for v in bmax],
            "extents": [round(float(v), 4) for v in ext],
        })

    if args.json:
        print(json.dumps(report, indent=2))
        return

    print(f"File: {args.path}")
    if transforms:
        print("3MF build item transforms:")
        for t in transforms:
            print(f"  {t}")
    print(f"Bodies (faces >= {args.min_faces}): {len(bodies)}")
    for b in report["bodies"]:
        vol = f"{b['volume_mm3']:.2f} mm^3" if b["volume_mm3"] is not None else "n/a (open)"
        print(
            f"  [{b['index']}] faces={b['faces']} verts={b['vertices']} watertight={b['watertight']} "
            f"vol={vol} z=[{b['bbox_min'][2]:.4f}, {b['bbox_max'][2]:.4f}] "
            f"extents={b['extents']}"
        )
    if len(bodies) >= 2:
        zmins = [b["bbox_min"][2] for b in report["bodies"]]
        spread = max(zmins) - min(zmins)
        print(f"Bed contact Z_min spread across bodies: {spread:.4f} mm")


if __name__ == "__main__":
    main()
