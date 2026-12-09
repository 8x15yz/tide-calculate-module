#!/usr/bin/env python3
"""
validate_pytmd.py

pyTMD로 EOT20 조위를 계산하고 우리 generate_eot20_tide.py 결과와 비교.

pyTMD는 astronomical arguments + nodal corrections를 적용한 정식 계산을 수행하므로
이 비교를 통해 우리 simplified harmonic sum의 timing/phase 오차를 확인할 수 있다.

Usage:
  python src/validate_pytmd.py \
    --ocean-dir ./ocean_tides/ocean_tides \
    --nc-dir ./out_eot20_tide/netcdf/2026/20260520
"""

from __future__ import annotations

import argparse
import json
import tempfile
from datetime import datetime, timezone, timedelta
from pathlib import Path

import numpy as np
import xarray as xr

REPO_ROOT = Path(__file__).resolve().parent.parent

# 검증 위치: 해안선에서 충분히 떨어진 포인트로 선정 (coastal NaN 회피)
LOCATIONS = {
    "Busan_offshore": {
        "lat": 34.50, "lon": 129.50,
        "note": "Busan 남쪽 외해 (조차 ~1.5m)",
    },
    "YellowSea":      {
        "lat": 36.00, "lon": 124.00,
        "note": "황해 중부 외해 (조차 ~2-3m)",
    },
    "BayOfFundy":     {
        "lat": 44.50, "lon": 294.50,
        "note": "펀디만 입구 (세계 최대 조차, M2 ~4m)",
    },
    "OpenPacific":    {
        "lat":  0.00, "lon": 180.00,
        "note": "적도 태평양 (조차 소 ~ 0.5m, 제어점)",
    },
}


def build_definition_file(ocean_dir: Path) -> str:
    """
    pyTMD가 읽을 수 있는 임시 JSON 정의 파일 생성.
    절대 경로로 model_file 목록을 지정.
    """
    constituents = [
        "2N2", "J1", "K1", "K2", "M2", "M4", "MF", "MM",
        "N2", "O1", "P1", "Q1", "S1", "S2", "SA", "SSA", "T2",
    ]
    model_files = [
        str(ocean_dir / f"{c}_ocean_eot20.nc").replace("\\", "/")
        for c in constituents
    ]

    defn = {
        "format": "FES-netcdf",
        "name": "EOT20_local",
        "version": "EOT20",
        "z": {
            "model_file": model_files,
            "units": "cm",
        },
    }

    tmp = tempfile.NamedTemporaryFile(
        mode="w", suffix=".json", delete=False, encoding="utf-8"
    )
    json.dump(defn, tmp)
    tmp.flush()
    return tmp.name


def predict_with_pytmd(
    ocean_dir: Path,
    lats: np.ndarray,
    lons: np.ndarray,
    valid_times: list[datetime],
) -> dict[str, np.ndarray]:
    """
    pyTMD로 각 위치/시각의 조위를 계산.
    Returns {location_name: array[n_times]} in meters.
    """
    import pyTMD.compute

    defn_path = build_definition_file(ocean_dir)

    # pyTMD epoch = 2000-01-01 00:00:00 UTC
    epoch = datetime(2000, 1, 1, 0, 0, 0, tzinfo=timezone.utc)
    delta_time = np.array([
        (vt - epoch).total_seconds()
        for vt in valid_times
    ])

    results = {}
    for name, info in LOCATIONS.items():
        lat = np.array([info["lat"]])
        lon = np.array([info["lon"]])

        # type='time series': 단일 포인트, 여러 시각
        try:
            tide = pyTMD.compute.tide_elevations(
                lon, lat, delta_time,
                definition_file=defn_path,
                type="time series",
                epoch=(2000, 1, 1, 0, 0, 0),
                standard="UTC",
                extrapolate=True,
                cutoff=20.0,
            )
            results[name] = np.array(tide).ravel()
        except Exception as e:
            print(f"  [pyTMD ERROR @ {name}]: {e}")
            results[name] = np.full(len(valid_times), np.nan)

    return results


def predict_with_ours(
    nc_dir: Path,
    valid_times: list[datetime],
) -> dict[str, np.ndarray]:
    """
    우리가 생성한 NetCDF 파일에서 각 위치 값 추출.
    """
    results = {name: [] for name in LOCATIONS}

    for vt in valid_times:
        tag = vt.strftime("%Y%m%d_%HZ")
        path = nc_dir / f"tidal_elevation_{tag}.nc"
        if not path.exists():
            for name in LOCATIONS:
                results[name].append(np.nan)
            continue

        ds = xr.open_dataset(path)
        tide = ds["tidal_elevation"].isel(time=0)
        for name, info in LOCATIONS.items():
            val = float(
                tide.sel(lat=info["lat"], lon=info["lon"], method="nearest").values
            )
            results[name].append(val)
        ds.close()

    return {k: np.array(v) for k, v in results.items()}


def print_comparison(
    valid_times: list[datetime],
    pytmd_vals: dict[str, np.ndarray],
    ours_vals: dict[str, np.ndarray],
) -> None:
    for name, info in LOCATIONS.items():
        print(f"\n--- {name}  ({info['note']}) ---")
        print(f"  lat={info['lat']}, lon={info['lon']}")
        print()
        print(f"  {'time':>17}  {'pyTMD(m)':>10}  {'ours(m)':>10}  {'diff(m)':>10}")
        print(f"  {'-'*55}")

        pv = pytmd_vals[name]
        ov = ours_vals[name]

        for i, vt in enumerate(valid_times):
            tag = vt.strftime("%Y-%m-%d %HZ")
            p = pv[i] if not np.isnan(pv[i]) else float("nan")
            o = ov[i] if not np.isnan(ov[i]) else float("nan")
            diff = p - o if not (np.isnan(p) or np.isnan(o)) else float("nan")
            p_str = f"{p:+10.4f}" if not np.isnan(p) else f"{'NaN':>10}"
            o_str = f"{o:+10.4f}" if not np.isnan(o) else f"{'NaN':>10}"
            d_str = f"{diff:+10.4f}" if not np.isnan(diff) else f"{'NaN':>10}"
            print(f"  {tag:>17}  {p_str}  {o_str}  {d_str}")

        # RMSE
        valid_mask = ~(np.isnan(pv) | np.isnan(ov))
        if valid_mask.sum() > 0:
            rmse = float(np.sqrt(np.mean((pv[valid_mask] - ov[valid_mask]) ** 2)))
            bias = float(np.mean(pv[valid_mask] - ov[valid_mask]))
            print(f"\n  RMSE={rmse:.4f} m   bias={bias:+.4f} m   (n={valid_mask.sum()})")
        else:
            print("\n  no valid pairs for RMSE")


def main() -> None:
    parser = argparse.ArgumentParser(description="Compare pyTMD vs our EOT20 implementation.")
    parser.add_argument("--ocean-dir", required=True)
    parser.add_argument("--nc-dir", required=True)
    parser.add_argument("--date", default="20260520", help="YYYYMMDD (default: 20260520)")
    args = parser.parse_args()

    ocean_dir = Path(args.ocean_dir)
    nc_dir = Path(args.nc_dir)

    d = datetime.strptime(args.date, "%Y%m%d").replace(tzinfo=timezone.utc)
    valid_times = [d + timedelta(hours=h) for h in range(0, 24, 3)]

    print(f"Comparing pyTMD vs our implementation for {d.strftime('%Y-%m-%d')}")
    print(f"ocean_dir : {ocean_dir}")
    print(f"nc_dir    : {nc_dir}")
    print(f"times     : {len(valid_times)} steps (every 3h)")

    print("\n[pyTMD] computing ...")
    pytmd_vals = predict_with_pytmd(ocean_dir, None, None, valid_times)

    print("[ours] reading generated NetCDF ...")
    ours_vals = predict_with_ours(nc_dir, valid_times)

    print_comparison(valid_times, pytmd_vals, ours_vals)


if __name__ == "__main__":
    main()
