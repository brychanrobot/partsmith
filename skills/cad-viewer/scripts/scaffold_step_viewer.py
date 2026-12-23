#!/usr/bin/env python3
"""Scaffold a minimal Vite + online-3d-viewer + Portless direct-.step viewer app."""
import argparse
import json
import os
import shutil


def main():
    ap = argparse.ArgumentParser(description="Scaffold a live direct-.step viewer app using Portless.")
    ap.add_argument("--step", required=True, help="Path to .step/.stp file")
    ap.add_argument("--out-dir", required=True, help="Directory to create viewer app in")
    ap.add_argument("--name", default="cad-step-viewer", help="Single-level Portless hostname prefix")
    ap.add_argument("--color", default="#f2cf1d", help="Default hex color for STEP bodies")
    args = ap.parse_args()

    out = os.path.abspath(args.out_dir)
    os.makedirs(os.path.join(out, "src"), exist_ok=True)
    os.makedirs(os.path.join(out, "public", "models"), exist_ok=True)
    step_name = os.path.basename(args.step)
    shutil.copy2(args.step, os.path.join(out, "public", "models", step_name))

    hc = args.color.lstrip("#")
    r, g, b = int(hc[0:2], 16), int(hc[2:4], 16), int(hc[4:6], 16)

    pkg = {
        "name": args.name,
        "private": True,
        "type": "module",
        "scripts": {
            "dev": f"portless {args.name} vite dev --host 127.0.0.1",
            "dev:app": "vite dev --host 127.0.0.1",
            "build": "vite build",
        },
        "dependencies": {"online-3d-viewer": "^0.17.0"},
        "devDependencies": {"vite": "^6.0.0"},
    }
    with open(os.path.join(out, "package.json"), "w", encoding="utf-8") as f:
        json.dump(pkg, f, indent=2)

    with open(os.path.join(out, "vite.config.js"), "w", encoding="utf-8") as f:
        f.write(
            "import { defineConfig } from 'vite';\n"
            "export default defineConfig({\n"
            "  base: './',\n"
            "  optimizeDeps: { exclude: ['online-3d-viewer', 'occt-import-js'] },\n"
            "  build: { target: 'esnext' },\n"
            "  server: { allowedHosts: true },\n"
            "});\n"
        )

    with open(os.path.join(out, "index.html"), "w", encoding="utf-8") as f:
        f.write(f"""<!doctype html>
<html lang="en">
  <head>
    <meta charset="UTF-8" />
    <meta name="viewport" content="width=device-width, initial-scale=1.0" />
    <title>{step_name} — STEP Viewer</title>
    <style>
      html, body, #viewer {{ margin: 0; padding: 0; width: 100%; height: 100%; overflow: hidden; background: #1c1e24; color: #f0f2f5; font-family: system-ui, sans-serif; }}
      .hud {{ position: fixed; top: 14px; left: 14px; z-index: 10; background: rgba(24,26,32,.85); border: 1px solid rgba(255,255,255,.12); border-radius: 10px; padding: 10px 14px; font-size: 13px; }}
      .hud h1 {{ margin: 0 0 6px; font-size: 14px; color: {args.color}; }}
      .hud button {{ background: rgba(255,255,255,.08); color: #f0f2f5; border: 1px solid rgba(255,255,255,.16); border-radius: 6px; padding: 4px 9px; font-size: 12px; cursor: pointer; margin-right: 4px; }}
      #status {{ position: fixed; bottom: 14px; left: 14px; z-index: 10; background: rgba(24,26,32,.85); border: 1px solid rgba(255,255,255,.12); border-radius: 8px; padding: 6px 12px; font-size: 12px; color: #b4bcc8; }}
    </style>
  </head>
  <body>
    <div class="hud">
      <h1>{step_name}</h1>
      <button id="btn-edges">Toggle Edges</button>
    </div>
    <div id="status">Loading {step_name}…</div>
    <div id="viewer"></div>
    <script type="module" src="/src/main.js"></script>
  </body>
</html>
""")

    with open(os.path.join(out, "src", "main.js"), "w", encoding="utf-8") as f:
        f.write(f"""import * as OV from 'online-3d-viewer';
const statusEl = document.getElementById('status');
let showEdges = true;
const edgeColor = new OV.RGBColor(35, 35, 40);
const viewer = new OV.EmbeddedViewer(document.getElementById('viewer'), {{
  backgroundColor: new OV.RGBAColor(28, 30, 36, 255),
  defaultColor: new OV.RGBColor({r}, {g}, {b}),
  edgeSettings: new OV.EdgeSettings(showEdges, edgeColor, 22),
  onModelLoaded: () => {{ statusEl.textContent = 'Loaded {step_name} · Drag to orbit, right-drag to pan, scroll to zoom'; }},
  onModelLoadFailed: () => {{ statusEl.textContent = 'Failed to load {step_name}'; }},
}});
viewer.LoadModelFromUrlList(['./models/{step_name}']);
document.getElementById('btn-edges').addEventListener('click', () => {{
  showEdges = !showEdges;
  viewer.GetViewer().SetEdgeSettings(new OV.EdgeSettings(showEdges, edgeColor, 22));
}});
""")
    print(f"Scaffolded STEP viewer at {out}")
    print(f"Run: cd {out} && pnpm install && pnpm run dev")


if __name__ == "__main__":
    main()
