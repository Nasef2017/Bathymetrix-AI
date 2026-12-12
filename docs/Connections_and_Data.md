# Connections and data — v9.0

## SlideRule connection

Click **Connected** or **Not Connected** at the top right to manage the shared SlideRule session.

GitHub sign-in is for SlideRule data requests. Local training does not need GitHub. A green status means the session is valid; check download results and point counts separately.

## Sources

| Source | Use |
|---|---|
| NOAA VIIRS Kd490 | Rank months by valid area-weighted values in the study area. |
| Sentinel-2 / Landsat SR | Supply image bands for modelling. |
| Planetary Computer / Earth Search | Find and access image assets. |
| ICESat-2 ATL24 / SlideRule | Supply reference seabed points. |
| Imported survey | Supply training, correction or validation points, depending on the selected role. |
| OpenStreetMap / OpenFreeMap | Display the basemap and labels. |

Keep each source's version, dates, CRS and height datum. ICESat-2 confidence is not a height error in metres.

The native vector map supports label languages without WebGL. Online tiles still need internet access.

See [Key References](Key_References.md) for source citations and [SlideRule sign-in](SlideRule_Authentication_Guide.md) for connection details.
