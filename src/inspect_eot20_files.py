#!/usr/bin/env python3
"""
inspect_eot20_files.py

EOT20 분조별 NetCDF 파일 구조를 파악하기 위한 탐색 스크립트.
ocean_tides / load_tides 두 디렉토리를 스캔하고,
각 파일의 좌표, 변수, 단위, 값 범위를 출력한다.
"""

from __future__ import annotations

import sys
from pathlib import Path

import numpy as np
import xarray as xr

REPO_ROOT = Path(__file__).resolve().parent.parent

DIRECTORIES = {
    "ocean": REPO_ROOT / "ocean_tides" / "ocean_tides",
    "load":  REPO_ROOT / "load_tides"  / "load_tides",
}


def fmt_range(arr: np.ndarray) -> str:
    valid = arr[np.isfinite(arr)]
    if valid.size == 0:
        return "all NaN"
    return f"[{float(valid.min()):.4f}, {float(valid.max()):.4f}]"


def inspect_file(path: Path) -> None:
    print(f"\n{'='*60}")
    print(f"  {path.name}")
    print(f"{'='*60}")

    ds = xr.open_dataset(path)

    print("\n[ Dimensions ]")
    for dim, size in ds.dims.items():
        print(f"  {dim}: {size}")

    print("\n[ Coordinates ]")
    for name, coord in ds.coords.items():
        vals = coord.values
        unit = coord.attrs.get("units", "—")
        print(f"  {name:20s}  shape={coord.shape}  dtype={coord.dtype}  units={unit}")
        if vals.ndim == 1 and vals.size <= 6:
            print(f"    values: {vals.tolist()}")
        elif vals.ndim == 1:
            print(f"    range : [{float(vals.min()):.4f}, {float(vals.max()):.4f}]  step~{float(np.diff(vals).mean()):.4f}")

    print("\n[ Data variables ]")
    for name, var in ds.data_vars.items():
        unit = var.attrs.get("units", "—")
        long_name = var.attrs.get("long_name", "")
        vals = var.values
        print(f"  {name}")
        print(f"    dims     : {var.dims}")
        print(f"    shape    : {var.shape}")
        print(f"    dtype    : {var.dtype}")
        print(f"    units    : {unit}")
        if long_name:
            print(f"    long_name: {long_name}")
        print(f"    range    : {fmt_range(vals.ravel())}")
        nan_count = int(np.sum(~np.isfinite(vals)))
        total = vals.size
        print(f"    NaN/fill : {nan_count:,} / {total:,}  ({100*nan_count/total:.1f}%)")

    if ds.attrs:
        print("\n[ Global attributes ]")
        for k, v in ds.attrs.items():
            print(f"  {k}: {v}")

    ds.close()


def scan_directory(label: str, directory: Path) -> list[Path]:
    print(f"\n{'#'*60}")
    print(f"  {label.upper()} TIDES - {directory}")
    print(f"{'#'*60}")

    if not directory.exists():
        print(f"  [ERROR] Directory not found: {directory}")
        return []

    files = sorted(directory.glob("*.nc"))
    print(f"  Found {len(files)} .nc files:")
    for f in files:
        size_mb = f.stat().st_size / 1024 / 1024
        print(f"    {f.name}  ({size_mb:.1f} MB)")

    return files


def main() -> None:
    # 어떤 분조를 상세 출력할지 인자로 받음
    # 인자 없으면 첫 번째 파일(2N2 또는 M2)만 상세 출력
    target = sys.argv[1].upper() if len(sys.argv) > 1 else None

    for label, directory in DIRECTORIES.items():
        files = scan_directory(label, directory)

        if not files:
            continue

        # 상세 inspect 대상 결정
        if target:
            targets = [f for f in files if f.stem.split("_")[0].upper() == target]
        else:
            # 인자 없으면 M2를 우선, 없으면 첫 번째 파일
            targets = [f for f in files if "M2" in f.stem] or [files[0]]

        for path in targets:
            inspect_file(path)

    print(f"\n\n{'='*60}")
    print("  전체 파일 요약")
    print(f"{'='*60}")
    for label, directory in DIRECTORIES.items():
        files = sorted(directory.glob("*.nc"))
        constituents = [f.stem.split("_")[0] for f in files]
        print(f"\n  {label}: {len(files)}개 파일")
        print(f"    {', '.join(constituents)}")


if __name__ == "__main__":
    main()
