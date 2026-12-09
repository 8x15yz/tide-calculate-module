#!/usr/bin/env python3
"""
validate_tide.py

Known tide gauge locations에서 EOT20 기반 예측값을 검증.

검증 항목:
  1. EOT20 원본 M2 amplitude/phase 확인 (각 위치별 기대값과 비교)
  2. 생성된 NetCDF 파일에서 시계열 추출
  3. M2 단독 예측값과 전체 합산값 비교
  4. phase_sign (-1 / +1) 및 epoch 조합별 비교

Usage:
  python src/validate_tide.py \
    --ocean-dir ./ocean_tides/ocean_tides \
    --nc-dir ./out_eot20_tide/netcdf/2026/20260520
"""

from __future__ import annotations

import argparse
from datetime import datetime, timezone, timedelta
from pathlib import Path

import numpy as np
import xarray as xr

# Known tide gauge reference locations
# Expected M2 amplitude is approximate — for magnitude-check only.
LOCATIONS = {
    "Incheon":    {"lat": 37.45,  "lon": 126.60, "expected_m2_amp_m": 2.2,  "note": "Korea west coast, large tidal range ~8-10m"},
    "Busan":      {"lat": 35.10,  "lon": 129.04, "expected_m2_amp_m": 0.7,  "note": "Korea south coast, moderate range ~1.5m"},
    "Istanbul":   {"lat": 41.02,  "lon": 29.02,  "expected_m2_amp_m": 0.05, "note": "Mediterranean, almost no astronomical tide"},
    "BayOfFundy": {"lat": 45.30,  "lon": 295.90, "expected_m2_amp_m": 5.0,  "note": "World's largest tidal range, M2 ~5m amplitude"},
}

CONSTITUENT_SPEED_DEG_PER_HOUR: dict[str, float] = {
    "M2": 28.9841042,
    "S2": 30.0000000,
    "K1": 15.0410686,
    "O1": 13.9430356,
}

EPOCHS = {
    "epoch_2000": datetime(2000, 1, 1, 0, 0, 0, tzinfo=timezone.utc),
    "epoch_1900": datetime(1900, 1, 1, 0, 0, 0, tzinfo=timezone.utc),
    "epoch_J2000": datetime(2000, 1, 1, 12, 0, 0, tzinfo=timezone.utc),
}


def nearest_value(da: xr.DataArray, lat: float, lon: float) -> float:
    return float(da.sel(lat=lat, lon=lon, method="nearest").values)


def section_header(title: str) -> None:
    print(f"\n{'='*60}")
    print(f"  {title}")
    print(f"{'='*60}")


def check_eot20_amplitudes(ocean_dir: Path) -> None:
    section_header("1. EOT20 원본 M2 amplitude / phase @ known locations")

    m2_path = ocean_dir / "M2_ocean_eot20.nc"
    if not m2_path.exists():
        print(f"  [ERROR] {m2_path} not found")
        return

    ds = xr.open_dataset(m2_path)

    print(f"\n{'Location':<14} {'lat':>6} {'lon':>7}  {'amp(cm)':>9}  {'phase(deg)':>11}  {'expected amp':>13}  note")
    print("-" * 90)

    for name, info in LOCATIONS.items():
        lat, lon = info["lat"], info["lon"]
        amp_cm  = nearest_value(ds["amplitude"], lat, lon)
        phase   = nearest_value(ds["phase"], lat, lon)
        exp_m   = info["expected_m2_amp_m"]
        match   = "OK" if abs(amp_cm / 100 - exp_m) < exp_m * 0.8 else "CHECK"
        print(f"  {name:<12} {lat:>6.2f} {lon:>7.2f}  {amp_cm:>9.3f}  {phase:>11.2f}  {exp_m*100:>11.1f} cm  [{match}] {info['note']}")

    ds.close()


def extract_from_generated_files(nc_dir: Path) -> None:
    section_header("2. 생성된 NetCDF 시계열 @ known locations")

    nc_files = sorted(nc_dir.glob("tidal_elevation_*.nc"))
    if not nc_files:
        print(f"  [WARN] No NetCDF files found in {nc_dir}")
        print("  Generate first: python src/generate_eot20_tide.py generate ...")
        return

    print(f"\n  Files found: {len(nc_files)}")
    print(f"\n  {'time':>20}  " + "  ".join(f"{k:>12}" for k in LOCATIONS))
    print("  " + "-" * (22 + 14 * len(LOCATIONS)))

    for path in nc_files:
        ds = xr.open_dataset(path)
        tide = ds["tidal_elevation"].isel(time=0)
        tag = path.stem.replace("tidal_elevation_", "")
        vals = [f"{nearest_value(tide, info['lat'], info['lon']):>12.4f}" for info in LOCATIONS.values()]
        print(f"  {tag:>20}  " + "  ".join(vals))
        ds.close()

    print(f"\n  units: m")


def m2_sweep(ocean_dir: Path) -> None:
    section_header("3. M2 single prediction - phase_sign x epoch @ Incheon")

    m2_path = ocean_dir / "M2_ocean_eot20.nc"
    if not m2_path.exists():
        return

    ds = xr.open_dataset(m2_path)
    loc = LOCATIONS["Incheon"]
    lat, lon = loc["lat"], loc["lon"]

    amp_m   = nearest_value(ds["amplitude"], lat, lon) / 100.0
    phase   = nearest_value(ds["phase"], lat, lon)
    ds.close()

    print(f"\n  Incheon M2: amplitude={amp_m:.4f} m,  phase={phase:.2f} deg")
    print(f"  M2 speed  : {CONSTITUENT_SPEED_DEG_PER_HOUR['M2']} deg/hr")
    print(f"  Expected M2 half-range: ~{amp_m:.2f} m  (full range: ~{2*amp_m:.2f} m)")
    print(f"  Expected period: ~12.42 h")

    print()
    hours_in_day = list(range(0, 50, 3))  # 2 days to see a full period

    for epoch_name, epoch in EPOCHS.items():
        for phase_sign in [-1, 1]:
            t0_hours = (datetime(2026, 5, 20, 0, 0, 0, tzinfo=timezone.utc) - epoch).total_seconds() / 3600.0
            label = f"{epoch_name} / sign={phase_sign:+d}"
            vals = []
            for dh in hours_in_day:
                hours = t0_hours + dh
                angle_deg = CONSTITUENT_SPEED_DEG_PER_HOUR["M2"] * hours + phase_sign * phase
                vals.append(amp_m * np.cos(np.deg2rad(angle_deg)))
            vmin, vmax = min(vals), max(vals)
            spread = vmax - vmin
            print(f"  [{label:35s}]  range=[{vmin:+.4f}, {vmax:+.4f}] m  spread={spread:.4f} m")

    print(f"\n  Note: spread should be ~{2*amp_m:.3f} m regardless of epoch/sign.")
    print(f"  Timing changes with epoch; amplitude does not.")


def global_range_check(nc_dir: Path) -> None:
    section_header("4. 생성된 필드 전지구 min/max (f000)")

    first = sorted(nc_dir.glob("tidal_elevation_*00Z.nc"))
    if not first:
        return
    path = first[0]
    ds = xr.open_dataset(path)
    v = ds["tidal_elevation"].values
    valid = v[np.isfinite(v)]
    print(f"\n  File  : {path.name}")
    print(f"  shape : {v.shape}")
    print(f"  min   : {float(valid.min()):.4f} m")
    print(f"  max   : {float(valid.max()):.4f} m")
    print(f"  mean  : {float(valid.mean()):.4f} m")
    print(f"  std   : {float(valid.std()):.4f} m")
    print(f"\n  [Reference] World's largest tidal amplitude: ~5m (Bay of Fundy, M2)")
    print(f"  [Reference] Plausible full-field range: roughly [-10, +10] m at most")

    if abs(float(valid.min())) > 15 or abs(float(valid.max())) > 15:
        print(f"\n  [FLAG] Values outside +-15m detected - likely phase/epoch mismatch.")
    else:
        print(f"\n  [OK] Values within physically plausible range.")
    ds.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Validate EOT20 tide output at known locations.")
    parser.add_argument("--ocean-dir", required=True, help="Directory with *_ocean_eot20.nc files")
    parser.add_argument("--nc-dir", default=None, help="Directory with generated tidal_elevation_*.nc files")
    args = parser.parse_args()

    ocean_dir = Path(args.ocean_dir)
    nc_dir = Path(args.nc_dir) if args.nc_dir else None

    check_eot20_amplitudes(ocean_dir)
    m2_sweep(ocean_dir)

    if nc_dir:
        extract_from_generated_files(nc_dir)
        global_range_check(nc_dir)
    else:
        print("\n[INFO] --nc-dir not provided. Skipping generated file checks.")


if __name__ == "__main__":
    main()
