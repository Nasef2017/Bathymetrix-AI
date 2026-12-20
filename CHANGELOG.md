# Changelog

## 9.0.1 — 20 December 2026
- Normalize STAC `intersects` Polygon/MultiPolygon rings to RFC 7946 counter-clockwise winding order before imagery search.
- Add per-month and summary STAC search diagnostics (catalog matches, >95% ROI coverage kept, partial/unknown footprint exclusions, and Landsat platform skips) plus empty-result tips.
- Add Studio SceneBrowser diagnostics (`Loaded`, `Shown`, `Hidden by cloud`, `Unknown cloud`, and `Hidden by column filters`) with consistent summary updates and hints to raise the cloud slider or clear filters when results are hidden.

### Public v9.0 maintenance — 12 December 2026
- Approved phase-first project folders with legacy-project compatibility; scientific filenames and calculations preserved.
- Reports/figures/tables routed consistently, with updated Reset/recovery, cache and folder guide paths.
- Explicitly disable urllib environment proxies and fail clearly on invalid NASA NetCDF extraction.

## 9.0
- Expanded public description and user documentation; clarified capabilities, execution controls and key references.
- Target QGIS 4.x using its bundled Python and Qt6.
- Restore the original QGIS map, dock visibility and widths when leaving Studio or unloading the plugin.
- Improve isolated worker communication on Windows with retries for transient file-access errors and safer temporary-file cleanup.
- Retain the public tools, offline guide and library diagnostics.

- Guided Studio with native map, language selection, project storage and eight workflow steps.
- Public Processing Toolbox retained, including the three Masterflows and standalone tools.
- Shared SlideRule authentication, cooperative execution controls and offline documentation.
- Library report includes Studio dependencies and safer QGIS Python guidance.
- Concise user guides and references; release archive excludes local runtime files and development material.

## 8.2
- SlideRule authentication, ICESat-2 vertical datum alignment and spatial error maps.
- Expanded temporal scenario comparison in the public post-fusion tool; dependency diagnostics and reproducibility metadata.

## 8.0
- STAC imagery download and temporal composites; expanded Sentinel-2 and Landsat data access.

## Earlier releases
See the [official release history](https://github.com/Nasef2017/Bathymetrix-AI/releases).
