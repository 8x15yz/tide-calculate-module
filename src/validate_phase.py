# validate_phase.py
import requests
import numpy as np
import xarray as xr
from datetime import datetime, timezone

EPOCH = datetime(1900, 1, 1, 0, 0, 0, tzinfo=timezone.utc)

CONSTITUENT_SPEED = {
    "M2": 28.9841042, "S2": 30.0000000, "N2": 28.4397295,
    "K2": 30.0821373, "K1": 15.0410686, "O1": 13.9430356,
    "P1": 14.9589314, "Q1": 13.3986609, "M4": 57.9682084,
    "MF":  1.0980331, "MM":  0.5443747, "SA":  0.0410686,
    "SSA": 0.0821373,
    "S1":  15.0000000, "T2":  29.9589333,
    "2N2": 27.8953548, "J1":  15.5854433,
}

EOT20_DIR = r"C:\2025\2507optimal\tide-calculate-module\ocean_tides\ocean_tides"

STATIONS = [
    {"name": "San Francisco, CA (반일조)", "id": "9414290", "lat": 37.807, "lon": -122.465},
    {"name": "Anchorage, AK     (대조차)", "id": "9455920", "lat": 61.238, "lon": -149.890},
    {"name": "Pensacola, FL     (일주조)", "id": "8729840", "lat": 30.404, "lon":  -87.211},
    {"name": "Seattle, WA       (혼합조)", "id": "9447130", "lat": 47.603, "lon": -122.339},
]

BEGIN, END = "20260101", "20260107"

# -----------------------------------------------
def fetch_noaa(station_id):
    params = {
        "begin_date": BEGIN, "end_date": END,
        "station": station_id, "product": "predictions",
        "datum": "MSL", "interval": "h",
        "units": "metric", "time_zone": "gmt", "format": "json",
    }
    r = requests.get("https://api.tidesandcurrents.noaa.gov/api/prod/datagetter", params=params)
    preds = r.json()["predictions"]
    times  = [p["t"] for p in preds]
    values = np.array([float(p["v"]) for p in preds])
    return times, values

def find_nearest_ocean_point(lat, lon_0360, search_deg=1.5):
    ds = xr.open_dataset(f"{EOT20_DIR}/M2_ocean_eot20.nc")
    sub = ds["amplitude"].sel(
        lat=slice(lat - search_deg, lat + search_deg),
        lon=slice(lon_0360 - search_deg, lon_0360 + search_deg),
    )
    valid = ~np.isnan(sub.values)
    if not valid.any():
        raise ValueError(f"반경 {search_deg}° 내 유효 해양점 없음")
    lat_g, lon_g = np.meshgrid(sub.lat.values, sub.lon.values, indexing="ij")
    dist2 = (lat_g - lat) ** 2 + (lon_g - lon_0360) ** 2
    dist2[~valid] = np.inf
    idx = np.unravel_index(np.argmin(dist2), dist2.shape)
    best_lat = float(sub.lat.values[idx[0]])
    best_lon = float(sub.lon.values[idx[1]])
    ds.close()
    return best_lat, best_lon, dist2[idx] ** 0.5

def load_constituents(snap_lat, snap_lon):
    """해당 격자점의 분조별 (amp, phase) 딕셔너리 반환. NC 파일은 분조당 1회만 열기."""
    result = {}
    for c in CONSTITUENT_SPEED:
        ds = xr.open_dataset(f"{EOT20_DIR}/{c}_ocean_eot20.nc")
        amp   = float(ds["amplitude"].sel(lat=snap_lat, lon=snap_lon, method="nearest").values) / 100.0
        phase = float(ds["phase"].sel(lat=snap_lat, lon=snap_lon, method="nearest").values)
        ds.close()
        result[c] = (amp, phase)
    return result

def compute_eot20(constituents, times):
    """시각 리스트 → EOT20 조위 배열."""
    vals = []
    for t_str in times:
        dt = datetime.strptime(t_str, "%Y-%m-%d %H:%M").replace(tzinfo=timezone.utc)
        hours = (dt - EPOCH).total_seconds() / 3600.0
        tide = sum(
            amp * np.cos(np.deg2rad(CONSTITUENT_SPEED[c] * hours - phase))
            for c, (amp, phase) in constituents.items()
        )
        vals.append(tide)
    return np.array(vals)

# -----------------------------------------------
# 메인
# -----------------------------------------------
summary = []

for st in STATIONS:
    lon_0360 = st["lon"] + 360
    print(f"\n{'='*60}")
    print(f"  {st['name']}  (station {st['id']})")
    print(f"{'='*60}")

    times, noaa_vals = fetch_noaa(st["id"])
    print(f"NOAA: {len(times)}개 포인트  ({times[0]} ~ {times[-1]})")

    snap_lat, snap_lon, dist = find_nearest_ocean_point(st["lat"], lon_0360)
    print(f"[snap] ({st['lat']:.3f}, {lon_0360:.3f}) → ({snap_lat:.3f}, {snap_lon:.3f}), 거리={dist:.3f}°")

    constituents = load_constituents(snap_lat, snap_lon)
    eot20_vals   = compute_eot20(constituents, times)

    diffs = eot20_vals - noaa_vals
    rmse  = np.sqrt(np.mean(diffs ** 2))
    bias  = np.mean(diffs)
    amp_noaa  = (noaa_vals.max()  - noaa_vals.min())  / 2
    amp_eot20 = (eot20_vals.max() - eot20_vals.min()) / 2

    print(f"\n시각            NOAA(m)   EOT20(m)  차이(m)")
    print("-" * 50)
    for i in range(min(24, len(times))):
        print(f"{times[i]}   {noaa_vals[i]:+.3f}    {eot20_vals[i]:+.3f}    {diffs[i]:+.3f}")

    print(f"\nRMSE    : {rmse:.3f} m")
    print(f"평균오차 : {bias:+.3f} m")
    print(f"진폭(NOAA/EOT20): {amp_noaa:.3f} / {amp_eot20:.3f} m")

    summary.append({
        "name": st["name"], "rmse": rmse, "bias": bias,
        "amp_noaa": amp_noaa, "amp_eot20": amp_eot20,
    })

# -----------------------------------------------
# 전체 요약
# -----------------------------------------------
print(f"\n\n{'='*70}")
print(f"  전체 요약")
print(f"{'='*70}")
print(f"{'지점':<28}  {'RMSE':>7}  {'Bias':>7}  {'진폭NOAA':>9}  {'진폭EOT20':>9}")
print("-" * 70)
for s in summary:
    print(f"{s['name']:<28}  {s['rmse']:>7.3f}  {s['bias']:>+7.3f}  {s['amp_noaa']:>9.3f}  {s['amp_eot20']:>9.3f}")
