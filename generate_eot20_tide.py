#!/usr/bin/env python3
"""
generate_eot20_tide.py

EOT20 per-constituent NetCDF files -> global astronomical tide height fields.

Tide height is deterministic from astronomical time, so files are named by
valid_time directly (no run_time / forecast-step concept).

EOT20 file structure expected:
  {ocean_dir}/{CONSTITUENT}_ocean_eot20.nc
  Variables per file: amplitude (cm), phase (degrees)

Usage:
  # Inspect constituent files
  python src/generate_eot20_tide.py inspect --ocean-dir ./ocean_tides/ocean_tides

  # Generate NetCDF for a date range
  python src/generate_eot20_tide.py generate \
    --ocean-dir ./ocean_tides/ocean_tides \
    --out-dir ./out_eot20_tide \
    --start-date 20260520 \
    --end-date 20261231 \
    --write-netcdf

  # Generate GRIB2 only
  python src/generate_eot20_tide.py generate \
    --ocean-dir ./ocean_tides/ocean_tides \
    --out-dir ./out_eot20_tide \
    --start-date 20260520 \
    --end-date 20261231 \
    --write-grib

Important:
  - Amplitude is in cm in EOT20 files; this script converts to meters.
  - Phase convention and time epoch reference must be validated against a tide
    gauge or pyTMD before production use.
  - Does not require scipy. Uses nearest-neighbor grid selection (0.125->0.25 deg).
"""

from __future__ import annotations

import argparse
from dataclasses import dataclass
from datetime import datetime, timezone, timedelta, date
from pathlib import Path

import numpy as np
import xarray as xr


# Constituent angular speeds in degrees per solar hour.
# Production use should apply astronomical arguments and nodal corrections.
CONSTITUENT_SPEED_DEG_PER_HOUR: dict[str, float] = {
    "2N2": 27.8953548,
    "J1":  15.5854433,
    "K1":  15.0410686,
    "K2":  30.0821373,
    "M2":  28.9841042,
    "M4":  57.9682084,
    "MF":   1.0980331,
    "MM":   0.5443747,
    "N2":  28.4397295,
    "O1":  13.9430356,
    "P1":  14.9589314,
    "Q1":  13.3986609,
    "S1":  15.0000000,
    "S2":  30.0000000,
    "SA":   0.0410686,
    "SSA":  0.0821373,
    "T2":  29.9589333,
}

ALL_CONSTITUENTS = list(CONSTITUENT_SPEED_DEG_PER_HOUR.keys())

# Draft reference epoch for tide calculation.
# EOT20 phase convention and the correct epoch must be validated before production.
TIDE_EPOCH = datetime(1900, 1, 1, 0, 0, 0, tzinfo=timezone.utc)


@dataclass
class GridSpec:
    dx: float = 0.25
    dy: float = 0.25

    @property
    def lon(self) -> np.ndarray:
        n = round(360.0 / self.dx)
        return np.linspace(0.0, 360.0 - self.dx, n)

    @property
    def lat(self) -> np.ndarray:
        n = round(180.0 / self.dy) + 1
        return np.linspace(90.0, -90.0, n)


def parse_date(value: str) -> date:
    value = value.strip()
    if len(value) == 8 and value.isdigit():
        return datetime.strptime(value, "%Y%m%d").date()
    return datetime.fromisoformat(value).date()


def constituent_path(ocean_dir: Path, constituent: str) -> Path:
    return ocean_dir / f"{constituent.upper()}_ocean_eot20.nc"


def normalize_and_select(ds: xr.Dataset, grid: GridSpec) -> xr.Dataset:
    """
    Drop duplicate lon=360, normalize lon to [0,360), then select to target grid.

    EOT20 is 0.125 deg; target is 0.25 deg. Every 0.25-deg point exists exactly
    in the 0.125-deg grid, so nearest selection gives exact values (no scipy needed).
    """
    lon_vals = ds["lon"].values
    if (lon_vals >= 360.0).any():
        ds = ds.isel(lon=lon_vals < 360.0)
    lon = ds["lon"]
    ds = ds.assign_coords(lon=lon % 360)
    ds = ds.sortby("lon")

    return ds.sel(lat=grid.lat, lon=grid.lon, method="nearest")


def load_all_constituents(
    ocean_dir: Path,
    constituents: list[str],
    grid: GridSpec,
) -> dict[str, tuple[np.ndarray, np.ndarray]]:
    """
    Open each constituent file once, select to target grid, return numpy arrays.

    Amplitude/phase are static (no time dimension), so interpolation is done once
    before the time-step loop. Returns {constituent: (amp_m, phase_deg)} as float32.
    """
    data: dict[str, tuple[np.ndarray, np.ndarray]] = {}

    for c in constituents:
        path = constituent_path(ocean_dir, c)
        if not path.exists():
            print(f"[WARN] Skip {c}: file not found: {path}")
            continue

        print(f"  loading {c} ...")
        ds = xr.open_dataset(path)
        ds = normalize_and_select(ds, grid)

        # amplitude: cm -> m, sorted lat north-to-south
        amp_m = ds["amplitude"].values.astype(np.float32) / 100.0
        phase_deg = ds["phase"].values.astype(np.float32)

        data[c] = (amp_m, phase_deg)
        ds.close()

    return data


def predict_tide_field(
    constituent_data: dict[str, tuple[np.ndarray, np.ndarray]],
    valid_time: datetime,
    grid: GridSpec,
    phase_sign: int,
) -> xr.DataArray:
    """
    Simplified harmonic prediction:

      tide(t) = sum_i  A_i * cos(speed_i * t + phase_sign * phase_i)

    t = hours since TIDE_EPOCH (2000-01-01 00:00 UTC, draft — validate before production).
    phase_sign = -1: cos(speed*t - phase)
    phase_sign = +1: cos(speed*t + phase)
    """
    hours = (valid_time - TIDE_EPOCH).total_seconds() / 3600.0
    tide = np.zeros((len(grid.lat), len(grid.lon)), dtype=np.float32)

    for c, (amp_m, phase_deg) in constituent_data.items():
        angle_deg = CONSTITUENT_SPEED_DEG_PER_HOUR[c] * hours + phase_sign * phase_deg
        tide += amp_m * np.cos(np.deg2rad(angle_deg))

    # Clamp physically impossible values to NaN.
    # Occurs in a handful of coastal cells where EOT20 0.125->0.25 deg grid boundary
    # creates artifact amplitudes. World's largest tidal range is ~16m (Bay of Fundy).
    tide = np.where(np.abs(tide) <= 15.0, tide, np.nan).astype(np.float32)

    return xr.DataArray(
        tide,
        coords={"lat": grid.lat, "lon": grid.lon},
        dims=("lat", "lon"),
        name="tidal_elevation",
        attrs={
            "long_name": "Astronomical tide height calculated from EOT20 harmonic constituents",
            "standard_name": "sea_surface_height_due_to_geopotential_ocean_tide",
            "units": "m",
            "source": "EOT20 global empirical ocean tide model",
            "valid_time_utc": valid_time.isoformat(),
            "warning": (
                "Draft. Validate phase convention and TIDE_EPOCH reference before production use."
            ),
        },
    )


def write_netcdf(
    tide: xr.DataArray,
    out_path: Path,
    valid_time: datetime,
    constituents: list[str],
) -> None:
    ds_out = tide.to_dataset()
    ds_out = ds_out.expand_dims(time=[np.datetime64(valid_time.replace(tzinfo=None))])
    ds_out.attrs.update({
        "title": "EOT20-based Global Astronomical Tide Height",
        "valid_time_utc": valid_time.isoformat(),
        "constituents": ",".join(constituents),
        "grid": "regular latitude-longitude 0.25 degree",
        "Conventions": "CF-1.8",
        "product_note": (
            "Astronomical tide height only. Does not include storm surge, "
            "meteorological water level, waves, river discharge, or observed sea level anomaly."
        ),
    })

    out_path.parent.mkdir(parents=True, exist_ok=True)
    encoding = {
        "tidal_elevation": {
            "zlib": True,
            "complevel": 4,
            "dtype": "float32",
            "_FillValue": np.float32(np.nan),
        }
    }
    ds_out.to_netcdf(out_path, encoding=encoding)
    print(f"[OK] {out_path}")


def write_grib2(
    tide: xr.DataArray,
    out_path: Path,
    valid_time: datetime,
    grid: GridSpec,
    bits_per_value: int = 12,
) -> None:
    """
    GRIB2 output via ecCodes.

    Uses local/experimental parameter metadata (discipline=10, category=191, number=192)
    because there is no universally standard WMO parameter for EOT20 astronomical tide.
    Always accompany GRIB2 files with an external metadata JSON sidecar.

    Verify output with: grib_ls <file> and grib_dump <file>
    Set GRIB_SAMPLES_PATH if codes_grib_new_from_samples raises FileNotFoundError.
    """
    try:
        from eccodes import (
            codes_grib_new_from_samples,
            codes_set,
            codes_set_values,
            codes_write,
            codes_release,
        )
    except Exception as e:
        raise RuntimeError(
            "ecCodes not available. Install the eccodes package and ecCodes C library."
        ) from e

    values = tide.values.astype(np.float64)
    missing_value = 9999.0
    values = np.where(np.isfinite(values), values, missing_value)

    gid = codes_grib_new_from_samples("regular_ll_sfc_grib2")
    try:
        codes_set(gid, "edition", 2)
        codes_set(gid, "discipline", 10)           # Oceanographic
        codes_set(gid, "parameterCategory", 191)   # Local/experimental
        codes_set(gid, "parameterNumber", 192)

        codes_set(gid, "dataDate", int(valid_time.strftime("%Y%m%d")))
        codes_set(gid, "dataTime", int(valid_time.strftime("%H%M")))
        codes_set(gid, "forecastTime", 0)
        codes_set(gid, "stepUnits", 1)

        codes_set(gid, "Ni", len(grid.lon))
        codes_set(gid, "Nj", len(grid.lat))
        codes_set(gid, "latitudeOfFirstGridPointInDegrees",  float(grid.lat[0]))
        codes_set(gid, "longitudeOfFirstGridPointInDegrees", float(grid.lon[0]))
        codes_set(gid, "latitudeOfLastGridPointInDegrees",   float(grid.lat[-1]))
        codes_set(gid, "longitudeOfLastGridPointInDegrees",  float(grid.lon[-1]))
        codes_set(gid, "iDirectionIncrementInDegrees", float(grid.dx))
        codes_set(gid, "jDirectionIncrementInDegrees", float(grid.dy))
        codes_set(gid, "iScansNegatively", 0)
        codes_set(gid, "jScansPositively", 0)

        codes_set(gid, "bitmapPresent", 1)
        codes_set(gid, "missingValue", missing_value)
        codes_set(gid, "packingType", "grid_simple")
        codes_set(gid, "bitsPerValue", int(bits_per_value))

        codes_set_values(gid, values.ravel())

        out_path.parent.mkdir(parents=True, exist_ok=True)
        with open(out_path, "wb") as f:
            codes_write(gid, f)

        print(f"[OK] {out_path}")
    finally:
        codes_release(gid)


def inspect_cmd(args: argparse.Namespace) -> None:
    ocean_dir = Path(args.ocean_dir)
    if not ocean_dir.exists():
        raise SystemExit(f"Directory not found: {ocean_dir}")

    files = sorted(ocean_dir.glob("*_ocean_eot20.nc"))
    print(f"Directory : {ocean_dir}")
    print(f"Files     : {len(files)} constituent files\n")

    for f in files:
        size_mb = f.stat().st_size / 1024 / 1024
        print(f"  {f.name}  ({size_mb:.1f} MB)")

    if not files:
        return

    target = next((f for f in files if f.stem.startswith("M2")), files[0])
    print(f"\n--- Detail: {target.name} ---")
    ds = xr.open_dataset(target)

    print("\nDimensions:")
    for dim, size in ds.sizes.items():
        print(f"  {dim}: {size}")

    print("\nCoordinates:")
    for name, coord in ds.coords.items():
        vals = coord.values
        unit = coord.attrs.get("units", "")
        print(f"  {name}: shape={coord.shape}  range=[{float(vals.min()):.4f}, {float(vals.max()):.4f}]  units={unit}")

    print("\nData variables:")
    for name, var in ds.data_vars.items():
        unit = var.attrs.get("units", "")
        long_name = var.attrs.get("long_name", "")
        vals = var.values
        valid = vals[np.isfinite(vals)]
        rng = f"[{float(valid.min()):.4f}, {float(valid.max()):.4f}]" if valid.size else "all NaN"
        nan_pct = 100 * (1 - valid.size / vals.size)
        print(f"  {name}: units={unit}  range={rng}  NaN={nan_pct:.1f}%")
        if long_name:
            print(f"    {long_name}")

    ds.close()


def generate(args: argparse.Namespace) -> None:
    ocean_dir = Path(args.ocean_dir)
    out_dir = Path(args.out_dir)
    grid = GridSpec(dx=args.dx, dy=args.dy)
    phase_sign = args.phase_sign

    start = parse_date(args.start_date)
    end = parse_date(args.end_date)
    constituents = [c.strip().upper() for c in args.constituents.split(",") if c.strip()]

    # Build list of all valid_times
    valid_times: list[datetime] = []
    current = start
    while current <= end:
        for hour in range(0, 24, args.step_hours):
            valid_times.append(datetime(current.year, current.month, current.day, hour, tzinfo=timezone.utc))
        current += timedelta(days=1)

    print(f"[INFO] ocean_dir    = {ocean_dir}")
    print(f"[INFO] date range   = {start} .. {end}  ({(end - start).days + 1} days)")
    print(f"[INFO] step_hours   = {args.step_hours}h  ->  {len(valid_times)} files total")
    print(f"[INFO] target grid  = {len(grid.lon)} x {len(grid.lat)} = {len(grid.lon) * len(grid.lat):,} cells")
    print(f"[INFO] constituents ({len(constituents)}): {', '.join(constituents)}")
    print(f"[INFO] tide epoch   = {TIDE_EPOCH.isoformat()}  (draft - validate before production)")

    # Phase 1: load and select all constituents once
    print(f"\n[LOAD] selecting {len(constituents)} constituents to {grid.dx}deg grid ...")
    constituent_data = load_all_constituents(ocean_dir, constituents, grid)
    loaded = list(constituent_data.keys())
    print(f"[LOAD] done. loaded: {', '.join(loaded)}\n")

    # Phase 2: generate one field per valid_time
    for vt in valid_times:
        tag = vt.strftime("%Y%m%d_%HZ")
        print(f"[STEP] {tag}", end="  ", flush=True)

        tide = predict_tide_field(constituent_data, vt, grid, phase_sign)

        date_str = vt.strftime("%Y%m%d")
        year_str = vt.strftime("%Y")

        if args.write_netcdf:
            nc_path = out_dir / "netcdf" / year_str / date_str / f"tidal_elevation_{tag}.nc"
            write_netcdf(tide, nc_path, vt, loaded)

        if args.write_grib:
            grib_path = out_dir / "grib2" / year_str / date_str / f"tidal_elevation_{tag}.grib2"
            write_grib2(tide, grib_path, vt, grid, args.bits_per_value)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Generate EOT20-based global astronomical tide height fields."
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    # inspect
    p_inspect = sub.add_parser("inspect", help="List constituent files and show structure.")
    p_inspect.add_argument(
        "--ocean-dir", required=True,
        help="Directory containing {CONSTITUENT}_ocean_eot20.nc files",
    )
    p_inspect.set_defaults(func=inspect_cmd)

    # generate
    p_gen = sub.add_parser("generate", help="Generate tide fields for a date range.")
    p_gen.add_argument(
        "--ocean-dir", required=True,
        help="Directory containing {CONSTITUENT}_ocean_eot20.nc files",
    )
    p_gen.add_argument("--out-dir", default="./out_eot20_tide", help="Output root directory")
    p_gen.add_argument("--start-date", required=True, help="Start date (YYYYMMDD)")
    p_gen.add_argument("--end-date",   required=True, help="End date   (YYYYMMDD, inclusive)")
    p_gen.add_argument("--step-hours", type=int, default=3, help="Hours between time steps (default: 3)")
    p_gen.add_argument("--dx", type=float, default=0.25)
    p_gen.add_argument("--dy", type=float, default=0.25)
    p_gen.add_argument(
        "--constituents",
        default=",".join(ALL_CONSTITUENTS),
        help="Comma-separated constituent names (default: all 17)",
    )
    p_gen.add_argument(
        "--phase-sign", type=int, default=-1, choices=[-1, 1],
        help="-1: cos(speed*t - phase)  +1: cos(speed*t + phase)  (default: -1)",
    )
    p_gen.add_argument("--write-netcdf", action="store_true", help="Write NetCDF outputs")
    p_gen.add_argument("--write-grib",   action="store_true", help="Write GRIB2 outputs (requires ecCodes)")
    p_gen.add_argument("--bits-per-value", type=int, default=12, help="GRIB2 packing bits (default: 12)")
    p_gen.set_defaults(func=generate)

    return parser


def main() -> None:
    parser = build_parser()
    args = parser.parse_args()

    if getattr(args, "cmd", None) == "generate":
        if not args.write_netcdf and not args.write_grib:
            raise SystemExit("Specify at least one of --write-netcdf or --write-grib")

    args.func(args)


if __name__ == "__main__":
    main()
