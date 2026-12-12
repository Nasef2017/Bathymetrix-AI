# Dependency reference

The following table reproduces the full `DEPENDENCY_SPECS` registry. Additional host-provided and optional runtime components are listed below. Category is the implemented registry category, not a guarantee that every algorithm needs every package. Per-tool checks can require only subsets. Some model/optimizer families have fallback/exclusion paths.

| Registry key | Distribution / import | Required version | Category | Used by / notes |
|---|---|---|---|---|
| qgis | qgis / qgis.core | No explicit minimum | Core | Plugin initialization, UI & Processing Provider registration Supplied by QGIS installation. |
| gdal | GDAL / osgeo.gdal | No explicit minimum | Algorithm-Specific | Phase 01, Masterflows, Coastal Dynamics (osgeo.gdal), and 4.1 Fusion (Processing gdal:* tools) Supplied by QGIS/OSGeo4W installation; do not install or upgrade via pip. |
| numpy | numpy / numpy | No explicit minimum | Algorithm-Specific | All SDB modeling, preprocessing, STAC, ICESat-2, tidal & dynamics tools Supplied by QGIS/OSGeo4W; repair with the host installer. |
| pandas | pandas / pandas | No explicit minimum | Algorithm-Specific | Phase 03/04/05, Masterflows, ICESat-2 Downloader, 2.3 Datum Alignment, 4.1 Benchmark  |
| scipy | scipy / scipy | No explicit minimum | Algorithm-Specific | Phase 01/03/04/05, Coastal Dynamics, Datum Alignment, Spatial Error Maps  |
| rasterio | rasterio / rasterio | No explicit minimum | Algorithm-Specific | SDB Pipelines (Phases 01-05), Masterflows, STAC Imagery Downloader, Coastal Dynamics, Error Maps  |
| matplotlib | matplotlib / matplotlib | No explicit minimum | Algorithm-Specific | Diagnostic figures, 3D seabed plots, validation dashboards, Datum Alignment & Error Maps  |
| scikit-learn | scikit-learn / sklearn | >=1.5.0 | Algorithm-Specific | Phase 02/03/04/05, Masterflows, Coastal Dynamics (QuantileRegressor), Datum Alignment  |
| joblib | joblib / joblib | No explicit minimum | Algorithm-Specific | Phase 03/04 model persistence & Spatiotemporal Masterflow  |
| shapely | shapely / shapely | >=2.0 | Algorithm-Specific | 2.1 Satellite Imagery Downloader (STAC) & 2.2 ICESat-2 Downloader (shapely.from_wkb)  |
| pyproj | pyproj / pyproj | No explicit minimum | Algorithm-Specific | 2.1 Satellite Imagery Downloader (UTM reprojection)  |
| sliderule | sliderule / sliderule | >=5.4.3 | Algorithm-Specific | 2.2 ICESat-2 Data Downloader (ATL24)  |
| pyarrow | pyarrow / pyarrow | No explicit minimum | Algorithm-Specific | 2.2 ICESat-2 Data Downloader (GeoParquet reading)  |
| geopandas | geopandas / geopandas | No explicit minimum | Algorithm-Specific | 2.2 ICESat-2 Data Downloader (required runtime dependency of sliderule)  |
| netCDF4 | netCDF4 / netCDF4 | No explicit minimum | Algorithm-Specific | 2.4 Tidal Datum Converter (GOT4.10c / FES2014 NetCDF grids)  |
| xgboost | xgboost / xgboost | No explicit minimum | Algorithm-Specific | Phase 03/04 XGBoost regressor (other regressors operate without it)  |
| lightgbm | lightgbm / lightgbm | No explicit minimum | Algorithm-Specific | Phase 03/04 LightGBM regressor (other regressors operate without it)  |
| catboost | catboost / catboost | No explicit minimum | Algorithm-Specific | Phase 03/04 CatBoost regressor (other regressors operate without it)  |
| optuna | optuna / optuna | No explicit minimum | Algorithm-Specific | Phase 03/04 Bayesian optimization (falls back to skopt/RandomizedSearchCV)  |
| scikit-optimize | scikit-optimize / skopt | No explicit minimum | Algorithm-Specific | Phase 03/04 fallback Bayesian optimization (BayesSearchCV)  |
| seaborn | seaborn / seaborn | No explicit minimum | Optional | Phase 05 optional KDE/distribution styling  |
| openpyxl | openpyxl / openpyxl | No explicit minimum | Optional | Optional Excel (.xlsx) summary export in 2.3 Datum Alignment & 4.1 Benchmark  |
| defusedxml | defusedxml / defusedxml.ElementTree | >=0.7.1 | Algorithm-Specific | Safe satellite metadata XML parsing  |
| requests | requests / requests | No explicit minimum | Algorithm-Specific | Studio online data services  |
| urllib3 | urllib3 / urllib3 | No explicit minimum | Algorithm-Specific | Studio NOAA data requests  |
| affine | affine / affine | No explicit minimum | Algorithm-Specific | Studio raster geometry  |
| fiona | fiona / fiona | No explicit minimum | Algorithm-Specific | Studio vector import and export  |

## QGIS-provided and additional runtime components

The registry table lists distributions checked by the dependency manager. Runtime imports also use the following components. QGIS modules and Qt bindings must come from the host QGIS installation; they are not separate packages to install with pip.

| Component / import | Role | Availability and installation |
|---|---|---|
| `qgis.gui` and `qgis.PyQt.QtCore`, `QtGui`, `QtWidgets` | QGIS canvas and native Studio/user-interface components | Supplied by QGIS. Use the bindings and native libraries shipped with the supported QGIS installation. |
| `processing`, including the selected native/GDAL providers | Processing orchestration, reprojection, clipping and shoreline operations | QGIS Processing component. Ensure Processing and the providers required by the selected workflow are enabled. Do not install a similarly named PyPI package. |
| `qgis.PyQt.QtWebEngineWidgets` and `QtWebEngineCore` | Optional Studio web-map renderer: QWebEngineView, QWebEnginePage, QWebEngineProfile and QWebEngineSettings | Uses the host QGIS Qt build. Studio prefers the native QGIS OSM canvas when available; WebEngine is an alternate renderer. Missing WebEngine does not require replacing QGIS's Qt stack. |
| `qgis.PyQt.QtWebChannel` | Optional Python-to-web-map bridge | Needed by the WebEngine path; the native QGIS canvas can operate without it. Supplied by the compatible QGIS Qt installation. |
| `qgis.PyQt.QtSvg` and `QtSvgWidgets` | Optional SVG rendering helpers, including QSvgRenderer and QGraphicsSvgItem | Imported conditionally by the Qt compatibility layer. Separate from the WebEngine requirement; supplied by the compatible QGIS Qt installation. |
| `packaging.specifiers` and `packaging.version` | Optional PEP 440 version/specifier parsing in the dependency checker | Distribution: `packaging`. If unavailable, the checker uses its built-in version-tuple/basic comparator fallback; complex constraints can have more limited interpretation. |
| `mpl_toolkits.mplot3d` | 3D seabed plotting | Distributed with Matplotlib; not an additional independent pip requirement. Used by the applicable plotting path. |

Python standard-library modules are provided by bundled Python 3.12. The plugin's own modules are shipped in the plugin ZIP. JavaScript/CSS/WebAssembly assets used by the web renderer are bundled resources, not Python pip dependencies. No separate PySide6 or standalone PyQt installation is required.
