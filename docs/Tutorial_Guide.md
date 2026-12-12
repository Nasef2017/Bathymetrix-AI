# Tutorial — build your first SDB map

This text-only guide uses the real plugin workflow. Start with a small clear-water area and a few suitable images. No example data are bundled.

## 1. Set up

Install QGIS 4.x and the plugin ZIP. Open **Plugins > Bathymetrix-AI > Check libraries**. Install only missing compatible libraries using the QGIS environment, then restart and recheck. Choose a writable project folder with enough free disk space. See [compatibility](Compatibility.md).

Prepare a polygon (Shapefile or GeoJSON), surface-reflectance imagery and depth points with coordinate system, vertical datum and depth units recorded. For an independent accuracy check, reserve separate soundings not used in training or correction.

## 2. Run Studio

1. Click **Bathymetrix-AI Studio**. Create or open a project; select the language and storage location. The map uses online OSM data when available.
2. **Study area:** draw or import a polygon covering the target shallow-water region. Check the extent and processing CRS.
3. **Water clarity:** select the study period and review Kd490 month rankings and valid coverage. Use the available imagery controls for your chosen periods.
4. **Imagery:** search or import compatible images/composites. Check cloud, extent, bands and reflectance scaling. Accept only suitable period composites.
5. **Reference points:** import local bathymetric points, or click the connection status in the header and authenticate with GitHub for SlideRule downloads. Check point quality, coverage and vertical datum before accepting.
6. **Shallow water:** generate masks and review the optical shallow-water boundary. Exclude unreliable deep or land areas; confirm the accepted mask.
7. **Processing:** inspect the existing parameters, start the job and watch the Process Log. Use Pause where supported; wait for the actual Paused state before resuming or cancelling. Some library operations cannot pause immediately. See [Pause and Resume](Studio_Guide.md#pause-resume-and-cancel) for checkpoint and reopening limits. Studio processes accepted periods and uses pixel-wise Median fusion. It does not apply sunglint correction.
8. **Control points:** use optional spatial correction if you have suitable controls. Keep validation observations separate.
9. **Reports & validation:** import independent soundings, check spatial support and datum, inspect RMSE, R², bias, MAE and wMAPE where available. Export the map, plots and report. Save source metadata and settings for reproducibility.

## 3. Run the Toolbox instead

Open Processing Toolbox > Bathymetrix-AI. Use **SDB Single-Scene Masterflow** for one image, **SDB SpatioSpectral Masterflow** for multiple scenes over the same area, or **SDB Spatiotemporal Masterflow** for a multi-year workflow. Provide the imagery, reference points, appropriate depth field, output folder and tool-specific inputs. Use the tool help for exact parameter definitions. The five standalone phases can also be run in order. Do not assume Studio and Toolbox settings are identical.

## 4. Check your result

Load the exported GeoTIFF in QGIS. Check its CRS, depth units, NoData mask and depth sign. Compare against independent soundings and inspect residuals and gaps. Do not use unvalidated SDB for navigation or certified survey work.

If online tiles fail, check connectivity and attribution; local tools do not need a basemap. If a tool fails, open Check libraries and copy the diagnostic report into an issue. Do not post access tokens or private data.
