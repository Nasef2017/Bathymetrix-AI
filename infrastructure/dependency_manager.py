# -*- coding: utf-8 -*-
"""
infrastructure/dependency_manager.py
Centralized dependency registry, metadata/import/binary validator,
diagnostic reporter, and safe QGIS-environment install guidance for Bathymetrix-AI.
"""
from dataclasses import dataclass, field
import importlib
import importlib.metadata as importlib_metadata
import importlib.util
import os
import platform
import re
import sys
from typing import Callable, Dict, Iterable, List, Optional, Sequence, Tuple

try:
    from packaging.specifiers import SpecifierSet
    from packaging.version import InvalidVersion, Version

    _PACKAGING_AVAILABLE = True
except Exception:
    SpecifierSet = None
    InvalidVersion = ValueError
    Version = None
    _PACKAGING_AVAILABLE = False

try:
    from qgis.core import Qgis, QgsMessageLog, QgsProcessingException
except ImportError:
    Qgis = None
    QgsMessageLog = None
    QgsProcessingException = RuntimeError


class DependencyCategory:
    CORE = "Core"
    ALGORITHM = "Algorithm-Specific"
    OPTIONAL = "Optional"


class DependencyStatus:
    AVAILABLE = "AVAILABLE"
    MISSING = "MISSING"
    VERSION_INCOMPATIBLE = "VERSION_INCOMPATIBLE"
    IMPORT_FAILED = "IMPORT_FAILED"
    BINARY_INCOMPATIBLE = "BINARY_INCOMPATIBLE"
    VERSION_UNKNOWN = "VERSION_UNKNOWN"
    NOT_TESTED = "NOT_TESTED"


@dataclass(frozen=True)
class DependencySpec:
    key: str
    distribution: str
    import_name: str
    category: str
    required_version: str = ""
    required_by: str = ""
    pip_installable: bool = True
    notes: str = ""
    smoke_check: Optional[Callable[[object], Tuple[bool, str]]] = None


@dataclass
class DependencyCheckResult:
    spec: DependencySpec
    dist_installed: bool
    installed_version: Optional[str]
    import_status: str
    status: str
    detail: str = ""


def _parse_version_tuple(ver_str: str) -> Tuple[int, ...]:
    nums = [int(x) for x in re.findall(r"\d+", str(ver_str))]
    return tuple(nums[:4]) if nums else ()


def _satisfies_spec(installed: str, req_spec: str) -> Optional[bool]:
    """Return True/False whether installed version meets req_spec, or None if unparseable."""
    if not req_spec:
        return True
    if not installed:
        return None
    if _PACKAGING_AVAILABLE and Version is not None and SpecifierSet is not None:
        try:
            ver = Version(installed)
            spec = SpecifierSet(req_spec)
            return ver in spec
        except InvalidVersion:
            pass
    # Fallback basic >= comparator if packaging is missing or non-PEP440 string
    m = re.match(r"^\s*>=\s*([0-9]+(?:\.[0-9]+)*)\s*$", req_spec)
    if m:
        inst_t = _parse_version_tuple(installed)
        req_t = _parse_version_tuple(m.group(1))
        if inst_t and req_t:
            length = max(len(inst_t), len(req_t))
            inst_p = inst_t + (0,) * (length - len(inst_t))
            req_p = req_t + (0,) * (length - len(req_t))
            return inst_p >= req_p
    return None


def _get_distribution_version(dist_name: str, module_obj: object = None) -> Tuple[bool, Optional[str]]:
    """Query distribution metadata cleanly without crashing on malformed dist-info."""
    try:
        ver = importlib_metadata.version(dist_name)
        return True, ver
    except importlib_metadata.PackageNotFoundError:
        pass
    except Exception:
        pass

    if module_obj is not None:
        ver_attr = getattr(module_obj, "__version__", None)
        if ver_attr:
            return True, str(ver_attr)
    return False, None


# ----------------------------------------------------------------------
# Smoke checks for binary & API compatibility (only run when requested)
# ----------------------------------------------------------------------
def _smoke_numpy(mod) -> Tuple[bool, str]:
    arr = mod.array([1.0, mod.nan, 3.0], dtype=mod.float32)
    val = float(mod.nanmedian(arr))
    return (abs(val - 2.0) < 1e-6), f"nanmedian={val}"


def _smoke_pandas(mod) -> Tuple[bool, str]:
    df = mod.DataFrame({"a": [1, 2]})
    return len(df) == 2, "DataFrame OK"


def _smoke_scipy(mod) -> Tuple[bool, str]:
    from scipy.spatial import cKDTree
    from scipy.ndimage import median_filter
    tree = cKDTree([[0.0, 0.0], [1.0, 1.0]])
    _ = median_filter([[1.0, 2.0], [3.0, 4.0]], size=2)
    return tree.n == 2, "cKDTree + ndimage OK"


def _smoke_rasterio(mod) -> Tuple[bool, str]:
    from rasterio.transform import from_origin
    t = from_origin(0.0, 10.0, 1.0, 1.0)
    gdal_ver = getattr(mod, "__gdal_version__", "unknown")
    return t is not None, f"GDAL={gdal_ver}"


def _smoke_shapely(mod) -> Tuple[bool, str]:
    if not hasattr(mod, "from_wkb"):
        return False, "Missing Shapely 2.x API 'shapely.from_wkb'"
    from shapely.geometry import Point
    pt = mod.from_wkb(Point(1.0, 2.0).wkb)
    return (abs(pt.x - 1.0) < 1e-9 and abs(pt.y - 2.0) < 1e-9), "Shapely 2.x from_wkb + GEOS OK"


def _smoke_pyproj(mod) -> Tuple[bool, str]:
    tr = mod.Transformer.from_crs("EPSG:4326", "EPSG:32635", always_xy=True)
    x, y = tr.transform(28.0, 31.0)
    return (x > 0 and y > 0), "PROJ Transformer OK"


def _smoke_sklearn(mod) -> Tuple[bool, str]:
    from sklearn.ensemble import RandomForestRegressor
    from sklearn.linear_model import QuantileRegressor
    from sklearn.gaussian_process import GaussianProcessRegressor
    return (RandomForestRegressor is not None and QuantileRegressor is not None and GaussianProcessRegressor is not None), "Core estimators OK"


def _smoke_joblib(mod) -> Tuple[bool, str]:
    return hasattr(mod, "dump") and hasattr(mod, "load"), "dump/load OK"


def _smoke_matplotlib(mod) -> Tuple[bool, str]:
    from matplotlib.figure import Figure
    import matplotlib.pyplot as plt
    fig = Figure(figsize=(2, 2))
    backend = mod.get_backend() if hasattr(mod, "get_backend") else "unknown"
    return hasattr(plt, "figure") and fig is not None, f"backend={backend}"


def _smoke_seaborn(mod) -> Tuple[bool, str]:
    return hasattr(mod, "kdeplot"), "kdeplot OK"


def _smoke_xgboost(mod) -> Tuple[bool, str]:
    return hasattr(mod, "XGBRegressor"), "XGBRegressor OK"


def _smoke_lightgbm(mod) -> Tuple[bool, str]:
    return hasattr(mod, "LGBMRegressor"), "LGBMRegressor OK"


def _smoke_catboost(mod) -> Tuple[bool, str]:
    return hasattr(mod, "CatBoostRegressor"), "CatBoostRegressor OK"


def _smoke_optuna(mod) -> Tuple[bool, str]:
    return hasattr(mod, "create_study"), "create_study OK"


def _smoke_skopt(mod) -> Tuple[bool, str]:
    from skopt import BayesSearchCV
    return BayesSearchCV is not None, "BayesSearchCV OK"


def _smoke_sliderule(mod) -> Tuple[bool, str]:
    from sliderule import sliderule as sr
    from sliderule import earthdata as sr_earthdata
    ok = hasattr(sr, "Session") and hasattr(sr, "run") and hasattr(sr_earthdata, "cmr")
    return ok, "Session + run + earthdata.cmr OK"


def _smoke_pyarrow(mod) -> Tuple[bool, str]:
    import pyarrow.parquet as pq
    return hasattr(pq, "read_table"), "pyarrow.parquet.read_table OK"


def _smoke_geopandas(mod) -> Tuple[bool, str]:
    return hasattr(mod, "GeoDataFrame"), "GeoDataFrame OK"


def _smoke_netcdf4(mod) -> Tuple[bool, str]:
    return hasattr(mod, "Dataset"), "netCDF4.Dataset OK"


def _smoke_openpyxl(mod) -> Tuple[bool, str]:
    return hasattr(mod, "Workbook"), "Workbook OK"


def _smoke_qgis(mod) -> Tuple[bool, str]:
    from qgis.core import QgsApplication, QgsProcessingAlgorithm
    return QgsApplication is not None and QgsProcessingAlgorithm is not None, "qgis.core OK"


def _smoke_gdal(mod) -> Tuple[bool, str]:
    from osgeo import gdal, ogr, osr
    drv = gdal.GetDriverByName("GTiff")
    ver = gdal.VersionInfo("RELEASE_NAME") if hasattr(gdal, "VersionInfo") else getattr(gdal, "__version__", "unknown")
    ok = drv is not None and ogr is not None and osr is not None
    return ok, f"GDAL={ver}"


# ----------------------------------------------------------------------
# Verified Dependency Registry (derived strictly from actual plugin usage)
# ----------------------------------------------------------------------
DEPENDENCY_SPECS: Dict[str, DependencySpec] = {
    "qgis": DependencySpec(
        key="qgis",
        distribution="qgis",
        import_name="qgis.core",
        category=DependencyCategory.CORE,
        required_by="Plugin initialization, UI & Processing Provider registration",
        pip_installable=False,
        notes="Supplied by QGIS installation.",
        smoke_check=_smoke_qgis,
    ),
    "gdal": DependencySpec(
        key="gdal",
        distribution="GDAL",
        import_name="osgeo.gdal",
        category=DependencyCategory.ALGORITHM,
        required_by="Phase 01, Masterflows, Coastal Dynamics (osgeo.gdal), and 4.1 Fusion (Processing gdal:* tools)",
        pip_installable=False,
        notes="Supplied by QGIS/OSGeo4W installation; do not install or upgrade via pip.",
        smoke_check=_smoke_gdal,
    ),
    "numpy": DependencySpec(
        key="numpy",
        distribution="numpy",
        import_name="numpy",
        category=DependencyCategory.ALGORITHM,
        required_by="All SDB modeling, preprocessing, STAC, ICESat-2, tidal & dynamics tools",
        pip_installable=False,
        notes="Supplied by QGIS/OSGeo4W; repair with the host installer.",
        smoke_check=_smoke_numpy,
    ),
    "pandas": DependencySpec(
        key="pandas",
        distribution="pandas",
        import_name="pandas",
        category=DependencyCategory.ALGORITHM,
        required_by="Phase 03/04/05, Masterflows, ICESat-2 Downloader, 2.3 Datum Alignment, 4.1 Benchmark",
        smoke_check=_smoke_pandas,
    ),
    "scipy": DependencySpec(
        key="scipy",
        distribution="scipy",
        import_name="scipy",
        category=DependencyCategory.ALGORITHM,
        required_by="Phase 01/03/04/05, Coastal Dynamics, Datum Alignment, Spatial Error Maps",
        smoke_check=_smoke_scipy,
    ),
    "rasterio": DependencySpec(
        key="rasterio",
        distribution="rasterio",
        import_name="rasterio",
        category=DependencyCategory.ALGORITHM,
        required_by="SDB Pipelines (Phases 01-05), Masterflows, STAC Imagery Downloader, Coastal Dynamics, Error Maps",
        smoke_check=_smoke_rasterio,
    ),
    "matplotlib": DependencySpec(
        key="matplotlib",
        distribution="matplotlib",
        import_name="matplotlib",
        category=DependencyCategory.ALGORITHM,
        required_by="Diagnostic figures, 3D seabed plots, validation dashboards, Datum Alignment & Error Maps",
        smoke_check=_smoke_matplotlib,
    ),
    "scikit-learn": DependencySpec(
        key="scikit-learn",
        distribution="scikit-learn",
        import_name="sklearn",
        category=DependencyCategory.ALGORITHM,
        required_version=">=1.5.0",
        required_by="Phase 02/03/04/05, Masterflows, Coastal Dynamics (QuantileRegressor), Datum Alignment",
        smoke_check=_smoke_sklearn,
    ),
    "joblib": DependencySpec(
        key="joblib",
        distribution="joblib",
        import_name="joblib",
        category=DependencyCategory.ALGORITHM,
        required_by="Phase 03/04 model persistence & Spatiotemporal Masterflow",
        smoke_check=_smoke_joblib,
    ),
    "shapely": DependencySpec(
        key="shapely",
        distribution="shapely",
        import_name="shapely",
        category=DependencyCategory.ALGORITHM,
        required_version=">=2.0",
        required_by="2.1 Satellite Imagery Downloader (STAC) & 2.2 ICESat-2 Downloader (shapely.from_wkb)",
        smoke_check=_smoke_shapely,
    ),
    "pyproj": DependencySpec(
        key="pyproj",
        distribution="pyproj",
        import_name="pyproj",
        category=DependencyCategory.ALGORITHM,
        required_by="2.1 Satellite Imagery Downloader (UTM reprojection)",
        smoke_check=_smoke_pyproj,
    ),
    "sliderule": DependencySpec(
        key="sliderule",
        distribution="sliderule",
        import_name="sliderule",
        category=DependencyCategory.ALGORITHM,
        required_version=">=5.4.3",
        required_by="2.2 ICESat-2 Data Downloader (ATL24)",
        smoke_check=_smoke_sliderule,
    ),
    "pyarrow": DependencySpec(
        key="pyarrow",
        distribution="pyarrow",
        import_name="pyarrow",
        category=DependencyCategory.ALGORITHM,
        required_by="2.2 ICESat-2 Data Downloader (GeoParquet reading)",
        smoke_check=_smoke_pyarrow,
    ),
    "geopandas": DependencySpec(
        key="geopandas",
        distribution="geopandas",
        import_name="geopandas",
        category=DependencyCategory.ALGORITHM,
        required_by="2.2 ICESat-2 Data Downloader (required runtime dependency of sliderule)",
        smoke_check=_smoke_geopandas,
    ),
    "netCDF4": DependencySpec(
        key="netCDF4",
        distribution="netCDF4",
        import_name="netCDF4",
        category=DependencyCategory.ALGORITHM,
        required_by="2.4 Tidal Datum Converter (GOT4.10c / FES2014 NetCDF grids)",
        smoke_check=_smoke_netcdf4,
    ),
    "xgboost": DependencySpec(
        key="xgboost",
        distribution="xgboost",
        import_name="xgboost",
        category=DependencyCategory.ALGORITHM,
        required_by="Phase 03/04 XGBoost regressor (other regressors operate without it)",
        smoke_check=_smoke_xgboost,
    ),
    "lightgbm": DependencySpec(
        key="lightgbm",
        distribution="lightgbm",
        import_name="lightgbm",
        category=DependencyCategory.ALGORITHM,
        required_by="Phase 03/04 LightGBM regressor (other regressors operate without it)",
        smoke_check=_smoke_lightgbm,
    ),
    "catboost": DependencySpec(
        key="catboost",
        distribution="catboost",
        import_name="catboost",
        category=DependencyCategory.ALGORITHM,
        required_by="Phase 03/04 CatBoost regressor (other regressors operate without it)",
        smoke_check=_smoke_catboost,
    ),
    "optuna": DependencySpec(
        key="optuna",
        distribution="optuna",
        import_name="optuna",
        category=DependencyCategory.ALGORITHM,
        required_by="Phase 03/04 Bayesian optimization (falls back to skopt/RandomizedSearchCV)",
        smoke_check=_smoke_optuna,
    ),
    "scikit-optimize": DependencySpec(
        key="scikit-optimize",
        distribution="scikit-optimize",
        import_name="skopt",
        category=DependencyCategory.ALGORITHM,
        required_by="Phase 03/04 fallback Bayesian optimization (BayesSearchCV)",
        smoke_check=_smoke_skopt,
    ),
    "seaborn": DependencySpec(
        key="seaborn",
        distribution="seaborn",
        import_name="seaborn",
        category=DependencyCategory.OPTIONAL,
        required_by="Phase 05 optional KDE/distribution styling",
        smoke_check=_smoke_seaborn,
    ),
    "openpyxl": DependencySpec(
        key="openpyxl",
        distribution="openpyxl",
        import_name="openpyxl",
        category=DependencyCategory.OPTIONAL,
        required_by="Optional Excel (.xlsx) summary export in 2.3 Datum Alignment & 4.1 Benchmark",
        smoke_check=_smoke_openpyxl,
    ),
    "defusedxml": DependencySpec("defusedxml", "defusedxml", "defusedxml.ElementTree", DependencyCategory.ALGORITHM, required_version=">=0.7.1", required_by="Safe satellite metadata XML parsing"),
    "requests": DependencySpec("requests", "requests", "requests", DependencyCategory.ALGORITHM, required_by="Studio online data services"),
    "urllib3": DependencySpec("urllib3", "urllib3", "urllib3", DependencyCategory.ALGORITHM, required_by="Studio NOAA data requests"),
    "affine": DependencySpec("affine", "affine", "affine", DependencyCategory.ALGORITHM, required_by="Studio raster geometry"),
    "fiona": DependencySpec("fiona", "fiona", "fiona", DependencyCategory.ALGORITHM, required_by="Studio vector import and export"),

}


def check_dependency(
    key: str,
    *,
    verify_import: bool = True,
    verify_binary: bool = True,
) -> DependencyCheckResult:
    """Validate installation, importability, version compatibility, and optional binary/API health."""
    spec = DEPENDENCY_SPECS[key]

    dist_installed, installed_ver = _get_distribution_version(spec.distribution)
    try:
        module_spec = importlib.util.find_spec(spec.import_name)
    except Exception:
        module_spec = None

    if not dist_installed and module_spec is None:
        return DependencyCheckResult(
            spec=spec,
            dist_installed=False,
            installed_version=None,
            import_status="Not Found",
            status=DependencyStatus.MISSING,
            detail=f"Neither distribution '{spec.distribution}' nor module '{spec.import_name}' was found.",
        )

    mod = None
    import_status = DependencyStatus.NOT_TESTED
    if verify_import:
        try:
            mod = importlib.import_module(spec.import_name)
            import_status = "OK"
            if not installed_ver:
                _, installed_ver = _get_distribution_version(spec.distribution, mod)
                if installed_ver:
                    dist_installed = True
        except OSError as os_err:
            return DependencyCheckResult(
                spec=spec,
                dist_installed=dist_installed,
                installed_version=installed_ver,
                import_status=f"Binary Load Error ({type(os_err).__name__})",
                status=DependencyStatus.BINARY_INCOMPATIBLE,
                detail=str(os_err),
            )
        except ImportError as imp_err:
            # Installed in metadata or spec found, yet importing fails (e.g. broken sub-dependency)
            return DependencyCheckResult(
                spec=spec,
                dist_installed=dist_installed,
                installed_version=installed_ver,
                import_status=f"Import Error ({type(imp_err).__name__})",
                status=DependencyStatus.IMPORT_FAILED if (dist_installed or module_spec is not None) else DependencyStatus.MISSING,
                detail=str(imp_err),
            )
        except Exception as exc:
            return DependencyCheckResult(
                spec=spec,
                dist_installed=dist_installed,
                installed_version=installed_ver,
                import_status=f"Error ({type(exc).__name__})",
                status=DependencyStatus.IMPORT_FAILED,
                detail=str(exc),
            )

    # Check version constraints
    if spec.required_version:
        if not installed_ver:
            return DependencyCheckResult(
                spec=spec,
                dist_installed=dist_installed,
                installed_version=None,
                import_status=import_status,
                status=DependencyStatus.VERSION_UNKNOWN,
                detail=f"Cannot verify required version '{spec.required_version}'.",
            )
        ver_ok = _satisfies_spec(installed_ver, spec.required_version)
        if ver_ok is False:
            return DependencyCheckResult(
                spec=spec,
                dist_installed=dist_installed,
                installed_version=installed_ver,
                import_status=import_status,
                status=DependencyStatus.VERSION_INCOMPATIBLE,
                detail=f"Installed {installed_ver} does not satisfy {spec.required_version}.",
            )
        if ver_ok is None:
            return DependencyCheckResult(
                spec=spec,
                dist_installed=dist_installed,
                installed_version=installed_ver,
                import_status=import_status,
                status=DependencyStatus.VERSION_UNKNOWN,
                detail=f"Could not parse version '{installed_ver}' against '{spec.required_version}'.",
            )

    # Run binary/API smoke check if import succeeded and binary check requested
    if verify_import and verify_binary and mod is not None and spec.smoke_check is not None:
        try:
            ok, msg = spec.smoke_check(mod)
            if not ok:
                return DependencyCheckResult(
                    spec=spec,
                    dist_installed=dist_installed,
                    installed_version=installed_ver,
                    import_status="API/Binary Check Failed",
                    status=DependencyStatus.BINARY_INCOMPATIBLE,
                    detail=msg,
                )
            detail = msg
        except OSError as os_err:
            return DependencyCheckResult(
                spec=spec,
                dist_installed=dist_installed,
                installed_version=installed_ver,
                import_status=f"Binary Error ({type(os_err).__name__})",
                status=DependencyStatus.BINARY_INCOMPATIBLE,
                detail=str(os_err),
            )
        except Exception as exc:
            return DependencyCheckResult(
                spec=spec,
                dist_installed=dist_installed,
                installed_version=installed_ver,
                import_status=f"Check Error ({type(exc).__name__})",
                status=DependencyStatus.BINARY_INCOMPATIBLE,
                detail=str(exc),
            )
    else:
        detail = ""

    if not verify_import:
        status = DependencyStatus.NOT_TESTED
        if not detail:
            detail = "Metadata/spec validated; importability not tested."
    elif not installed_ver and spec.key != "qgis":
        status = DependencyStatus.VERSION_UNKNOWN
    else:
        status = DependencyStatus.AVAILABLE

    return DependencyCheckResult(
        spec=spec,
        dist_installed=dist_installed,
        installed_version=installed_ver or "N/A",
        import_status=import_status,
        status=status,
        detail=detail,
    )


def check_all_dependencies(
    keys: Optional[Sequence[str]] = None,
    *,
    categories: Optional[Iterable[str]] = None,
    verify_import: bool = True,
    verify_binary: bool = True,
) -> List[DependencyCheckResult]:
    target_keys = list(keys) if keys is not None else list(DEPENDENCY_SPECS.keys())
    cat_set = set(categories) if categories is not None else None
    results: List[DependencyCheckResult] = []
    for k in target_keys:
        if k not in DEPENDENCY_SPECS:
            continue
        spec = DEPENDENCY_SPECS[k]
        if cat_set is not None and spec.category not in cat_set:
            continue
        results.append(check_dependency(k, verify_import=verify_import, verify_binary=verify_binary))
    return results


def check_startup_dependencies() -> List[DependencyCheckResult]:
    """
    Lightweight startup validation: verifies Core dependencies and performs
    metadata/spec checks (no expensive C-extension imports) on Algorithm-Specific deps.
    """
    results: List[DependencyCheckResult] = []
    for key, spec in DEPENDENCY_SPECS.items():
        if spec.category == DependencyCategory.CORE:
            results.append(check_dependency(key, verify_import=True, verify_binary=False))
        else:
            results.append(check_dependency(key, verify_import=False, verify_binary=False))
    return results


def _format_pip_requirement(spec: DependencySpec) -> str:
    if spec.required_version:
        return f'"{spec.distribution}{spec.required_version}"'
    return spec.distribution


def _resolve_qgis_python_executable() -> str:
    """Resolve the actual QGIS Python interpreter instead of assuming sys.executable is Python."""
    exe = sys.executable or ""
    if exe:
        base = os.path.basename(exe).lower()
        if base.startswith("python") and os.path.isfile(exe):
            return exe

    candidates: List[str] = []
    prefixes = [p for p in (sys.prefix, sys.base_prefix) if p]
    if platform.system() == "Windows":
        if exe:
            exe_dir = os.path.dirname(exe)
            parent_dir = os.path.dirname(exe_dir)
            for p in (
                os.path.join(exe_dir, "python.exe"),
                os.path.join(exe_dir, "python3.exe"),
                os.path.join(parent_dir, "bin", "python.exe"),
                os.path.join(parent_dir, "apps", f"Python{sys.version_info.major}{sys.version_info.minor}", "python.exe"),
            ):
                candidates.append(p)
        for p in prefixes:
            candidates.append(os.path.join(p, "python.exe"))
            candidates.append(os.path.join(p, "python3.exe"))
    else:
        for p in prefixes:
            candidates.append(os.path.join(p, "bin", "python3"))
            candidates.append(os.path.join(p, "bin", "python"))
        if exe:
            exe_dir = os.path.dirname(exe)
            candidates.append(os.path.join(exe_dir, "bin", "python3"))
            candidates.append(os.path.join(exe_dir, "python3"))

    if platform.system() == "Windows":
        osgeo = os.environ.get("OSGEO4W_ROOT")
        if osgeo:
            candidates[:0] = [os.path.join(osgeo, "apps", f"Python{sys.version_info.major}{sys.version_info.minor}", "python.exe"), os.path.join(osgeo, "bin", "python.exe")]
    for cand in candidates:
        if cand and os.path.isfile(cand):
            return cand

    raise RuntimeError("QGIS Python executable could not be located. Repair the QGIS installation or use its OSGeo4W Shell; do not install a separate Python.")


def _resolve_windows_pip_launcher(py_exe: str) -> str:
    """On Windows QGIS installs, prefer python-qgis.bat so PYTHONHOME/PATH are initialized for pip."""
    if platform.system() != "Windows" or not py_exe:
        return py_exe
    exe_dir = os.path.dirname(py_exe)
    roots = [exe_dir, os.path.join(os.path.dirname(os.path.dirname(exe_dir)), "bin")]
    if os.environ.get("OSGEO4W_ROOT"):
        roots.insert(0, os.path.join(os.environ["OSGEO4W_ROOT"], "bin"))
    for directory in roots:
        for wrapper in ("python-qgis-ltr.bat", "python-qgis.bat"):
            cand = os.path.join(directory, wrapper)
            if os.path.isfile(cand):
                return cand
    return py_exe


def find_dependency_issues(results: Sequence[DependencyCheckResult]) -> List[DependencyCheckResult]:
    """Return dependencies that are missing, version-incompatible, or failing import/binary checks."""
    bad_statuses = (
        DependencyStatus.MISSING,
        DependencyStatus.VERSION_INCOMPATIBLE,
        DependencyStatus.IMPORT_FAILED,
        DependencyStatus.BINARY_INCOMPATIBLE,
    )
    return [r for r in results if r.status in bad_statuses]


def get_pip_install_command(results: Sequence[DependencyCheckResult]) -> str:
    """Return a directly runnable pip install command for missing/broken pip-managed dependencies."""
    actionable = [r for r in find_dependency_issues(results) if r.spec.pip_installable and r.status == DependencyStatus.MISSING]
    if not actionable:
        return ""
    reqs = [_format_pip_requirement(r.spec) for r in actionable]
    req_str = " ".join(reqs)
    try:
        py_exe = _resolve_qgis_python_executable()
    except RuntimeError:
        return ""
    launcher = _resolve_windows_pip_launcher(py_exe)
    return f'"{launcher}" -m pip install --only-binary=:all: {req_str}'


def generate_install_instructions(results: Sequence[DependencyCheckResult]) -> str:
    """Generate safe, OS- and QGIS-environment-specific installation instructions."""
    issues = find_dependency_issues(results)
    actionable = [r for r in issues if r.spec.pip_installable and r.status == DependencyStatus.MISSING]
    non_pip_bad = [r for r in issues if not r.spec.pip_installable]
    broken = [r for r in issues if r.spec.pip_installable and r.status != DependencyStatus.MISSING]

    if not actionable and not non_pip_bad and not broken:
        return "All checked pip-managed dependencies satisfy verified requirements."

    lines = []
    if non_pip_bad:
        qgis_names = ", ".join(r.spec.distribution for r in non_pip_bad)
        lines.append(
            f"QGIS-supplied components ({qgis_names}) failed verification. "
            "Repair or reinstall via your QGIS / OSGeo4W installer (do not install via pip)."
        )

    if broken:
        lines.append("Installed but incompatible or broken packages: " + ", ".join(r.spec.distribution for r in broken) + ". Repair with QGIS/OSGeo4W or a compatible wheel for the bundled Python; do not upgrade Python or core libraries.")
    if actionable:
        reqs = [_format_pip_requirement(r.spec) for r in actionable]
        req_str = " ".join(reqs)
        try:
            py_exe = _resolve_qgis_python_executable()
        except RuntimeError as exc:
            lines.append(str(exc))
            return "\n".join(lines)
        launcher = _resolve_windows_pip_launcher(py_exe)
        sys_name = platform.system()

        if sys_name == "Windows":
            if launcher.lower().endswith(".bat"):
                lines.append("Run in PowerShell / CMD (initializes QGIS Python environment automatically):")
                lines.append(f'  "{launcher}" -m pip install --only-binary=:all: {req_str}')
                lines.append("Or inside OSGeo4W Shell:")
                lines.append(f"  python -m pip install --only-binary=:all: {req_str}")
            else:
                lines.append("Open the OSGeo4W Shell matching this QGIS installation (or run in QGIS's Python):")
                lines.append(f'  "{py_exe}" -m pip install --only-binary=:all: {req_str}')
        else:
            lines.append("Run using the Python interpreter bundled with your QGIS installation:")
            lines.append(f'  "{py_exe}" -m pip install --only-binary=:all: {req_str}')

        lines.append(f'Then verify conflicts with: "{launcher}" -m pip check')
        lines.append(
            "Safety notes: Review pip resolution before confirming. Never upgrade the bundled Python. Do not run unrestricted '--upgrade' on NumPy/GDAL, do not install "
            "standalone PyQt5/PyQt6, and do not bypass SSL/TLS verification."
        )
    return "\n".join(lines)


def format_diagnostic_report(results: Sequence[DependencyCheckResult], include_instructions: bool = True) -> str:
    """Format a readable Markdown diagnostic table plus actionable installation guidance."""
    header = "| Package | Installed Version | Required Version | Import Status | Required By | Status |"
    sep = "|---|---|---|---|---|---|"
    rows = [header, sep]
    for r in results:
        pkg_label = r.spec.distribution
        if r.spec.import_name != r.spec.distribution and r.spec.import_name != "qgis.core":
            pkg_label = f"{r.spec.distribution} ({r.spec.import_name})"
        inst_ver = r.installed_version or "Not Installed"
        req_ver = r.spec.required_version or "Any compatible"
        imp_st = r.import_status
        req_by = r.spec.required_by or r.spec.category
        rows.append(f"| {pkg_label} | {inst_ver} | {req_ver} | {imp_st} | {req_by} | {r.status} |")

    report = "\n".join(rows)
    failures = find_dependency_issues(results)
    if failures:
        report += "\n\nDetails:\n" + "\n".join(f"- {r.spec.distribution}: {r.detail}" for r in failures if r.detail)
    if include_instructions:
        bad = [
            r for r in results
            if r.status not in (DependencyStatus.AVAILABLE, DependencyStatus.NOT_TESTED)
        ]
        if bad:
            report += "\n\n" + generate_install_instructions(bad)
    return report


def require_dependencies(
    keys: Sequence[str],
    algorithm_name: str = "",
    *,
    verify_import: bool = True,
    verify_binary: bool = True,
) -> List[DependencyCheckResult]:
    """
    Validate dependencies required by a specific algorithm before execution.
    Raises QgsProcessingException with clear actionable diagnostics on failure.
    """
    results = check_all_dependencies(keys, verify_import=verify_import, verify_binary=verify_binary)
    failed = [
        r for r in results
        if r.status in (
            DependencyStatus.MISSING,
            DependencyStatus.VERSION_INCOMPATIBLE,
            DependencyStatus.IMPORT_FAILED,
            DependencyStatus.BINARY_INCOMPATIBLE,
        )
    ]
    if failed:
        title = f"Cannot run '{algorithm_name}'" if algorithm_name else "Missing or incompatible dependencies"
        details = "; ".join(
            f"{r.spec.distribution} [{r.status}: {r.detail or r.import_status}]" for r in failed
        )
        guidance = generate_install_instructions(failed)
        raise QgsProcessingException(f"{title}: {details}\n\n{guidance}")
    return results


def log_startup_summary_once(results: Sequence[DependencyCheckResult]) -> None:
    """Log a single non-blocking startup summary to QgsMessageLog when issues exist."""
    if QgsMessageLog is None or Qgis is None:
        return
    issues = [
        r for r in results
        if r.status not in (DependencyStatus.AVAILABLE, DependencyStatus.NOT_TESTED)
    ]
    if not issues:
        return
    names = ", ".join(f"{r.spec.distribution} ({r.status})" for r in issues)
    level = getattr(Qgis, "Warning", 1)
    QgsMessageLog.logMessage(
        f"Bathymetrix-AI loaded with missing/incompatible optional or algorithm-specific dependencies: {names}. "
        "Unrelated algorithms remain operational.",
        "Bathymetrix-AI",
        level,
    )
