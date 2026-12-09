# validate_output.py
# out_eot20_tide 생성 파일을 읽어 NOAA predictions와 비교하는 검증 스크립트
import requests
import numpy as np
import xarray as xr
from datetime import datetime, timezone
from pathlib import Path

OUT_DIR = Path(r"C:\2025\2507optimal\tide-calculate-module\out_eot20_tide\netcdf")
DATE = "20260520"  # 검증 대상 날짜 (생성된 파일 날짜와 일치시킬 것)

STATIONS = [
    {"name": "San Francisco, CA (반일조)", "id": "9414290", "lat": 37.807, "lon": -122.465},
    {"name": "Anchorage, AK     (대조차)", "id": "9455920", "lat": 61.238, "lon": -149.890},
    {"name": "Pensacola, FL     (일주조)", "id": "8729840", "lat": 30.404, "lon":  -87.211},
    {"name": "Seattle, WA       (혼합조)", "id": "9447130", "lat": 47.603, "lon": -122.339},
]

# -----------------------------------------------
def fetch_noaa(station_id, date_str):
    """NOAA hourly predictions → {datetime: float(m)}"""
    params = {
        "begin_date": date_str, "end_date": date_str,
        "station": station_id, "product": "predictions",
        "datum": "MSL", "interval": "h",
        "units": "metric", "time_zone": "gmt", "format": "json",
    }
    r = requests.get("https://api.tidesandcurrents.noaa.gov/api/prod/datagetter", params=params)
    preds = r.json()["predictions"]
    return {
        datetime.strptime(p["t"], "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc): float(p["v"])
        for p in preds
    }

def load_nc_files(date_str):
    """날짜 폴더의 tidal_elevation_*.nc 전부 로드 → {datetime: DataArray}"""
    year = date_str[:4]
    nc_dir = OUT_DIR / year / date_str
    files = sorted(nc_dir.glob(f"tidal_elevation_{date_str}_*.nc"))
    if not files:
        raise FileNotFoundError(
            f"NC 파일 없음: {nc_dir}\n"
            f"먼저 regenerate 하세요:\n"
            f"  python src/generate_eot20_tide.py generate "
            f"--ocean-dir ./ocean_tides/ocean_tides "
            f"--out-dir ./out_eot20_tide "
            f"--start-date {date_str} --end-date {date_str} --write-netcdf"
        )
    result = {}
    for f in files:
        ds = xr.open_dataset(f)
        t_np = ds.time.values[0]
        t = datetime.utcfromtimestamp(
            (t_np - np.datetime64("1970-01-01T00:00:00")) / np.timedelta64(1, "s")
        ).replace(tzinfo=timezone.utc)
        result[t] = ds["tidal_elevation"].isel(time=0).load()
        ds.close()
    return result

def extract_at(nc_map, lat, lon_0360, search_deg=1.5):
    """{datetime: DataArray} → {datetime: float}, 가장 가까운 해양 격자점에서 추출"""
    first_da = next(iter(nc_map.values()))
    sub = first_da.sel(
        lat=slice(lat + search_deg, lat - search_deg),
        lon=slice(lon_0360 - search_deg, lon_0360 + search_deg),
    )
    valid = ~np.isnan(sub.values)
    if not valid.any():
        print(f"  [snap] 반경 {search_deg}° 내 유효 해양점 없음 — 전부 NaN 반환")
        return {t: np.nan for t in nc_map}
    lat_g, lon_g = np.meshgrid(sub.lat.values, sub.lon.values, indexing="ij")
    dist2 = (lat_g - lat) ** 2 + (lon_g - lon_0360) ** 2
    dist2[~valid] = np.inf
    idx = np.unravel_index(np.argmin(dist2), dist2.shape)
    snap_lat = float(sub.lat.values[idx[0]])
    snap_lon = float(sub.lon.values[idx[1]])
    print(f"  [snap] ({lat:.3f}, {lon_0360:.3f}) → ({snap_lat:.3f}, {snap_lon:.3f}), 거리={dist2[idx]**0.5:.3f}°")
    return {
        t: float(da.sel(lat=snap_lat, lon=snap_lon, method="nearest").values)
        for t, da in nc_map.items()
    }

# -----------------------------------------------
# NC 파일 1회 로드 (모든 스테이션에서 재사용)
print(f"[LOAD] out_eot20_tide NC 파일 로드: {DATE}")
nc_map = load_nc_files(DATE)
nc_times = sorted(nc_map.keys())
print(f"       {len(nc_times)}개 시각: {[t.strftime('%HZ') for t in nc_times]}\n")

summary = []

for st in STATIONS:
    lon_0360 = st["lon"] % 360  # 음수 경도 → 0~360

    print(f"\n{'='*60}")
    print(f"  {st['name']}  (station {st['id']})")
    print(f"{'='*60}")

    noaa_map  = fetch_noaa(st["id"], DATE)
    eot20_map = extract_at(nc_map, st["lat"], lon_0360)

    print(f"시각(UTC)   NOAA(m)   EOT20(m)  차이(m)")
    print("-" * 48)

    diffs = []
    for t in nc_times:
        noaa_v  = noaa_map.get(t)
        eot20_v = eot20_map.get(t)
        if noaa_v is None or eot20_v is None or np.isnan(eot20_v):
            status = "NaN (육지격자)" if (eot20_v is not None and np.isnan(eot20_v)) else "N/A"
            print(f"{t.strftime('%H:%M')}        -         -       {status}")
            continue
        diff = eot20_v - noaa_v
        diffs.append(diff)
        print(f"{t.strftime('%H:%M')}      {noaa_v:+.3f}    {eot20_v:+.3f}    {diff:+.3f}")

    if diffs:
        diffs_arr = np.array(diffs)
        rmse = np.sqrt(np.mean(diffs_arr ** 2))
        bias = np.mean(diffs_arr)
        print(f"\nRMSE    : {rmse:.3f} m  ({len(diffs)}개 포인트)")
        print(f"평균오차 : {bias:+.3f} m")
        summary.append({"name": st["name"], "rmse": rmse, "bias": bias, "n": len(diffs)})
    else:
        print("\n(유효 비교 데이터 없음 — 모든 격자점이 NaN)")
        summary.append({"name": st["name"], "rmse": None, "bias": None, "n": 0})

# -----------------------------------------------
print(f"\n\n{'='*60}")
print(f"  전체 요약  (날짜: {DATE}, 3시간 간격)")
print(f"{'='*60}")
print(f"{'지점':<28}  {'RMSE':>7}  {'Bias':>7}  {'N':>4}")
print("-" * 55)
for s in summary:
    rmse_s = f"{s['rmse']:.3f}" if s["rmse"] is not None else "   N/A"
    bias_s = f"{s['bias']:+.3f}" if s["bias"] is not None else "   N/A"
    print(f"{s['name']:<28}  {rmse_s:>7}  {bias_s:>7}  {s['n']:>4}")
