# EOT20 Tide Pipeline — 작업 보고

**작업일** : 2026-05-20  
**담당** : hjk@bluemap.dev

---

## 개요

EOT20 기반 전지구 천문조 조위 데이터 파이프라인 구축.  
S3 적재 + MongoDB 메타데이터 등록 + 기존 weather-api 연계까지 완료.

---

## 파이프라인 구성

| 항목 | 값 |
|------|-----|
| source | `eot20` |
| model | `tide` |
| dataset_code | `computed` |
| variable | `tidal_elevation` |
| 시간 간격 | 3h (00Z / 03Z / … / 21Z) |
| 공간 해상도 | 0.25° × 0.25° |
| S3 버킷 | `optimal-loads` |
| S3 경로 | `eot20/tide/{YYYY}/{YYYY-MM}/{YYYY-MM-DD}/` |
| DB | `optimal_loads.assets_metadata` |

---

## 메타데이터 설계 (최종)

```json
{
  "source":         "eot20",
  "dataset_code":   "computed",
  "model":          "tide",
  "type":           "forecast",
  "stream":         "ocean",
  "variable":       "tidal_elevation",
  "unit":           "m",
  "resolution":     { "lon_deg": 0.25, "lat_deg": 0.25 },

  "run_time_utc":   "2026-05-01T03:00:00Z",
  "step_hours":     0,
  "valid_time_utc": "2026-05-01T03:00:00Z",

  "format":         "netcdf",
  "content_type":   "application/x-netcdf",

  "source_parameters": {
    "eot20": {
      "model":        "EOT20",
      "version":      "1.0.0",
      "constituents": 17,
      "epoch":        "1900-01-01T00:00:00Z",
      "phase_sign":   -1,
      "note": "Astronomical tide only. Does not include storm surge, wave height, or meteorological water level."
    }
  }
}
```

> tide는 run 개념이 없으므로 `run_time_utc = valid_time_utc`, `step_hours = 0` 으로 통일.

---

## 이슈 해결

### 1. `eot20/` 디렉토리 미생성

`ROOT_DIR = "eot20/tide/"` 기준 while 루프가 상위 `eot20/` 문서를 생성하지 않아 뷰어 루트에 미노출.

**Fix** : while 루프 종료 후 `eot20/` 문서 명시적 upsert 추가.

---

### 2. `$setOnInsert` + `$addToSet` 충돌

`children_dirs` 필드를 두 연산자가 동시에 참조해 MongoDB error code 40 발생.

**Fix** : `$setOnInsert`에서 `children_dirs: []` 제거.

---

### 3. 메타데이터 필드 오류

| 필드 | 기존 | 수정 |
|------|------|------|
| `run_time_utc` | 스크립트 실행일 00Z | `valid_time` |
| `step_hours` | `null` | `0` |
| `type` | `"tide"` | `"forecast"` |

기존 `/api/griddata`가 `type: "forecast"` 하드코딩 조회 → `type` 수정으로 API 변경 없이 연계.

---

## API 연계

기존 weather-api 엔드포인트 그대로 사용. 전용 엔드포인트 추가 불필요.

**포인트 조회**
```
GET /api/griddata?source=eot20&dataset_code=computed&model=tide
                 &variable=tidal_elevation
                 &run_time_utc={valid_time}&step_hours=0
                 &lat={lat}&lon={lon}&buffer_km={km}
```

**bbox 조회**
```
GET /api/griddata?source=eot20&dataset_code=computed&model=tide
                 &variable=tidal_elevation
                 &run_time_utc={valid_time}&step_hours=0
                 &nw_lon={lon}&nw_lat={lat}&se_lon={lon}&se_lat={lat}
```

**파일 다운로드**
```
GET /api/gridfile?source=eot20&dataset_code=computed&model=tide
                 &variable=tidal_elevation
                 &run_time_utc={valid_time}&step_hours=0
```

---

## 배치 실행

```bash
# 클린업 (잘못 적재된 날짜 재처리 시)
python tide_cleanup.py --date YYYYMMDD

# 파이프라인 실행
python tide_pipeline.py --start-date YYYYMMDD --end-date YYYYMMDD
```

하루 8개 파일 (3h 간격), NC 생성 → S3 업로드 → MongoDB 적재 순으로 처리.  
로컬 NC 파일은 S3 업로드 완료 후 자동 삭제.
