# 3D Photogrammetry & Un-Foreshortening Math Reference

Exact geometric formulas used by `scripts/cv_measure.py` to convert sub-pixel 2D ellipse and line fits into foreshortening-free 3D dimensions.

## 1. Local Orthographic Circle Scale Calibration

Under local orthographic (weak-perspective) projection, a true 3D circle of diameter $D_{\text{true}}$ always projects to an ellipse `(cx, cy, a, b, theta)` whose **major axis is un-foreshortened** regardless of 3D yaw, pitch, or roll:

$$
2a = s \cdot D_{\text{true}} \quad \Longrightarrow \quad s = \frac{2a}{D_{\text{true}}}\;[\text{px/mm}]
$$

The plane tilt angle $\alpha$ between the circle's normal and the camera optical axis satisfies:

$$
\cos\alpha = \frac{b}{a} \quad \Longrightarrow \quad \alpha = \arccos\!\left(\frac{b}{a}\right)
$$

**Cross-check rule:** Fit at least two concentric or known reference features (e.g., an inner hubcap rim and an outer painted trim stripe). Divergences of `1–3%` typically reveal slight perspective foreshortening between depth planes (`1 + Δz / d_cam`); note that factor explicitly when transferring scale to an adjacent component (e.g., a wheel center vs. a closer/farther bracket).

## 2. Affine-Invariant Planar Face Measurements

On a flat face carrying both a fitted circle ellipse `(a, b, θ)` (with orthonormal axes $\mathbf{u}_{\text{maj}} = (\cos\theta, \sin\theta)$, $\mathbf{u}_{\text{min}} = (-\sin\theta, \cos\theta)$) and a fitted straight edge along unit direction $\mathbf{u}$:

### Ellipse radius along any image direction $\mathbf{u}$

$$
r_{\text{ell}}(\mathbf{u}) = \frac{1}{\sqrt{\left(\frac{\mathbf{u}\cdot\mathbf{u}_{\text{maj}}}{a}\right)^2 + \left(\frac{\mathbf{u}\cdot\mathbf{u}_{\text{min}}}{b}\right)^2}}
$$

The directional scale along $\mathbf{u}$ is $s(\mathbf{u}) = 2\,r_{\text{ell}}(\mathbf{u}) / D_{\text{circ}}$.

### Exact conjugate direction (3D perpendicular in the face plane)

Map $\mathbf{u}$ into the circle's unit-circle coordinates, rotate $90^\circ$, and map back:

$$
\mathbf{w} = \left(\frac{\mathbf{u}\cdot\mathbf{u}_{\text{maj}}}{a},\; \frac{\mathbf{u}\cdot\mathbf{u}_{\text{min}}}{b}\right), \quad
\mathbf{w}_\perp = (-w_{\min},\; w_{\text{maj}}), \quad
\mathbf{u}_\perp = \frac{w_{\perp,0}\,a\,\mathbf{u}_{\text{maj}} + w_{\perp,1}\,b\,\mathbf{u}_{\text{min}}}{\|\cdot\|}
$$

For two parallel face edges `L1`, `L2` intersected by a ray along $\mathbf{u}_\perp$ (yielding points $\mathbf{p}_A, \mathbf{p}_B$ and pixel span $L_{\text{px}}$), the true height is:

$$
H_{\text{mm}} = D_{\text{circ}}\,\frac{L_{\text{px}}}{2\,r_{\text{ell}}(\mathbf{u}_\perp)}
$$

This cancels camera yaw, pitch, and roll identically without knowing camera intrinsics or pose. Cross-check $\mathbf{u}_\perp$ against any visible perpendicular end edge (`angle_3d_deg ≈ 90°`).

## 3. Parallel-Plane Un-Foreshortening

Any displacement vector $\mathbf{v} = (\Delta x, \Delta y)$ lying in a plane **parallel** to a calibrated circle `(a, b, θ, D_mm)` maps back to exact 3D millimeters via:

$$
L_{\text{mm}}(\mathbf{v}) = \frac{D_{\text{mm}}}{2}\,\sqrt{\left(\frac{\mathbf{v}\cdot\mathbf{u}_{\text{maj}}}{a}\right)^2 + \left(\frac{\mathbf{v}\cdot\mathbf{u}_{\text{min}}}{b}\right)^2}
$$

**Sanity gate:** Check the in-plane 3D angle between two nominally orthogonal part axes $\mathbf{v}_1, \mathbf{v}_2$ using their unit-circle images $\mathbf{w}_1, \mathbf{w}_2$:

$$
\theta_{3\text{D}} = \arccos\!\left(\frac{\mathbf{w}_1\cdot\mathbf{w}_2}{\|\mathbf{w}_1\|\,\|\mathbf{w}_2\|}\right) \approx 90^\circ
$$

**Pitfall:** Never infer an un-foreshortened orthogonal axis solely from a slightly noisy line tilt angle—near steep foreshortening, a `±2°` tilt error creates `> 30%` length error. Always snap a visible edge along the target axis directly when possible.

## 4. Periodic Feature Pitch (Ribs, Grooves, Treads)

1. Sample `n_strips` parallel scanlines shifted across `[-half_width, +half_width]` perpendicular to the scan direction `p1 -> p2` (i.e., along the ribs), sampling each scanline at `0.25 px` spacing (bilinear `order=1`).
2. Average across strips to suppress surface weathering, grain, and JPEG noise.
3. Subtract a wide 1D Gaussian blur (`detrend_sigma`, typically `1.5–3×` expected pitch) to remove uneven lighting gradients.
4. Detect extrema with `scipy.signal.find_peaks` and refine each peak with 3-point parabolic interpolation:
   $$\delta = \mathrm{clip}\!\left(\frac{y_{k-1} - y_{k+1}}{2(y_{k-1} - 2y_k + y_{k+1})},\; -0.5,\; 0.5\right)$$
5. Convert the median pixel spacing to millimeters using the directional scale $2\,r_{\text{ell}}(\mathbf{t}) / D_{\text{mm}}$ along the scan direction $\mathbf{t}$ (or a verified linear scale if the ribs face the camera head-on). **Alignment requirement:** this equals true perpendicular rib pitch only when `p1 -> p2` is 3D-perpendicular to the rib axis (e.g., along `conjugate_direction(ell, rib_dir)`). Oblique scans overstate pitch by $1 / \cos\phi_{3\text{D}}$, and strip offsets normal to `p1 -> p2` smear across adjacent ribs if the projected ribs are not 2D-perpendicular to `t`.

## 5. Physical Geometry Corrections

Image edges rarely equal idealized CAD nominal planes verbatim:
- **Grazing-angle recess occlusion:** A groove or pocket of depth $d$ viewed at grazing angle $\alpha$ hides roughly $d / \tan\alpha$ of its rear wall or floor. Do not confuse an occluded step edge with a narrower nominal slot.
- **Bevel / chamfer silhouette offset:** Outer painted contours or silhouettes viewed obliquely shift inward relative to sharp bounding planes by the chamfer/fillet pullback. Verify against CAD renders matched to the estimated camera angle.
- **Articulated pose & clearances:** For tilted heads, gaiters, or hinged jaws, measure clearance across the full stroke envelope rather than a single resting photograph.
