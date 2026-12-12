# Security and migration — public v9.0

Current revision: see [Output layout](Output_Layout.md) and [12 December verification](Layout_Change_Report.md). The initial audit below records the earlier package; its then-pending QGIS tests and tidal-format concern have subsequent evidence in the current report.

## Native runtime and storage

Bathymetrix-AI runs its own scientific sources and Studio workers using the active QGIS installation's Python 3.12. No separate application executable, release directory, activation pointer or application-bundle rollback is used. Install updates through QGIS's plugin installation workflow after closing active jobs. The public provider still registers 15 tools.

Only `BATHYMETRIX_STUDIO_ROOT`, `BATHYMETRIX_STUDIO_CACHE` and the existing `BathymetrixAI/Studio` QSettings preferences select storage. The default workspace remains `~/Documents/Bathymetrix-AI_Studio`. Legacy application-specific storage overrides are ignored. Old projects may be opened explicitly from their current location; the plugin does not discover or migrate another application's directories.

The obsolete standalone synthetic OSW probe and external application release manager were removed. The real OSW algorithms, preview workers, localization languages and Pause/Resume/Cancel controls remain. Map JavaScript and Python now use the same `bathymetrix` namespace. Existing legal attribution and trademark notices remain accurate historical attribution.

## Data-only checkpoints and model outputs

New generic Studio checkpoints use `.bcp.zip` files: a typed JSON tree plus NumPy `.npy` entries. They never import stored classes, use object arrays or call pickle/joblib loaders. Reads validate the schema, scope, key, entry counts, expanded sizes, array headers and output-file integrity. Atomic replacement prevents partially written checkpoints from becoming completed files. Resource limits intentionally cause oversized data to be recomputed.

Untrusted projects can contain falsified scientific data even when their checksums match. Hashes prove consistency with a supplied receipt, not authenticity. Only use scientific inputs whose provenance you can verify. No checksum or manifest supplied inside a project authorizes executable deserialization.

Old `.pkl` checkpoint files are not opened or automatically converted. Unsupported objects, including fitted GPR estimators, are recomputed after reopening a project. This can increase Resume time. Completed data artifacts and the existing JSON execution-state controller remain usable. Same-session cooperative Pause/Resume keeps in-memory work; Cancel still terminates at a safe point or shuts down an isolated worker.

Existing scientific model export names and formats, including `.pkl` and `model.joblib`, remain unchanged. These are exports for interoperability, not trusted checkpoints. There are no pickle/joblib deserialization calls in this release. The Spatiotemporal Masterflow receives live models directly from the current training call through an internal optional return mode; default public training results remain the same.

## Retained legacy readers

| Reader | Compatibility retained | Boundary |
|---|---|---|
| `composites.py`, `spectral_medians.py` | Legacy surface-reflectance quantity and representation raster tags | Read-only fallback inside user-selected imagery. Native tags take precedence; new exports write `BATHYMETRIX_*`. |
| `workflow.py` | Legacy version-1 OSW review JSON schema | Existing project-local OSW reviews remain readable; new reviews write `bathymetrix-osw-review-v1`. Existing containment and file integrity checks remain. |
| `results_export.py` | Legacy report PDF filename | Read an old report in the selected result folder; export using the existing Bathymetrix-AI report name. |
| `runtime_paths.py` | Old relative materials subdirectories | Locate data only within the explicitly opened project. No legacy installation roots or environment variables are used. |

Stage 3 and Stage 4 status writers now use native `bathymetrix.*` schema names. Their existing data readers did not require the old schema string. Other scientific filenames, names, defaults, units and numerical formulas are unchanged.

## Workers

Interpreter paths must be absolute, exist, have a Python executable name and reside within the active Python/QGIS installation. Worker scripts must be one of the four installed scripts in the adapter directory. Request files are absolute JSON object files with a size limit; action/kind selectors are allowlisted, and mask IPC output paths stay in the generated request directory. Paths and data remain separate arguments; no shell command is constructed.

The launcher disables user-site startup and unsafe current-directory imports, removes arbitrary inherited Python startup, Python search, loader and Qt plugin settings, and rebuilds Python/DLL search paths from the active installation and installed plugin. QGIS/Qt, GDAL and PROJ installation paths and thread limits are retained when inside that installation. The standard QGIS environment is the supported runtime; custom external Python paths are deliberately not inherited. This boundary assumes the installed plugin, Python/QGIS installation and active parent process are trusted. It does not protect against a compromised OS account or replaced installation files.

## XML and network

`defusedxml>=0.7.1` is required for satellite metadata XML. It is registered in dependency diagnostics, the Studio startup check and documented pip commands. Entity expansion fails rather than reverting to an unsafe parser. Calibration formulas and extracted values for valid metadata remain unchanged.

Python public-data transports require HTTPS, supported provider hostnames, port 443 and no embedded user credentials, fragments, control characters or backslashes. Each Python redirect destination is validated before following it. NASA GOT downloads have an exact host allowlist; archive checksums remain intact and extraction accepts regular expected constituent files only. Public requests do not inherit `.netrc` credentials or environment proxy settings. If a managed network requires a proxy, configure and verify it deliberately before adapting this policy.

Existing SlideRule/GitHub authentication uses its separate, already restricted transport and is unchanged. OpenStreetMap/QGIS native tile traffic and GDAL COG range requests ultimately use native network libraries. Their TLS, DNS, redirect and platform integration must also be verified in the target QGIS build; the Python transport checks do not constitute certification of those native libraries. See the audit's remaining runtime checks.

## Validation

See [Security audit](Security_Audit.md) for actual scan counts and local checks. The external evidence package includes raw scans, a file-by-file comparison, source patch, reproducible regression tests and a detailed Antigravity runtime handoff. None of the public scientific algorithms or private beta tools were added or renamed.
