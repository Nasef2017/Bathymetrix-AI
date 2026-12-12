# Third-Party Notices

This distribution of **Bathymetrix-AI** bundles or depends on the following
open-source components, with applicable notices retained:

## 1. Bundled Studio Frontend Assets (`qgis_interface/studio/resources/`)

| Component | Version | License | Notice File |
|---|---|---|---|
| MapLibre GL JS | 5.6.0 | BSD-3-Clause | [BSD-3-Clause-MapLibre.txt](LICENSES/BSD-3-Clause-MapLibre.txt) |
| Mapbox GL RTL Text | 0.3.0 | BSD-3-Clause (with IBM ICU notices) | [BSD-3-Clause-RTL.md](LICENSES/BSD-3-Clause-RTL.md) |
| OpenFreeMap / OpenStreetMap Vector Tiles | Live service | ODbL / OpenFreeMap terms | Attribution rendered live on basemap |
| Natural Earth Shaded Relief (`ne2_shaded`) | Live layer | Public Domain / OpenFreeMap | Attribution rendered live on basemap |

## 2. Historical & Internal Codebase Notices

- **Bathymetrix-AI (<= v8.2)**: Copyright (C) Mohamed Aly Nasef — historically
  published under `Apache-2.0` (copy preserved at
  [Apache-2.0.txt](LICENSES/Apache-2.0.txt)).
- **Integrated Studio Workflow**: Copyright (C) Mohamed Aly Nasef — integrated
  into Bathymetrix-AI v9.0+ under `GPL-3.0-or-later`.

## 3. External Host Runtime & Scientific Ecosystem

When executed inside QGIS using its bundled Python, Bathymetrix-AI interacts with the
installed host ecosystem:
- **QGIS / PyQGIS** (`GPL-2.0-or-later`)
- **Qt5 or Qt6 / corresponding PyQt / optional WebEngine** (`GPL-3.0` / LGPL-3.0)
- **GDAL / PROJ / GEOS** (MIT / X-MIT / LGPL-2.1)
- **NumPy, SciPy, Pandas, Scikit-Learn, Rasterio, GeoPandas, Shapely, PyProj, Matplotlib, Joblib** (BSD-3-Clause / PSF-compatible)
- **XGBoost, LightGBM, CatBoost, Optuna, SlideRule** (Apache-2.0 / MIT / BSD-3-Clause)
- **NASA GSFC GOT4.10c Ocean Tide Model** (Publicly distributed by NASA Goddard Space Flight Center)
