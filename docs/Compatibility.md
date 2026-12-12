# Installation and compatibility

Target: QGIS 4.x (minimum 4.0) using its supplied Python and Qt6 bindings. QGIS 3.x is not targeted by this release. The plugin runs inside the supplied QGIS environment without a separate application installation or Python upgrade.

## Dependencies

Open **Plugins > Bathymetrix-AI > Check libraries** (also available inside Studio). Startup checks detect missing packages and version metadata; the full report checks imports and available API/binary smoke tests. Tools also check their required dependencies before execution. Missing optional model packages may limit available models.

Do not install or upgrade QGIS, GDAL, NumPy, Qt or Python using pip. Use the matching QGIS/OSGeo4W installer to repair core components. For missing third-party libraries, review the generated command, use compatible wheels and check conflicts with `python -m pip check` in the matching QGIS shell. Restart QGIS and recheck. A package requiring a newer Python must not trigger an interpreter upgrade; use a compatible package release or leave that feature unavailable.

## Clean-install acceptance test (still required)

1. Install the standard QGIS 4 Windows package and use a new QGIS profile.
2. Install the plugin ZIP, confirm the Studio action and all 15 public Processing tools register without error.
3. Open Check libraries, note QGIS/Python/Qt versions and install only missing compatible packages. Restart, recheck and run `pip check`.
4. Open and close Studio; check map, languages, storage and restored QGIS layout.
5. Run a small local single-scene workflow, independent validation and one multi-scene workflow; check Pause/Resume/Cancel at safe checkpoints in Studio and Toolbox.
6. Test GitHub connection and an ATL24 request only if live services and credentials are available; test imagery and water clarity separately.
7. Check exported depth maps, reports and file paths. Repeat in an offline session for local-data processing.

## Verification status

This cleaned archive was checked statically in a non-QGIS environment, including Python 3.12 syntax, provider registration source, dependency diagnostics and archive layout. Neither a QGIS 4 runtime nor a clean Windows installation was available here. Runtime compatibility, live services, numerical equivalence and full workflows are not certified by these checks.


## First-time Windows installation

Close QGIS. Open the OSGeo4W Shell associated with the installed QGIS 4 version. Confirm that `python --version` identifies its bundled interpreter. The README provides this copyable command for the additional scientific libraries, including optional models and reporting packages:

```bash
python -m pip install "defusedxml>=0.7.1" pandas scipy rasterio matplotlib "scikit-learn>=1.5.0" joblib "shapely>=2.0" pyproj "sliderule>=5.4.3" pyarrow geopandas netCDF4 xgboost lightgbm catboost optuna scikit-optimize seaborn openpyxl requests urllib3 affine fiona
```

Prefer installing only missing compatible libraries identified by the dependency report. The full command can cause dependency resolution changes; do not use `--upgrade` or replace the QGIS-managed Python, Qt, NumPy or GDAL. Run `python -m pip check`, restart QGIS and use **Check libraries** again. If a package cannot be installed compatibly, leave its optional feature unavailable until a compatible version is available.

Security-hardening validation was performed with standalone Python 3.12.1. QGIS 4 GUI installation, bundled worker DLL/PROJ integration and real datasets were not available for execution. See [Security audit](Security_Audit.md) for the exact checks; numerical workflow certification still requires a real QGIS 4 run.

### Approved output-layout revision — 12 December 2026

This revision was tested using QGIS 4.0.2, Python 3.12.13 and Qt6 in disposable offscreen sessions. New and legacy Studio projects were reopened, all four worker routes ran, and two-month scientific outputs were compared with the previous ZIP. See [Layout change report](Layout_Change_Report.md) for exact results and remaining interactive/live-service tests. Earlier statements about unavailable QGIS refer to the initial documentation/security audit.
