# Method

## Overview

The converter is designed to transform EOT20 harmonic tide model data into time-stepped global tide height fields.

The process is:

```text
EOT20 harmonic constituents
        ↓
read amplitude / phase
        ↓
interpolate to 0.25° target grid
        ↓
calculate tide height for each valid time
        ↓
write NetCDF
        ↓
optionally encode GRIB2
```

## Source data

EOT20 is not a time-stepped forecast product. It is a harmonic tide model. The source model provides tidal constituent parameters such as amplitude and phase.

Therefore, this converter generates forecast-like files by selecting a run time and calculating valid-time tide height fields.

## Target grid

The target grid follows a GFS-like 0.25° global regular grid:

```text
longitude = 0.00 to 359.75, interval 0.25
latitude  = 90.00 to -90.00, interval 0.25
Ni = 1440
Nj = 721
```

Total grid cells:

```text
1440 * 721 = 1,038,240
```

## Target time range

Default target:

```text
duration = 5 days
interval = 3 hours
steps = f000, f003, ..., f120
number of steps = 41
```

## Tide prediction

The prototype currently uses a simplified harmonic summation:

```text
tide_height(t, lat, lon)
= Σ A_i(lat, lon) * cos(ω_i * Δt + sign * phase_i(lat, lon))
```

Where:

- `A_i` is amplitude
- `ω_i` is angular speed of constituent `i`
- `Δt` is hours since run time
- `phase_i` is source phase
- `sign` is controlled by `--phase-sign`

Default:

```text
--phase-sign -1
```

Meaning:

```text
cos(speed * t - phase)
```

## Important limitation

The simplified formula is useful for module scaffolding and engineering validation, but production-grade tide prediction should verify or replace this calculation with a tested tidal prediction package such as pyTMD.

Validation is required for:

- source phase convention
- amplitude unit
- astronomical arguments
- nodal corrections
- time reference
- source coordinate convention
- land/sea mask treatment

## Output variable

Recommended variable name:

```text
tidal_elevation
```

Recommended long name:

```text
Astronomical tide height calculated from EOT20 harmonic constituents
```

Recommended unit:

```text
m
```

## NetCDF output

NetCDF is recommended as the first-stage output because it is easy to inspect with xarray, Panoply, QGIS, or ncdump.

## GRIB2 output

GRIB2 is recommended only after NetCDF validation.

GRIB2 parameter mapping is not final in the draft. The prototype uses local/experimental metadata. A metadata JSON sidecar is recommended for external delivery.

Example sidecar metadata:

```json
{
  "variable": "tidal_elevation",
  "long_name": "Astronomical tide height calculated from EOT20 harmonic constituents",
  "unit": "m",
  "source_model": "EOT20",
  "grid": "0.25 degree regular latitude-longitude",
  "temporal_resolution": "3 hours",
  "forecast_range_hours": 120,
  "note": "Astronomical tide only. Does not include storm surge, wave height, meteorological water level, or observed sea level anomaly."
}
```

## Validation plan

Minimum validation path:

1. Inspect EOT20 source file structure.
2. Confirm amplitude unit.
3. Confirm phase variable convention.
4. Generate one time step.
5. Plot the global field.
6. Extract one or more ports, such as Istanbul or Busan.
7. Compare against pyTMD output or authoritative tide gauge prediction.
8. Generate all 41 steps.
9. Convert to GRIB2.
10. Verify GRIB2 with `grib_ls`, `grib_dump`, and a sample reader.
