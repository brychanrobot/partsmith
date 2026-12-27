# `batch` JSON Spec Reference

Declarative input schema for `scripts/cv_measure.py batch --spec spec.json [--out-json out.json]`.

- Relative `image` and overlay `out` paths inside `spec.json` resolve relative to the **spec file's directory**.
- `--out-json` resolves relative to the **current working directory**.
- Sections execute in order: `ellipses` -> `lines` -> `pitches` -> `measurements` -> `overlays`. Earlier entries in `ellipses` can be referenced by later ones via `init_ref` or `exclude_ellipses`.

## Minimal Example

```json
{
  "image": "ref1.png",
  "bg": [240, 240, 240],
  "ellipses": {
    "hubcap": {
      "init": [318, 1560, 322, 212, -90],
      "channel": "gray",
      "blur": 1.0,
      "mode": "dark_valley",
      "search_half": 20,
      "refine_half": 6,
      "min_prom": 12,
      "thresh": 2.0,
      "refine_thresh": 1.0,
      "passes": 4,
      "diam_mm": 177.4
    },
    "green_rim": {
      "init_ref": "hubcap",
      "init_offset": [50, -2],
      "init_scale": 1.28,
      "channel": "green-diff",
      "blur": 1.2,
      "mode": "bright_peak",
      "keep_box": [280, 1140, 1147, 2000],
      "exclude_ellipses": [{ "ref": "hubcap", "scale": 1.18 }],
      "diam_mm": 234.6
    }
  },
  "lines": {
    "bar_top": {
      "p1": [568, 1072],
      "p2": [805, 1065],
      "mode": "dark_valley",
      "search_half": 6,
      "thresh": 0.7
    },
    "bar_bot": {
      "p1": [560, 1102],
      "p2": [805, 1094],
      "mode": "dark_valley",
      "search_half": 6,
      "thresh": 0.7
    }
  },
  "pitches": {
    "ribs": {
      "p1": [430, 965],
      "p2": [485, 925],
      "half_width": 4.0,
      "n_strips": 11,
      "mode": "bright_peak",
      "detrend_sigma": 6.0,
      "min_dist": 3.0,
      "min_prom": 1.5,
      "ellipse": "hubcap",
      "diam_mm": 177.4
    }
  },
  "measurements": {
    "hubcap_scale": { "type": "scale", "ellipse": "hubcap", "diam_mm": 177.4 },
    "bar_height": {
      "type": "line_span",
      "line1": "bar_top",
      "line2": "bar_bot",
      "eval_point": [680, 1085],
      "dir": { "ellipse": "hubcap", "conj_of": { "line": "bar_top" } },
      "ellipse": "hubcap",
      "diam_mm": 177.4
    },
    "ortho_check": {
      "type": "axis_angle",
      "ellipse": "hubcap",
      "v1": { "line": "bar_top" },
      "v2": { "line": "bar_bot" }
    }
  },
  "overlays": [
    {
      "out": "verify_wheel.png",
      "crop": [50, 1120, 910, 1995],
      "zoom": 1,
      "ellipses": ["hubcap", "green_rim"],
      "lines": [],
      "pitches": [],
      "colors": { "hubcap": [0, 230, 0] },
      "show_inliers": true,
      "show_outliers": true
    }
  ]
}
```

## Key Reference

- **`ellipses.<name>`**: Requires one of `init` (`[cx, cy, a, b, theta_deg]`), `init_ref` (with optional `init_offset` `[dx, dy]`, `init_scale`), or `points` (`>= 5` `[x, y]` pairs). Optional: `image`, `bg`, `channel`, `blur`, `mode`, `n_angles`, `search_half`, `refine_half`, `min_prom`, `thresh`, `refine_thresh`, `passes`, `ransac_iters`, `max_axis`, `seed`, `keep_box`, `exclude_boxes`, `exclude_angles`, `exclude_ellipses` (`{"ref", "scale"}` or `[cx, cy, a, b, theta_deg, scale]`), `diam_mm`.
- **`lines.<name>`**: Requires `p1`, `p2`. Optional: `image`, `bg`, `channel`, `blur`, `mode`, `n_samples`, `search_half`, `refine_half`, `min_prom`, `thresh`, `refine_thresh`, `passes`, `ransac_iters`, `seed`.
- **`pitches.<name>`**: Requires `p1`, `p2`. Optional: `image`, `bg`, `channel`, `blur`, `half_width`, `n_strips`, `detrend_sigma`, `mode` (`dark_valley`/`bright_peak`), `min_dist`, `min_prom`, plus either `px_per_mm` or both `ellipse` and `diam_mm`.
- **`measurements.<name>`** (`type`):
  - `scale`: `ellipse`, `diam_mm`
  - `vector_in_plane`: `ellipse`, `diam_mm`, `vec`
  - `line_span`: `line1`, `line2`, `eval_point`, `dir`, plus optional `px_per_mm` or `ellipse`+`diam_mm`
  - `axis_angle`: `ellipse`, `v1`, `v2`
- **Direction & point expressions**:
  - Direction: `[dx, dy]`, `{"line": "<name>"}`, or `{"ellipse": "<name>", "conj_of": <dir>}`
  - Point: `[x, y]`, `{"ellipse_center": "<name>"}`, or `{"intersect": ["<line1>", "<line2>"]}`
- **`overlays[]`**: Requires `out`. Optional: `image`, `bg`, `crop`, `zoom`, `ellipses`, `lines`, `pitches` (omitting a list selects only features belonging to that overlay's `image`; passing an empty list `[]` hides that layer), `colors` (`{feature_name: [r, g, b]}`), `show_inliers`, `show_outliers`.
