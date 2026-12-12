# Approved output layout — change and verification report

Date: 12 December 2026, Africa/Cairo. Public version remains 9.0, QGIS 4.x / bundled Python 3.12 / Qt6, GPL-3.0-or-later, with 15 public tools. This revision implements the folder structure approved in the chat and includes the two follow-up security fixes from the independent review. No archive was published or overwritten.

## What changed

New Studio projects use `00_Materials`, project-level `Phase_01_Preprocessing` through `Phase_05_Scientific_Validation`, and `99_Cache`. Scene folders are inside their scientific phase, and their ordinal/year/month are generated from the selected observations. Water clarity is in Phase 01, monthly model outputs and `Aggregated_Results` are in Phase 03, correction is Phase 04, and validation figures/tables/reports have dedicated Phase 05 subfolders. See [Output layout](Output_Layout.md) for the complete tree and source-reference policy.

The new marker `project_layout.json` pins version 2. Existing unmarked projects retain their earlier paths and are not automatically moved or migrated. The path resolver, input/output containment checks, OSW/water readers, previews, accepted point selection, checkpoints, quality-view receipts, correction restoration, Reset ownership/recovery, folder index, reports and clean export all understand the appropriate layout.

Working-project scientific filenames are preserved, including raw/median/cleaned SDB maps, model exports, benchmark files and `Aggregated_Depth_Median.tif`. Existing clean-export filenames are also preserved; their parent directories follow the new layout. Source files outside a project are not silently renamed or relocated. The shared Studio cache keeps its existing configured location; `99_Cache` is the project-local cache.

## Scientific comparison

The same deterministic two-month synthetic fixture was run through all four real worker routes using the previous hardened ZIP and this revision under the same QGIS Python stack. Both complete Stage 3 runs used the production scientific pipeline, including its model tuning and ensemble selection.

| Comparison | Result |
|---|---|
| Scientific output inventory | 68 files on each side; identical phase/scene-normalized filenames; none missing or added |
| GeoTIFFs | 9 of 9 have exactly equal values, CRS, transform, shape, nodata and masks |
| Scientific CSV tables | 10 of 10 have exactly equal parsed rows and values |
| Computational AST checks | All 20 checks pass against the supplied original audited archive, with explicit normalization only for documented security, metadata and directory-routing changes |
| Public registration/version/citations/authentication | Original provider, metadata, citation files and authentication sources remain byte-identical |

The evidence includes every comparison result and the normalization script. Directory/schema/provenance paths necessarily differ; numerical calculations, defaults, scientific labels and filenames do not. Exact equality on this fixture supports regression preservation but does not validate scientific accuracy for a study area.

The comparator initially treated matching NaN nodata metadata as unequal and then encountered a NumPy boolean JSON serialization issue. Those were corrected in the test script; production scientific code was not changed to satisfy the comparison.

## Executed target-runtime checks

Environment: QGIS 4.0.2-Norrköping, Python 3.12.13, Qt 6.11.0, scikit-learn 1.9.0, NumPy 2.4.4, GDAL 3.12.4, rasterio 1.5.0 and defusedxml 0.7.1. Tests used disposable workspace directories and isolated offscreen QGIS settings. The application was imported from the candidate package source; the final ZIP layout/integrity is checked separately.

- **36 security/regression tests passed**, including optimized `python -O`: checkpoint rejection/recompute, Pause/Resume/Cancel controller behavior, interpreter/script/environment validation, XML, HTTPS/redirects, explicit urllib proxy isolation and strict tidal extraction cases.
- **17 layout/legacy tests passed**: marker pinning, dynamic scene paths, new/legacy input and result paths, report routing, cache reuse, containment, folder indexing, Reset/rollback, interrupted Reset recovery and protocol backups preserving phase/scene relative paths.
- **Four real worker routes passed on both packages**: ATL decoding, mask/control intake, depth preview and complete two-month scientific processing.
- **Phase 04 and Phase 05 passed**: actual Mean Shift/GPR correction, validation report generation, figures, tables and finalization under the new roots. The controls were synthetic observations reused from the fixture, not an independent validation dataset.
- **Export passed**: Materials, all five phases, study-area GeoPackage, reference CSV and report location. All **53 HTML report image references resolve** after the report/figure directory split. The 3D seabed PNG is inside Figures.
- **Studio reopening passed** for a saved new-layout project and a saved unmarked legacy GUI project using real Window loading code, with only the file chooser mocked. No error messages were produced and no layout marker was added to the legacy project.
- **The user's existing project was inspected read-only** at its original location. Its accepted inputs and one monthly record passed intake checks, it remained layout 1, its original combined-map path was retained, no marker was created, and checked project JSON/map hashes were unchanged.

These are offscreen integration checks, not a claim that every interactive map backend, live account flow or all 15 tools were manually exercised in this revision. The supplied Antigravity handoff requests those remaining checks.

## Independent review follow-up

The supplied Antigravity evidence for the previous ZIP reported 14 of 15 public tools executed, 233 matching GeoTIFFs, 43 matching CSVs, four real workers and QGIS 4 UI checks. The live SlideRule download was not run because it requires user-entered GitHub authentication, and the offscreen map used the QGIS canvas backend rather than QtWebEngine. These are reviewer-reported results, distinct from the directly executed checks above.

The reviewer confirmed that the pinned NASA archive contains both ASCII `.d` and NetCDF `.nc` constituents. The earlier suspected format mismatch is resolved by that archive inspection; no datum conversion or model formula was invented or changed.

Two follow-up fixes are included:

1. `open_https()` now explicitly supplies `ProxyHandler({})`, matching the requests transport's policy of ignoring inherited proxy credentials/settings. URL allowlists, redirect validation and normal TLS certificate verification remain in force. A regression test verifies that a bogus inherited HTTPS proxy is not used.
2. Tidal Toolbox extraction selects only expected regular files inside `grids_oceantide_netcdf`, rejects duplicate/traversal/link/incomplete entries, stages the complete set before installation and raises a clear processing error on failure. It no longer logs an extraction warning and continues as if installation succeeded. The pinned archive hash and the scientific reader/calculation methods are unchanged.

Some early reviewer network probes used incorrect function names/arguments and yielded ImportError/TypeError. They were not accepted as proof of URL rejection. This revision's regression suite calls the real `read_raster_into_grid` signature and verifies that a forbidden HTTP URL raises ValueError before native raster I/O.

## Security scan results

The full Bandit scan remains **167 before hardening versus 146 in this revision**: no high findings, and four medium findings reduced to zero. The remaining default findings are 136 B110, two B112, four reviewed B404 worker imports and four reviewed B603 worker launches. With `--ignore-nosec`, totals remain **181 versus 156**. The raw reports are included; no new scanner suppression was added.

detect-secrets remains **10 findings in four files**, including the nine documented integrity/citation false positives and the unchanged compiled RTL WebAssembly pattern. The integrity manifest, scientific citation identifiers and pinned archive checksum are retained. See the original [Security audit](Security_Audit.md) for classification, and the evidence for final rerun JSON.

## Remaining review and limits

Use the accompanying Antigravity prompt to install the new ZIP in a disposable QGIS profile and repeat interactive new/legacy project operations, old-project exports, Reset/recovery, real-job pause/reopen/resume/cancel, multiple-month source mapping, all public tools and map backends. Live GitHub/SlideRule authentication requires user-operated credential entry. Native GDAL/libcurl and Qt networking still have their own redirect/TLS behavior outside the Python transport hooks.

There is no automatic migration of older projects, no silent rebase of absolute source paths after moving a project, and no change to established external-input snapshot policies. Keep projects and their recorded source files in place, or use a deliberate tested relocation process. Cache checkpoints are preserved according to each project's pinned layout; fitted estimators that are unsafe to deserialize are still recomputed after restart.

The evidence package contains the complete source patch, file hashes, raw security scans, test sources/logs, numerical comparison, offscreen integration results and read-only compatibility result. It contains no user datasets or credentials.
