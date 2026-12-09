# References

This document records the main references used to design the EOT20 Tide GRIB Generator prototype.

## 1. EOT20 paper

**Hart-Davis, M. G., Piccioni, G., Dettmering, D., Schwatke, C., Passaro, M., and Seitz, F. (2021).**  
**EOT20: a global ocean tide model from multi-mission satellite altimetry.**  
*Earth System Science Data*, 13, 3869–3884.  
DOI: `10.5194/essd-13-3869-2021`

URL:

```text
https://essd.copernicus.org/articles/13/3869/2021/
```

Why it matters:

- Defines EOT20 as a global empirical ocean tide model.
- Explains that EOT20 is derived from multi-mission satellite altimetry.
- States that amplitudes and phases of 17 tidal constituents are provided on a global 0.125° grid.
- Provides methodological background: residual tidal analysis, FES2014 as reference model, validation with tide gauges and ocean bottom pressure data.
- Clarifies that EOT20 provides harmonic constituent information, not an operational time-stepped forecast product.

Key design implication:

```text
EOT20 should be treated as a harmonic tide model.
To produce time-stepped tide height fields, we must calculate tide height from amplitude/phase constituents for each valid time.
```

## 2. EOT20 data record

**Hart-Davis, M., Piccioni, G., Dettmering, D., Schwatke, C., Passaro, M., and Seitz, F. (2021).**  
**EOT20 - A global Empirical Ocean Tide model from multi-mission satellite altimetry.**  
SEANOE data set.  
DOI: `10.17882/79489`

URL:

```text
https://www.seanoe.org/data/00683/79489/
```

Why it matters:

- This is the actual EOT20 data access point.
- Provides the ocean and load tide model data.
- The model is based on residual tidal analysis of multi-mission altimetry data.
- The data record is the practical input source for the conversion module.

Key design implication:

```text
The converter should accept EOT20 NetCDF/model files as source input.
```

## 3. Harmonic tide prediction concept

A tide model such as EOT20 provides tidal harmonic constants. In simplified form, tide height at a time can be represented as a sum over constituents:

```text
tide_height(t, lat, lon)
= Σ A_i(lat, lon) * cos(ω_i * t + phase_term_i(lat, lon))
```

Where:

- `A_i` is amplitude for constituent `i`
- `ω_i` is the constituent angular speed
- `phase_term_i` depends on the model convention
- real production-grade calculation may require astronomical arguments and nodal corrections

Why it matters:

- The converter cannot simply repackage EOT20 as GRIB2.
- It must first synthesize time-dependent tide height fields from harmonic constants.

Key design implication:

```text
The module should include an explicit validation step for phase convention and units.
```

## 4. pyTMD

**pyTMD: Python-based tidal prediction software**

Documentation:

```text
https://pytmd.readthedocs.io/
```

Example notebook:

```text
https://pytmd.readthedocs.io/en/latest/notebooks/Plot-Tide-Forecasts.html
```

GitHub:

```text
https://github.com/pyTMD/pyTMD
```

Why it matters:

- pyTMD is a Python library for tidal prediction and tide model handling.
- The documentation describes extracting tidal harmonic constants and predicting tidal values.
- It is a useful reference or possible replacement for hand-coded harmonic prediction.

Key design implication:

```text
The current prototype uses a simplified harmonic sum.
For production-grade results, pyTMD-based prediction should be considered.
```

## 5. ecCodes / eccodes-python

**ECMWF ecCodes**

Documentation:

```text
https://sites.ecmwf.int/docs/eccodes/
```

Python interface:

```text
https://github.com/ecmwf/eccodes-python
```

Why it matters:

- ecCodes is the standard ECMWF library for encoding and decoding GRIB and BUFR messages.
- eccodes-python provides Python bindings.
- The conversion module uses ecCodes concepts to write GRIB2 messages from computed tide fields.

Key design implication:

```text
GRIB2 output should be treated as a separate encoding step after NetCDF verification.
```

## 6. WMO GRIB2 parameter tables

WMO Codes Registry:

```text
https://codes.wmo.int/grib2/codeflag/4.2
```

Example oceanographic surface property entry:

```text
https://codes.wmo.int/grib2/codeflag/4.2/10-3-1
```

NCEP GRIB2 table mirror for discipline 10, category 3:

```text
https://www.nco.ncep.noaa.gov/pmb/docs/grib2/grib2_doc/grib2_table4-2-10-3.shtml
```

Why it matters:

- GRIB2 requires discipline/category/parameter metadata.
- Oceanographic products are under discipline 10.
- There may not be a universally clean standard parameter for “EOT20-derived astronomical tide height”.
- Local parameter usage may be necessary unless a suitable standard parameter is chosen.

Key design implication:

```text
The GRIB2 file should be accompanied by external metadata JSON.
The variable should be clearly documented as tidal_elevation or astronomical_tide_height.
```

## 7. Project-specific design assumptions

This prototype was designed around the following operational assumptions:

```text
grid: 0.25° regular latitude-longitude
Ni: 1440
Nj: 721
steps: f000 to f120
interval: 3 hours
duration: 5 days
source: EOT20 harmonic tide model
output variable: tidal_elevation
unit: meters
primary format: NetCDF for verification
delivery format: GRIB2
```

## 8. Suggested citation text

For documentation or README use:

```text
This product is generated from EOT20 tidal harmonic constituents.
EOT20 is a global empirical ocean tide model derived from multi-mission satellite altimetry and provides amplitude and phase information for 17 tidal constituents on a global 0.125° grid.
The generated files provide astronomical tide height on a 0.25° regular latitude-longitude grid.
```

## 9. Suggested external disclaimer

```text
This product provides astronomical tide height calculated from EOT20 tidal harmonic constituents.
It does not include storm surge, meteorological water level, wave height, wind setup, river discharge, or observed sea level anomaly.
Users requiring safety-critical navigation, port operation, or under-keel clearance decisions should validate the product against authoritative local tide data.
```
