# Key References

Cite the software, methods and data you used. Record software and dataset versions, the data subset and access date.

See [How to Cite](How_to_Cite.md) and [workflow differences](Protocol_Differences.md).

## Primary methodology

### Nasef et al. (2026)

Nasef, Mohamed Aly; Poursanidis, Dimitris; Alevizos, Evangelos; Soliman, Akram (2026). Multi-Temporal Sentinel-2/ICESat-2 Bathymetry Using Post-Inversion Aggregation and Spatial Residual Correction. Remote Sensing, 18(23), 4182. https://doi.org/10.3390/rs18234182

**Used in:** Scientific background for the Studio protocol. See the workflow differences guide for current settings.

### Nasef (2026)

Nasef, Mohamed Aly (2026). Bathymetrix-AI: Satellite-Derived Bathymetry Toolkit & Native Studio. https://github.com/Nasef2017/Bathymetrix-AI

**Used in:** Cite the installed Bathymetrix-AI version separately from the methodology paper.

## Data and acquisition

### Magruder et al. (2026)

Magruder, L.; Parrish, C.; Perry, J.; Swinski, J. P.; Holwill, M.; To, A.; Kief, K. (2026). Ice, Cloud and Land Elevation Satellite-2 (ICESat-2) Project Algorithm Theoretical Basis Document (ATBD) for Coastal and Nearshore Along-track Bathymetry Product (ATL24), Version 3. NASA. https://doi.org/10.5067/IGJIEYRO2NEX

**Used in:** ATL24 Version 3 classification, refraction correction and uncertainty.

### Parrish et al. (2025)

Parrish, Christopher E.; Magruder, Lori A.; Perry, Jeff; Holwill, Matthew; Swinski, J. P.; Kief, Keana (2025). Analysis and Accuracy Assessment of a New Global Nearshore ICESat‐2 Bathymetric Data Product. Earth and Space Science, 12(8), e2025EA004391. https://doi.org/10.1029/2025EA004391

**Used in:** Accuracy assessment of an earlier ATL24 release; not a validation of Version 3.

### Shean et al. (2023)

Shean, David; Swinski, J. P.; Smith, Ben; Sutterley, Tyler; Henderson, Scott; Ugarte, Carlos; Lidwa, Eric; Neumann, Thomas (2023). SlideRule: Enabling rapid, scalable, open science for the NASA ICESat-2 mission and beyond. https://doi.org/10.21105/joss.04982

**Used in:** ICESat-2 data access through SlideRule Earth.

### Magruder et al. (2026)

Magruder, L. A.; Parrish, C.; Perry, J.; Swinski, J. P.; Holwill, M.; To, A.; Kief, K. (2026). ATLAS/ICESat-2 L3A Along Track Coastal and Nearshore Bathymetry, Version 3. https://nsidc.org/data/atl24/versions/3

**Used in:** ATL24 Version 3 data citation. Use it only for that product version.

### Copernicus / ESA (n.d.)

Copernicus / ESA (n.d.). Sentinel-2 products and processing levels. https://sentiwiki.copernicus.eu/web/s2-products

**Used in:** Sentinel-2 Level-2A products, scaling and band information.

### USGS (n.d.)

USGS (n.d.). Landsat Collection 2 Surface Reflectance. https://www.usgs.gov/landsat-missions/landsat-collection-2-surface-reflectance

**Used in:** Landsat Collection 2 surface-reflectance products.

### NOAA STAR / OceanWatch (n.d.)

NOAA STAR / OceanWatch (n.d.). Kd490, NPP VIIRS - CoastWatch - Monthly, 2012-present. https://oceanwatch.pifsc.noaa.gov/erddap/info/noaa_snpp_kd490_monthly/index.html

**Used in:** Monthly NOAA VIIRS Kd490 data used for water-clarity ranking.

### Element 84 (n.d.)

Element 84 (n.d.). Earth Search. https://github.com/Element84/earth-search

**Used in:** STAC image discovery and source metadata.

### Microsoft Planetary Computer (n.d.)

Microsoft Planetary Computer (n.d.). Shared Access Signatures. https://planetarycomputer.microsoft.com/docs/concepts/sas/

**Used in:** Signed access to Planetary Computer image assets.

## Image preparation and quality

### Stumpf et al. (2003)

Stumpf, Richard P.; Holderied, Kristine; Sinclair, Mark (2003). Determination of water depth with high‐resolution satellite imagery over variable bottom types. Limnology and Oceanography, 48(1part2), 547-556. https://doi.org/10.4319/lo.2003.48.1_part_2.0547

**Used in:** Log-ratio bathymetry background.

### Hedley et al. (2005)

Hedley, J. D.; Harborne, A. R.; Mumby, P. J. (2005). Technical note: Simple and robust removal of sun glint for mapping shallow‐water benthos. International Journal of Remote Sensing, 26(10), 2107-2112. https://doi.org/10.1080/01431160500034086

**Used in:** Toolbox sunglint correction. Disabled in current Studio.

### McFEETERS (1996)

McFEETERS, S. K. (1996). The use of the Normalized Difference Water Index (NDWI) in the delineation of open water features. International Journal of Remote Sensing, 17(7), 1425-1432. https://doi.org/10.1080/01431169608948714

**Used in:** NDWI for water masking and spectral features.

### Xu (2006)

Xu, Hanqiu (2006). Modification of normalised difference water index (NDWI) to enhance open water features in remotely sensed imagery. International Journal of Remote Sensing, 27(14), 3025-3033. https://doi.org/10.1080/01431160600589179

**Used in:** MNDWI in water-masking tools; not an extra Studio log18 predictor.

### Otsu (1979)

Otsu, Nobuyuki (1979). A Threshold Selection Method from Gray-Level Histograms. IEEE Transactions on Systems, Man, and Cybernetics, 9(1), 62-66. https://doi.org/10.1109/TSMC.1979.4310076

**Used in:** Histogram thresholding in water and shallow-water masks.

### Fischler et al. (1981)

Fischler, Martin A.; Bolles, Robert C. (1981). Random sample consensus. Communications of the ACM, 24(6), 381-395. https://doi.org/10.1145/358669.358692

**Used in:** RANSAC for robust point and feature analysis.

### Huber (1964)

Huber, Peter J. (1964). Robust Estimation of a Location Parameter. The Annals of Mathematical Statistics, 35(1), 73-101. https://doi.org/10.1214/aoms/1177703732

**Used in:** Robust-estimation background for Huber point screening.

## Models and selection

### Breiman (2001)

Breiman, Leo (2001). Random Forests. Machine Learning, 45(1), 5-32. https://doi.org/10.1023/A:1010933404324

**Used in:** Random Forest model.

### Pedregosa et al. (2011)

Pedregosa, F.; et al. (2011). Scikit-learn: Machine Learning in Python. Journal of Machine Learning Research, 12, 2825–2830. https://jmlr.org/papers/v12/pedregosa11a.html

**Used in:** Scikit-learn models, model selection and metrics.

## Spatial correction and validation

### Alevizos (2020)

Alevizos, Evangelos (2020). A Combined Machine Learning and Residual Analysis Approach for Improved Retrieval of Shallow Bathymetry from Hyperspectral Imagery and Sparse Ground Truth Data. Remote Sensing, 12(21), 3489. https://doi.org/10.3390/rs12213489

**Used in:** Residual-analysis background for spatial refinement.

### Roberts et al. (2017)

Roberts, David R.; Bahn, Volker; Ciuti, Simone; Boyce, Mark S.; Elith, Jane; Guillera‐Arroita, Gurutzeta; Hauenstein, Severin; Lahoz‐Monfort, José J.; Schröder, Boris; Thuiller, Wilfried; Warton, David I.; Wintle, Brendan A.; Hartig, Florian; Dormann, Carsten F. (2017). Cross‐validation strategies for data with temporal, spatial, hierarchical, or phylogenetic structure. Ecography, 40(8), 913-929. https://doi.org/10.1111/ecog.02881

**Used in:** Spatial cross-validation background.

### Lyard et al. (2021)

Lyard, Florent H.; Allain, Damien J.; Cancet, Mathilde; Carrère, Loren; Picot, Nicolas (2021). FES2014 global ocean tide atlas: design and performance. Ocean Science, 17(3), 615-649. https://doi.org/10.5194/os-17-615-2021

**Used in:** FES2014 source for the optional Toolbox tidal-datum tool.

### Rasmussen et al. (2006)

Rasmussen, Carl Edward; Williams, Christopher K. I. (2006). Gaussian Processes for Machine Learning. MIT Press. https://gaussianprocess.org/gpml/

**Used in:** Gaussian-process regression and residual-correction background.

### NASA GSFC (n.d.)

NASA GSFC (n.d.). Ocean Tide Models. https://earth.gsfc.nasa.gov/geo/data/ocean-tide-models

**Used in:** GOT tide-model source for the optional Toolbox tidal-datum tool.

### International Hydrographic Organization (2024)

International Hydrographic Organization (2024). Satellite-Derived Bathymetry Best Practice Guide, B-13, edition 1.0.0. https://iho.int/uploads/user/pubs/bathy/B_13_Ed100_032024.pdf

**Used in:** SDB good practice and limitations.

### International Hydrographic Organization (n.d.)

International Hydrographic Organization (n.d.). IHO Standards for Hydrographic Surveys, S-44. https://iho.int/en/standards-and-specifications

**Used in:** Hydrographic standards used for vertical-error comparisons. Record the edition used.

### Wheaton et al. (2010)

Wheaton, Joseph M.; Brasington, James; Darby, Stephen E.; Sear, David A. (2010). Accounting for uncertainty in DEMs from repeat topographic surveys: improved sediment budgets. Earth Surface Processes and Landforms, 35(2), 136–156. https://doi.org/10.1002/esp.1886

**Used in:** Uncertainty-aware change detection and sediment-budget background for Coastal Dynamics.

## Software and connections

### QGIS Development Team (n.d.)

QGIS Development Team (n.d.). QGIS Geographic Information System. https://qgis.org/

**Used in:** Native map display, layers and Processing tools.

### SlideRule Earth (n.d.)

SlideRule Earth (n.d.). SlideRule Authenticator API. https://docs.slideruleearth.io/_static/openapi/authenticator.html

**Used in:** SlideRule sign-in through GitHub and service-session management.

### OpenStreetMap contributors (n.d.)

OpenStreetMap contributors (n.d.). OpenStreetMap copyright and attribution. https://www.openstreetmap.org/copyright

**Used in:** Basemap data attribution.

### OpenFreeMap (n.d.)

OpenFreeMap (n.d.). OpenFreeMap documentation. https://openfreemap.org/docs/

**Used in:** Vector basemap tiles.
