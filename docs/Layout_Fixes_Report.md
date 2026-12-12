# Public v9.0 output-layout review fixes

Date: 2026-12-12 (Africa/Cairo).

This addendum follows the supplied Antigravity review of Organized_Outputs (SHA256 520a8ec38238b7467cb769624d23f17d251b41c6ee840fdb0c5b3d02ddfea791). Previous archives are preserved. The release remains public v9.0 with 15 tools and QGIS 4.x bundled Python 3.12.

## Step 2 imagery Reset

The previous v2 Reset plan omitted Phase_01_Preprocessing/Monthly_Composites and Imported_Composites. Both logical imagery subdirectories are now included in OWNED[2], using the existing layout resolver. Nested roots are deduplicated before staging: legacy projects stage their Materials/Imagery parent once, while v2 projects stage the three separate physical roots. Existing transactional commit, rollback and interrupted-reset recovery apply to these paths. Unrelated materials, OSW/water products and external source imagery are preserved.

## Project restoration

Restoring saved calendar dates now blocks date-change signals until restoration completes. Point selection safely handles absent coordinate/confidence arrays. Nonempty saved point metadata must provide a list of longitude and latitude values, an integer count, and a confidence list for ICESat-2. Invalid metadata is refused with a clear error before project UI state changes; re-import/download the points to repair such a project. InSitu points do not require confidence. Valid legacy projects retain their paths and do not receive a layout marker.

## Verification and scope

Twelve targeted tests passed in QGIS 4.0.2 / Python 3.12.13: reproduction of the previous omission; v2 commit, rollback and interrupted recovery; legacy parent/child deduplication and recovery; preservation of unrelated files; incomplete metadata refusal; valid restoration without calendar callbacks; and exact comparison of valid ICESat-2/InSitu selection against the previous implementation.

The final candidate also passed 36 security tests, the same 36 under Python -O, 17 layout tests, and all 20 scientific source comparison checks. Only reset_store.py and studio_widget.py changed among Python files relative to Organized_Outputs. No scientific source, calculation, default, output filename, authentication source or provider registration changed in this correction.

Bandit 1.9.4: original supplied archive 167 findings versus final 146 (all low); --ignore-nosec 181 versus 156; medium 4 versus 0; high 0. detect-secrets 1.5.0 offline --all-files --no-verify: 10 versus 10 retained findings. The supplied nine integrity/citation false positives remain documented in Security_Audit.md, plus the unchanged vendor JavaScript AWS-pattern finding. No scan suppression or hash/citation alteration was added. Raw final scans are included in the evidence ZIP.

The earlier two-month worker comparison (68 matching scientific filenames, 9 exactly matching GeoTIFFs and 10 exactly matching CSVs) is historical evidence, not rerun for this UI/reset-only correction. The supplied independent review additionally reports successful lifecycle/export, Pause/Resume/Cancel, legacy reopening, and direct Sentinel/GDAL network checks. These reviewer claims are distinguished from this correction's locally executed tests.

Live GitHub/SlideRule authentication, interactive QtWebEngine rendering, real satellite downloads and a full scientific workflow were not rerun for this correction. Interactive credential entry remains a manual review step. No TLS bypass or installed QGIS environment modification was used.
