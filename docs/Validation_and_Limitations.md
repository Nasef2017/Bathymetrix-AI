# Validation and limitations

SDB accuracy varies with water clarity, depth, seabed reflectance and reference coverage. Use independent measurements on a consistent datum and check the valid spatial support. Keep training, correction and validation observations separate.

Internal model scores, win rates and composite scores are not accuracy percentages. Prediction variability is not necessarily validated uncertainty. An IHO S-44 vertical-error comparison is not full survey certification. Do not rely on unvalidated SDB for navigation.

See [IHO B-13](https://iho.int/uploads/user/pubs/bathy/B_13_Ed100_032024.pdf) and [Nasef et al. (2026)](https://doi.org/10.3390/rs18234182). Software verification status is documented in [Compatibility](Compatibility.md).


## Check the result, not only the score

- Compare final depth raster and approved OSW mask in QGIS; inspect gaps, edges, isolated anomalies and the depth distribution.
- Match datum, CRS, units, sign convention and acquisition period. Where seabed change is possible, temporal differences between survey and imagery can contribute to residuals.
- Use separate points for model training, spatial correction and independent evaluation. The current Studio filters and selects features before the spatial split, so internal model scores have methodological limitations.
- Read the RMSE, MAE, Bias, wMAPE and R² together with valid sample count and depth range. Inspect scatter, residual and histogram plots where available. Evaluate alternative maps on common valid observations when possible.
- Treat depth change and volume estimates with caution: differences between maps can include datum shifts, model error, sampling differences and real morphological change. A change threshold or MSI is not proof of real physical change.
- IHO S-44 TVU comparisons assess a selected vertical criterion; they do not establish full compliance, survey coverage or navigation safety.

Keep source data, masks, settings, software version, validation points, correction controls and reports for reproducibility.

## Vertical datum checklist

Use a single vertical reference, numeric quantity and sign convention for the prediction and independent observations. Toolbox predictions inherit the selected training target; Studio EGM2008 tags do not establish that imported local MSL points have undergone a geoid transformation. Verify conversion provenance, reference fields and units before interpreting RMSE, Bias or morphological change. See the [complete outputs guide](../Outputs_Description.md).
