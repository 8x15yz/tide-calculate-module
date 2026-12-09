# EOT20 Tide Calculate Module

Generates global **astronomical tide height** fields from the [EOT20](https://www.seanoe.org/data/00683/79489/) ocean tide model and, optionally, uploads them to S3 and registers metadata in MongoDB.

EOT20 provides harmonic constants (amplitude and phase) for 17 tidal constituents. It is not a time series. This module sums those constituents to compute tide height at each requested time, then writes the result as a 0.25° global NetCDF grid.

> **Astronomical tide only.** The output does not include storm surge, meteorological water level, waves, wind setup, river discharge, or observed sea level anomaly.

## Output

| Item | Value |
|---|---|
| Variable | `tidal_elevation` (m, float32) |
| Grid | 0.25° regular lat/lon, 1440 × 721 |
| Time step | 3 h (00Z, 03Z, …, 21Z), 8 files per day |
| Format | NetCDF4 (CF-1.8, zlib); GRIB2 optional |
| File name | `tidal_elevation_{YYYYMMDD}_{HH}Z.nc` |

## Repository structure

```text
.
├── generate_eot20_tide.py     # Copy used by tide_pipeline.py (same as src/)
├── tide_pipeline.py           # Generate → S3 upload → MongoDB metadata
├── tide_cleanup.py            # Delete one day's data from S3 and MongoDB
├── metadata.example.json
├── requirements.txt
├── src/
│   ├── generate_eot20_tide.py # Core: tide field generation
│   ├── inspect_eot20_files.py # Inspect EOT20 NetCDF structure
│   ├── validate_phase.py      # Validate raw EOT20 (0.125°) against NOAA
│   ├── validate_output.py     # Validate generated files (0.25°) against NOAA
│   ├── validate_pytmd.py      # Compare against pyTMD
│   └── validate_tide.py       # Sanity checks at known locations
└── docs/
    ├── METHOD.md
    ├── PRODUCT_SPEC.md
    ├── REFERENCES.md
    └── development_log.md
```

## Setup

### 1. Install dependencies

```bash
pip install -r requirements.txt
pip install boto3 pymongo requests   # pipeline and validation scripts
pip install pyTMD                    # only for validate_pytmd.py
```

`eccodes` is required only when writing GRIB2.

### 2. Download EOT20 data

The EOT20 NetCDF files (~127 MB each) are **not included** in this repository (`*.nc` is git-ignored). Download them from [SEANOE](https://www.seanoe.org/data/00683/79489/) and place them as follows:

```text
ocean_tides/ocean_tides/{CONSTITUENT}_ocean_eot20.nc   # 17 files, used
load_tides/load_tides/{CONSTITUENT}_load_eot20.nc      # optional, not used
```

## Usage

### Inspect source files

```bash
python src/generate_eot20_tide.py inspect --ocean-dir ./ocean_tides/ocean_tides
```

### Generate NetCDF locally

```bash
python src/generate_eot20_tide.py generate \
  --ocean-dir ./ocean_tides/ocean_tides \
  --out-dir ./out_eot20_tide \
  --start-date 20260520 \
  --end-date 20260521 \
  --write-netcdf
```

Add `--write-grib` for GRIB2 output.

### Run the full pipeline (generate + S3 + MongoDB)

```bash
# Local test only
python tide_pipeline.py --start-date 20260520 --end-date 20260520 --no-s3 --no-mongo

# Full run
python tide_pipeline.py --start-date 20260101 --end-date 20261231
```

Environment variables:

| Name | Default |
|---|---|
| `S3_BUCKET` | `optimal-loads` |
| `AWS_REGION` | `ap-northeast-2` |
| `MONGO_URI` | (empty → MongoDB disabled) |
| `MONGO_DB` | `optimal_loads` |
| `MONGO_COL` | `assets_metadata` |
| `MONGO_DIR_COL` | `directories` |

S3 key: `eot20/tide/{YYYY}/{YYYY-MM}/{YYYY-MM-DD}/{filename}`. Local files are deleted after a successful upload.

### Clean up a day

```bash
python tide_cleanup.py --date 20260501 --dry-run   # preview
python tide_cleanup.py --date 20260501             # delete
```

## Method

```text
h(t) = Σ A_i · cos(ω_i · t − φ_i)
```

- `A_i`, `φ_i`: amplitude (cm → m) and phase (degrees) from EOT20
- `ω_i`: angular speed of constituent `i` (degrees/hour)
- `t`: hours since **1900-01-01 00:00 UTC**

The epoch is not stated in the EOT20 files. It was determined by testing against NOAA predictions: 1900-01-01 gave an RMSE of 0.17 m, while J2000 gave 1.01 m.

The 0.125° source grid is downsampled to 0.25° by nearest-neighbour selection. Values with |h| > 15 m are set to NaN. See [docs/METHOD.md](docs/METHOD.md) for details.

## Validation

Generated 0.25° files compared with [NOAA CO-OPS](https://tidesandcurrents.noaa.gov/) hourly predictions (MSL datum):

| Station | Tide type | RMSE |
|---|---|---|
| Pensacola, FL | Diurnal, small range | 0.151 m |
| San Francisco, CA | Semidiurnal | 0.275 m |
| Anchorage, AK | Large range | 0.817 m |
| Seattle, WA | Mixed | 1.627 m |

Accuracy is suitable for open-ocean and small-to-moderate tidal range areas. Large-range areas (> 4 m) and enclosed bays or straits need further validation. See [docs/development_log.md](docs/development_log.md).

## Limitations

- **No nodal corrections**: `f = 1`, `u = 0`, `V₀ = 0`. Effect is small for short-term prediction.
- **Load tide not included**: only `ocean_tides/` is used.
- **Resolution loss**: 0.125° → 0.25° moves some coastal points onto land.
- **Few shallow-water constituents**: lower accuracy in large-range or complex coastal areas.

## References

- Hart-Davis, M. G. et al. (2021). *EOT20: a global ocean tide model from multi-mission satellite altimetry.* Earth System Science Data, 13, 3869–3884. [doi:10.5194/essd-13-3869-2021](https://doi.org/10.5194/essd-13-3869-2021)
- Hart-Davis, M. G. et al. (2021). *EOT20 – A global Empirical Ocean Tide model from multi-mission satellite altimetry.* SEANOE. [doi:10.17882/79489](https://doi.org/10.17882/79489)
- pyTMD — Python-based tidal prediction software: [documentation](https://pytmd.readthedocs.io/), [GitHub](https://github.com/pyTMD/pyTMD)
- NOAA CO-OPS Tides & Currents: [data API](https://api.tidesandcurrents.noaa.gov/api/prod/)
- ECMWF ecCodes: [documentation](https://sites.ecmwf.int/docs/eccodes/), [eccodes-python](https://github.com/ecmwf/eccodes-python)
- WMO GRIB2 code table 4.2: [codes.wmo.int](https://codes.wmo.int/grib2/codeflag/4.2)

See [docs/REFERENCES.md](docs/REFERENCES.md) for notes on each reference.