# EOT20 Tide GRIB Generator

EOT20 기반의 전지구 astronomical tide height 격자장을 생성하고, 이를 NetCDF 및 선택적으로 GRIB2로 저장하기 위한 초안 프로젝트입니다.

이 저장소의 목적은 “tide 요청에 대응 가능한 전지구 조석 데이터셋”을 만드는 것입니다. EOT20 원본은 시간별 forecast 파일이 아니라 조석 분조별 harmonic constants, 즉 amplitude/phase 모델이므로, 본 모듈은 이를 특정 run time과 forecast step에 대해 시간별 tide height로 계산한 뒤 0.25° regular lat/lon grid에 저장합니다.

## Target product

예상 산출물 개념:

```text
EOT20-based Global Astronomical Tide Height
```

예상 격자:

```text
longitude: 0.00, 0.25, ..., 359.75  # 1440 points
latitude : 90.00, 89.75, ..., -90.00 # 721 points
grid size: 1440 x 721 = 1,038,240 cells
```

예상 시간축:

```text
run time: 00Z or 12Z
steps   : f000, f003, ..., f120
period  : 5 days
count   : 41 files
```

## What this product is

This product provides astronomical tide height calculated from EOT20 tidal harmonic constituents.

## What this product is not

This product does not include:

- storm surge
- meteorological water level
- wave height
- wind setup
- river discharge
- observed sea level anomaly
- real-time data assimilation

## Repository structure

```text
.
├── README.md
├── requirements.txt
├── src/
│   └── generate_eot20_tide.py
└── docs/
    ├── REFERENCES.md
    ├── METHOD.md
    └── PRODUCT_SPEC.md
```

## Quick start

Install basic dependencies:

```bash
pip install -r requirements.txt
```

Inspect the EOT20 NetCDF file first:

```bash
python src/generate_eot20_tide.py inspect --eot20 ./EOT20_ocean.nc
```

Generate 5 days of 3-hourly NetCDF outputs:

```bash
python src/generate_eot20_tide.py generate \
  --eot20 ./EOT20_ocean.nc \
  --out-dir ./out_eot20_tide \
  --run 2026052000 \
  --days 5 \
  --step-hours 3 \
  --write-netcdf
```

Generate NetCDF and GRIB2 outputs:

```bash
python src/generate_eot20_tide.py generate \
  --eot20 ./EOT20_ocean.nc \
  --out-dir ./out_eot20_tide \
  --run 2026052000 \
  --days 5 \
  --step-hours 3 \
  --write-netcdf \
  --write-grib \
  --bits-per-value 12
```

## Important validation points

Before production use, validate:

1. EOT20 variable names and dimensions.
2. Amplitude unit: `m`, `cm`, or `mm`.
3. Phase convention: `cos(speed*t - phase)` vs `cos(speed*t + phase)`.
4. Whether astronomical and nodal corrections are required for the target accuracy.
5. GRIB2 parameter metadata and local parameter definition.
6. Comparison against known tide gauge or a trusted tide prediction library/model.

## Suggested disclaimer

```text
This product provides astronomical tide height calculated from EOT20 tidal harmonic constituents.
It should not be interpreted as storm surge, meteorological water level, observed sea level, or wave information.
```
