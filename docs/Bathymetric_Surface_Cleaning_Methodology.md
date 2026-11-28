# Bathymetric Surface Cleaning & Spatial Outlier Detection (Bathymetrix-AI)

## 1. Overview
The retained methodology describes an independent module (not registered as a standalone processing tool in v8.2) for morphology-aware spatial filtering, robust outlier detection, selective reconstruction, and multi-method consensus cleaning for regularly gridded bathymetric rasters—particularly Satellite-Derived Bathymetry (SDB), Multibeam Echosounder (MBES) DTMs, and interpolated bathymetric surfaces. While inspired by established hydrographic spatial-cleaning principles (such as local consistency, robust surface fitting, and multi-method voting), all algorithms are independently formulated and vectorized for gridded rasters without proprietary dependencies.

## 2. Mathematical Formulations (F01–F11)
For a target raster cell $i$ with value $Z_i$ and surrounding valid neighbourhood $N_i$ (excluding $i$ itself unless noted):

- **F01 — Slope-Based Filter:** Uses Horn's $3\times 3$ gradient estimator ($p = \partial z/\partial x$, $q = \partial z/\partial y$, $\text{Slope} = \arctan\sqrt{p^2+q^2}\cdot 180/\pi$) or the optional maximum centre-to-neighbour slope $\theta_{i,\max} = \max_j \arctan(|Z_i - Z_j|/d_{ij})\cdot 180/\pi$. Flags cells when $\text{Slope} > \theta_{\max}$ (default $35^\circ$).
- **F02 — Local Mean Deviation:** Flags $|Z_i - \mu_i| > T$ (default $T = 1.0\text{ m}$), with optional Gaussian or IDW distance weighting.
- **F03 — Local Median Deviation:** Computes $M_i = \text{median}(Z_j)$ and flags $|Z_i - M_i| > T$, preserving all accepted cells unmodified.
- **F04 — Local Z-Score:** Flags when $ZS_i = |Z_i - \mu_i|/\max(\sigma_i, \varepsilon) > k$ (default $3.0$) **and** $|Z_i - \mu_i| > T_{\min}$ (default $0.5\text{ m}$).
- **F05 — Local Median Absolute Deviation (MAD):** $\sigma_{\text{robust},i} = 1.4826\cdot \text{MAD}_i$, $MZS_i = 0.67448975\cdot |Z_i - M_i|/\max(\text{MAD}_i,\varepsilon)$, adaptive threshold $T_i = \max(T_{\min}, k\cdot \sigma_{\text{robust},i})$ (default $k=3.5$, $T_{\min}=0.5\text{ m}$).
- **F06 — Local Plane Fitting (OLS):** Fits $\hat{Z}(X,Y) = aX + bY + c$ in centred metric coordinates $(X_j, Y_j) = (x_j-x_i, y_j-y_i)$, evaluating vertical residual $|Z_i - c|$ or perpendicular distance $|Z_i - c|/\sqrt{a^2+b^2+1}$. Preserves uniform sloping seabeds.
- **F07 — Robust Local Plane Fitting (Huber IRLS):** Minimizes Huber loss ($\delta = 1.345$, max 20 iterations, tolerance $10^{-5}$) via Iteratively Reweighted Least Squares with robust scale $s = \max(1.4826\cdot \text{median}(|e_j - \text{median}(e_j)|), \varepsilon)$.
- **F08 — Robust Local Surface Residual & Adaptive MAD (Recommended):** Combines Huber plane fitting (F07) with MAD dispersion of neighbour residuals $e_j = Z_j - \hat{Z}_j$, flagging $|(Z_i - \hat{Z}_i) - M_e| > \max(T_{\min}, k\cdot 1.4826\cdot \text{MAD}_e[, \alpha + \beta|Z_i|])$.
- **F09 — Multi-Scale Detection:** Evaluates a base detector across $3\times 3$, $5\times 5$, and $7\times 7$ windows simultaneously on the original raster and combines via `any`, `majority`, `all`, or custom agreement $\tau$.
- **F10 — Multi-Method Consensus:** Runs selected detectors independently on the original raster and combines via `OR`, `Majority`, `AND`, or `Weighted` voting ($\tau = 0.60$).
- **F11 — Conventional Median Smoothing:** Replaces all valid cells with the local median (including centre cell; default $3\times 3$) strictly as a smoothing baseline.

## 3. MBES 4-Zone Morphology Benchmark & Independent Validation
When an MBES reference layer is provided, the module:
1. Evaluates **Scenario A** (original raster), **Scenario B** (each filtered raster), and **Scenario C** (common valid locations across all rasters), plus depth-band tables and RMSE-vs-coverage trade-off plots.
2. Stratifies the MBES surface into **4 morphological zones** ($2\times 2$ median split of Horn Slope $\times$ $3\times 3$ TRI texture), plants synthetic outliers in each zone, and quantifies **Precision, Recall, F1-Score, and FPR** to identify the optimal filter per seabed setting.

## 4. Assumptions, Limitations, and References
- Steep natural features (rock outcrops, reefs, dredged channel walls) can exceed local statistical or slope thresholds; optional **Protection Polygons** and **Directional (Spikes/Pits)** modes help preserve legitimate structures.
- Spatial filtering alone does **not** constitute compliance with IHO S-44 survey accuracy standards; independent hydrographic verification is always required.
- **Key References:** IHO Publication B-13 (*Satellite-Derived Bathymetry Best Practice Guide*, 2024); Horn, B.K.P. (1981) *Hill shading and the reflectance map*, Proc. IEEE 69(1); Huber, P.J. (1964) *Robust Estimation of a Location Parameter*, Ann. Math. Stat. 35(1); Rousseeuw, P.J. & Croux, C. (1993) *Alternatives to the Median Absolute Deviation*, JASA 88(424).
