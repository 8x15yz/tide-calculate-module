# Product Specification Draft

## Product name

```text
EOT20-based Global Astronomical Tide Height
```

## Product code candidates

```text
eot20_tide_height_global_0p25
eot20_astronomical_tide_global_0p25
eot20_tidal_elevation_global_0p25
```

## Variable

```text
tidal_elevation
```

## Unit

```text
m
```

## Grid

```text
type: regular latitude-longitude
resolution: 0.25° x 0.25°
longitude: 0.00 to 359.75
latitude: 90.00 to -90.00
Ni: 1440
Nj: 721
```

## Temporal resolution

```text
3 hours
```

## Forecast-like range

```text
0 to 120 hours
```

## Number of files per run

```text
41
```

## File naming

```text
eot20.tide.t00z.global.0p25.f000.nc
eot20.tide.t00z.global.0p25.f003.nc
...
eot20.tide.t00z.global.0p25.f120.nc
```

GRIB2:

```text
eot20.tide.t00z.global.0p25.f000.grib2
eot20.tide.t00z.global.0p25.f003.grib2
...
eot20.tide.t00z.global.0p25.f120.grib2
```

## Suggested S3 layout

```text
eot20/tide/fc/YYYY/MM/DD/HHZ/computed/tidal_elevation/
```

Example:

```text
eot20/tide/fc/2026/05/20/00Z/computed/tidal_elevation/eot20.tide.t00z.global.0p25.f000.grib2
```

## Metadata fields

```json
{
  "source": "EOT20",
  "dataset": "tide",
  "model": "EOT20",
  "type": "forecast_like",
  "stream": "fc",
  "variable": "tidal_elevation",
  "unit": "m",
  "grid": "regular_ll",
  "resolution_lon_deg": 0.25,
  "resolution_lat_deg": 0.25,
  "run_time_utc": "2026-05-20T00:00:00Z",
  "valid_time_utc": "2026-05-20T03:00:00Z",
  "step_hours": 3,
  "source_method": "harmonic prediction from EOT20 amplitude and phase constituents",
  "limitations": [
    "astronomical tide only",
    "does not include storm surge",
    "does not include wave height",
    "does not include observed sea level anomaly",
    "phase convention and unit must be validated before production"
  ]
}
```

## External description

```text
This dataset provides global astronomical tide height calculated from EOT20 tidal harmonic constituents and stored on a 0.25° regular latitude-longitude grid.
```

## External limitation statement

```text
This product should not be interpreted as total water level or storm surge. It represents astronomical tide height estimated from harmonic constituents.
```
