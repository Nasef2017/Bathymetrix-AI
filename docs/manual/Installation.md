# Installation and dependencies

1. Keep a copy of the existing plugin and project data. In QGIS choose **Plugins → Manage and Install Plugins → Install from ZIP**, and select `Bathymetrix_AI_v9.0_QGIS4_Native_Branding.zip`. Its root folder must be `Bathymetrix_AI`.
2. Enable Bathymetrix-AI. Open the Processing Toolbox and confirm the Bathymetrix-AI provider. Open Studio for the guided interface. A missing provider requires fixing the reported import error before processing.
3. Use the plugin dependency checker. Review the installed version, import status and binary smoke checks. The complete registry is reproduced in [Dependency reference](Dependencies.md). Model-family availability can differ: absence or failure of XGBoost/LightGBM/CatBoost reduces the usable candidate set.
4. Install only missing compatible packages in QGIS's own Python environment. Do not replace its Python, GDAL, Qt or NumPy stack for a documentation update.

For a missing `defusedxml` dependency, locate `python-qgis.bat` in the `bin` folder of your QGIS installation. Replace the illustrative Windows path below with that actual path:

```powershell
& 'C:\Program Files\QGIS 4.0\bin\python-qgis.bat' -m pip install --only-binary=:all: 'defusedxml>=0.7.1'
& 'C:\Program Files\QGIS 4.0\bin\python-qgis.bat' -m pip check
```

The `&` is needed to invoke a quoted executable path in PowerShell. In CMD use the double-quoted batch path directly, without `&`. In an initialized OSGeo4W Shell, `python -m pip ...` uses that shell's Python. Replace the installation path if QGIS is installed elsewhere. Use the dependency checker and `pip check` to confirm the environment after installing a missing dependency.

The dependency registry explicitly constrains scikit-learn `>=1.5.0`, shapely `>=2.0`, sliderule `>=5.4.3`, and defusedxml `>=0.7.1`. A blank required version in the registry means no explicit version constraint, not that every historical/future version is compatible. Use installed binary compatibility checks.

Studio has native Bathymetrix-AI storage; it operates within QGIS using its own workspace and project folders. The default workspace is `~/Documents/Bathymetrix-AI_Studio`; project storage defaults to `10_User_Projects` below it and shared cache to `cache` below the selected project storage. QSettings or `BATHYMETRIX_STUDIO_ROOT` / `BATHYMETRIX_STUDIO_CACHE` can override locations; see [Studio](Studio.md). Avoid deleting project source snapshots or checkpoints while a job is active.

Internet access is needed for remote imagery, NOAA data, OSM/map tiles and SlideRule. SlideRule uses the implemented GitHub authentication flow; the NASA dataset citation page's Earthdata access guidance concerns the dataset's own access options and does not replace plugin authentication. See [existing authentication guide](SlideRule_Authentication_Guide.md). Never disable TLS certificate checks to resolve a download failure.
