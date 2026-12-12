# Troubleshooting

| Symptom | Check | Action |
|---|---|---|
| Provider or tool missing | Dependency/import diagnostic and QGIS version | Enable the plugin, resolve the named missing/incompatible package in bundled QGIS Python, then restart/recheck. |
| defusedxml missing | Dependency checker | Use the focused install command in Installation; preserve the bundled scientific stack. |
| No imagery matches | AOI, date, platform, cloud, coverage and scene count | Inspect the search log and source coverage. Adjust scientifically justified constraints. |
| TLS/certificate error | Host certificate chain, proxy and native GDAL network settings | Correct the environment/service certificate configuration; keep TLS verification enabled. |
| SlideRule access fails | GitHub connection status, expiry and service response | Reconnect using the supported auth flow. Do not include tokens in a shared log. |
| No valid reference samples | CRS/overlap, field, sign, NoData, masks and point eligibility counts | Inspect each count and the actual point/raster alignment before changing filtering. |
| Phase 02 refuses input | Fewer than 20 usable candidates or wrong sampled bands | Correct inputs/mapping; inspect whether the supplied stack's bands match the intended ratio. |
| Modelling refuses input | Fewer than 10 valid samples or failed spatial/model/search prerequisites | Review the eligible model-input set and named error. Do not interpret an empty benchmark as a completed fit. |
| All models unavailable/failed | Library checks and per-model exclusion messages | Select compatible installed families or resolve the named dependency/search error. |
| Positive-down depths disappear | REMOVE_POSITIVES and target convention | Align the sign convention and cleaning settings before rerunning. |
| Sharp or stair-stepped map edge | Valid-data mask and raw/median/final products | Median smoothing does not expand the valid footprint; inspect values and the recorded kernel/slope settings. |
| Correction refuses controls | Valid pair count, baseline acceptance and datum/field confirmation | Recheck overlap, units and source selection; Studio requires at least five valid pairs. |
| Correction differs away from controls | Control distribution and spatial extrapolation | Inspect residual surface and independent assessment rather than assuming improvement everywhere. |
| Validation unexpectedly uses training observations | External layer absent or fewer than five usable pairs | Read the log and identify evaluation roles correctly; supply suitable independent support if available. |
| Spatial error After result invalid | Grid shape, affine transform and CRS | Align before/after rasters before this tool; the after branch assumes the before grid. |
| Coastal Dynamics finds wrong/no maps | Year-folder naming and discovered map list | Use one clear intended depth map per year and verify discovery messages. |
| Change raster has no retained changes | Noise floor, depth factor, maximum depth, common support and opening | Inspect the numerical settings and eligible area. Zero is different from NoData. |
| Missing uncertainty/Excel/plot product | Optional-branch warnings | Check the primary result separately and resolve the specific optional failure. |
| Shapefile field name shortened | DBF field-name/width limits | Inspect actual exported fields; keep all sidecar files. Use supported formats appropriately. |
| Report images missing | Relative paths and export contents | Keep figures/tables beside the report in the produced structure and use the supported export flow. |
| Resume recomputes a fit | Input identity and safe checkpoint type | Keep matching inputs and checkpoints; recomputation of unsupported fitted objects is expected. |
| Old project has missing/stale outputs | Saved references, moved files and Reset state | Restore the original supported folder arrangement or review/recreate dependent products. |
| Project opening reports incomplete point data | Saved coordinate/confidence/count metadata | Re-import/download and save a valid point selection; do not fabricate missing scientific values. |

For a support report, provide the tool ID, public version, QGIS/dependency diagnostic, parameter names/settings and the relevant sanitized error text. Input data, private paths and authentication secrets are not needed for a general documentation or interface question.
