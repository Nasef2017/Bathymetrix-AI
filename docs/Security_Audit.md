# Bathymetrix-AI v9.0 — security hardening audit

Current revision: see [Output layout](Output_Layout.md) and [12 December verification](Layout_Change_Report.md). The initial audit below records the earlier package; its then-pending QGIS tests and tidal-format concern have subsequent evidence in the current report.

Date: 11 December 2026. Target: public v9.0, QGIS 4.x / bundled Python 3.12 / Qt6, 15 public tools. No publication was performed and the supplied archive was not overwritten.

## Source and scope

The source was the user-supplied `Bathymetrix_AI_v9.0_QGIS4_Datum_Audited.zip` from `E:/Downloads`, not GitHub. Its exact SHA-256, sizes and output archive fingerprints are recorded in the accompanying evidence provenance file. Baseline: 178 Python files. Hardened runtime: 179 Python files; two obsolete modules removed and three security modules added.

The scan supplied in chat reported 24 Bandit findings across 178 Python files and nine potential secrets in three files. Only an excerpt of the original Bandit details was supplied; the original scanner version/options were not available. This audit reran both tools on the actual original archive and the hardened sources using identical settings. Full raw results are supplied externally rather than replacing the original evidence with a claimed clean scan.

## Actual scanner results

Bandit 1.9.4, all tests enabled, recursive JSON report, default severity/confidence thresholds:

| Finding | Original | Hardened | Disposition |
|---|---:|---:|---|
| B301 unsafe pickle load | 1 | 0 | Removed executable checkpoint deserialization. |
| B403 pickle import | 1 | 0 | No runtime pickle import remains. |
| B314 unsafe XML parse | 2 | 0 | defusedxml parser, no unsafe fallback. |
| B405 XML import | 2 | 0 | Secure parser imported. |
| B310 URL opening | 1 | 0 | HTTPS/provider validation before initial requests and each Python redirect. |
| B101 assertions | 12 | 0 | Seven belonged to a removed standalone probe; five runtime checks replaced with explicit exceptions. |
| B603 subprocess calls | 5 | 4 | External executable removed; four fixed plugin workers remain, with shared path/argument/environment validation. |
| B404 subprocess imports | 5 | 4 | The same four worker modules intentionally import subprocess. |
| B110 except/pass | 136 | 136 | Existing compatibility, optional feature, cleanup and error-handling findings retained; not represented as fixed. |
| B112 except/continue | 2 | 2 | Existing loop error handling retained. |
| **Total** | **167** | **146** | **4 medium to 0 medium; no high findings in either scan.** |

The source-supplied count of 24 is reproduced by grouping the full baseline without B110, B112 and B404: 24 before, four after. This is a comparison view, not the full scan. The remaining four in that view are reviewed B603 worker launches. The raw reports preserve every finding.

An additional run with `--ignore-nosec` found 181 before and 156 after: baseline five B310, twelve B101, two B314, one B301; hardened has none of those. The remaining 156 are 144 B110, four B112 and eight worker import/call findings. No suppression was added. Four obsolete B310 suppression comments were removed at migrated call sites. Existing suppressions elsewhere remain visible in the unsuppressed reports. Low-severity exception-handling findings are follow-up review items; a zero-risk claim is not made.

detect-secrets 1.5.0, all default plugins/filters, `scan --all-files --no-verify`, no custom exclusions or baseline allowlisting: **10 findings in four files before and after**. Offline mode avoids sending candidate strings to external verification services; it does not disable detection.

## The nine supplied secret false positives

| Original location | Field / meaning | Result |
|---|---|---|
| `core/studio_adapters/tidal_datum.py:32` | `ARCHIVE_SHA`, NASA GOT4.10c archive SHA-256 | Retained byte-for-byte as a constant; not a credential. New import shifts its line to 33. |
| `docs/references.json:56` | Bibliographic `pages` article identifier | File unchanged. Not a key or token. |
| `qgis_interface/studio/resources/vendor-manifest.json:3` | MapLibre `npm_integrity`, SHA-512 package integrity | Manifest unchanged. |
| Same file:5 | `files.maplibre-gl.css`, SHA-256 | Hash independently matches the bundled file. |
| Same file:6 | `files.maplibre-gl.js`, SHA-256 | Hash independently matches the bundled file. |
| Same file:7 | `files.maplibre-LICENSE.txt`, SHA-256 | Hash independently matches the bundled file. |
| Same file:8 | `files.style-seed.js`, SHA-256 | Hash independently matches the bundled file. |
| Same file:13 | RTL `integrity`, SHA-512 package integrity | Manifest unchanged. |
| Same file:14 | RTL `sha256` | Hash independently matches `rtl-text.js`. |

The tenth finding from the complete rerun is an AWS-key-pattern match in `rtl-text.js:1`. Its token-like sequence is a substring of embedded compiled WebAssembly/base64 bytes, not a credential assignment. The entire vendor resource remains byte-identical to the original and matches its retained SHA-256. No AWS secret credential pair was found in that context. No files or detector rules were changed to hide this result.

## Security changes

See [Security and migration](Security_and_Migration.md) for the precise runtime boundaries and compatibility policy. In particular:

- Removed `releases.py`, its activation/rollback UI, release metadata strings and all runtime references to the external executable and installation environment variable.
- Removed the standalone bundled-runtime synthetic OSW probe and unused frozen/runtime availability shims. The production algorithms and real QGIS workers remain.
- Native storage, map bridge namespace, figure attributes, UI branding and User-Agent. Native metadata/status writers with documented project-local legacy readers only.
- Data-only bounded checkpoints with pickle disabled, corrupt/unsupported refusal and safe recomputation. Export formats/names remain unchanged.
- Eliminated both joblib loads from the temporal pipeline. Current training objects are passed in memory through an optional internal API; normal training return fields and all computations are preserved.
- Registered defusedxml and updated Studio startup checks and both complete pip commands. Runtime assertions now raise explicit errors even under optimized Python.
- Validated worker interpreter installation, installed script, absolute request file, size, selector and IPC paths. Sanitized Python, native library and Qt paths without substituting a separate interpreter.
- Hardened Python HTTPS destinations/redirects. Preserved integrity hashes; added host/TLS/size/regular-file checks at NASA download/extraction boundaries.

## Scientific preservation

The evidence contains a SHA-256 comparison for every distributed source/resource and the complete patch. The public provider registration, metadata/version, citation files, authentication sources, execution controller, and all public algorithm sources except the tidal download boundary are byte-identical.

An AST comparison verifies that training calculations are identical after removing only the internal live-model return addition. Temporal calculations are identical after normalizing only that handoff and the two removed disk loads. Radiometry, composites, spectral medians, monthly import, ROI acquisition, spatial correction, SR fallback, OSW bridge, Stage 3 and STAC grid calculations match after explicitly accounting for secure imports, tag/schema spelling and URL validation. Tidal `processAlgorithm` and `initAlgorithm` ASTs are identical. The normalization rules and actual booleans are provided in `compare_sources.py` and `scientific-comparison.json`.

These checks support preservation of formulas, defaults, names and output names; they are not a substitute for numerical equivalence on real datasets. Intentional changes are security boundaries, native metadata/status identifiers, checkpoint representation and recomputation of unsafe serialized estimators.

## Executed checks

**29 targeted tests passed** with Python 3.12.1, both normally and with `python -O`:

- Data checkpoint round-trip after reopening, NumPy types, required-output mutation, corruption/scope/key refusal, memo reuse and thread-local context restoration.
- Legacy malicious pickle left unread; object arrays and malicious/oversized NumPy payloads refused without executing their stored actions.
- GPR recomputation with the actual unchanged Stage 4 constants gives identical synthetic predictions.
- Blocking Pause/Resume; clean-exit Pause, state restoration and completed-unit reuse; Cancel after restart and while paused.
- All four worker command builders, invalid interpreter/script/request refusal, action/IPC containment and removal of injected environment paths.
- A real sanitized Python subprocess imports NumPy and the plugin checkpoint module; injected startup code is not run. This is a standalone Python process test, not a QGIS worker workflow test.
- HTTPS URL rejection, urllib redirect validation and requests redirect refusal before a second request.
- Valid XML calibration values and malicious entity refusal in both XML parsers.
- Native and legacy raster tag readers on synthetic GeoTIFFs; legacy/native OSW JSON readers; legacy environment cannot select workspace.
- 15 tools/version preservation, no runtime pickle/joblib loads or assertions, and five vendor-resource hash checks.

The first test attempt used a restricted temporary location where Windows rejected atomic file replacement. The same tests were rerun in a writable workspace location; no production atomic-write behavior was weakened. Additional fixture corrections supplied complete RGB bands and a Windows home variable. Final test logs include all results and GPR convergence warnings for the deliberately small synthetic sample.

Environment: NumPy 1.26.4, scikit-learn 1.4.1.post1, rasterio 1.3.9, pyproj 3.6.1, Shapely 2.0.3, defusedxml 0.7.1. The local scikit-learn version is older than the plugin's declared minimum 1.5.0; these local tests do not certify the supported machine-learning dependency stack. No dependency requirement was lowered.

## Remaining runtime checks and limitations

QGIS 4 was not installed in this execution environment. Clean-profile install/uninstall, Qt6 localization, Studio/OSM display, all 15 real tool executions, QGIS-bundled Python/DLL/PROJ workers, live downloads, actual GitHub/SlideRule authentication, real-data Pause/Resume/Cancel and end-to-end numerical parity were **not executed**. The accompanying Antigravity prompt specifies these tests on the user's available QGIS installation.

Python HTTPS checks do not intercept native GDAL/libcurl or QGIS/Qt redirect processing. Initial Python/STAC/COG URLs and Python redirect hops are validated, but native redirect/TLS behavior needs target-runtime verification. This release assumes trusted official public-data services and a trusted installation. It is not a sandbox for arbitrary native GIS driver inputs.

A pre-existing tidal Toolbox concern needs runtime confirmation: its automatic download URL is the same archive described by Studio as ASCII `.d`, while the Toolbox route expects NetCDF `.nc` constituents. This audit preserved scientific readers/defaults and hardened the transport/extraction boundary; it did not silently invent a format conversion. Test both the Studio GOT route and Toolbox automatic/manual NetCDF routes and report any mismatch separately.

Legacy fitted-model checkpoints are deliberately recomputed after restart. Shared/copied projects and matching checksums never authorize executable deserialization. Scientific input authenticity and malicious data poisoning cannot be established from project-local receipts alone. Existing low-severity exception handling also warrants ongoing review.

## Reproduction and references

Run Bandit on both extracted roots with identical versions and options, then repeat with `--ignore-nosec`. Run detect-secrets with all files and offline verification mode. The external evidence package includes the full commands, raw JSON and regression scripts. Install only the plugin ZIP through QGIS; the evidence ZIP is a review artifact.

Primary references: [Python XML security](https://docs.python.org/3.12/library/xml.html), [scikit-learn model persistence](https://scikit-learn.org/stable/model_persistence.html), [Python subprocess](https://docs.python.org/3.12/library/subprocess.html), and [GDAL network configuration](https://gdal.org/en/stable/user/configoptions.html).
