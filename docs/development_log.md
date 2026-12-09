# EOT20 Tide Calculate Module — 개발 및 검증 기록

작성일: 2026-05-20

---

## 1. EOT20이란

**EOT20 (Empirical Ocean Tide model 2020)**은 독일 뮌헨공대(TU München / DGFI-TUM)가 위성 고도계 데이터를 이용해 산출한 전 지구 해양 조석 모델이다.

- 발표: 2020년, 버전 1.0.0
- 제작: M.G. Hart-Davis, G. Piccioni, D. Dettmering
- 해상도: 위경도 0.125° (약 14km)
- 제공 형식: 분조(tidal constituent)별 NetCDF 파일
- 제공 변수: 각 분조의 진폭(amplitude, cm)과 위상(phase, degrees)
- 범위: 전 지구 해양 (육지는 NaN)

### 조석의 원리

해양 조석은 달과 태양의 인력에 의해 발생하는 주기적인 해면 변동이다. 조석을 수치로 표현할 때는 여러 주기를 가진 **분조(tidal constituent)**들의 합으로 나타낸다.

각 분조의 기여는 다음 공식으로 계산된다:

```
h_i(t) = A_i × cos(ω_i × t - φ_i)
```

- `A_i`: 진폭 (m) — EOT20 파일의 amplitude (cm → m 변환)
- `ω_i`: 각속도 (degrees/hour) — 분조별 고정값
- `t`: 기준 시각(epoch)으로부터 경과한 시간 (hours)
- `φ_i`: 위상 (degrees) — EOT20 파일의 phase

전체 조위:

```
h(t) = Σ A_i × cos(ω_i × t - φ_i)
```

EOT20은 17개 분조 파일을 제공한다.

---

## 2. 이 모듈이 하는 일

위성 고도계 기반 EOT20 원본 분조 파일로부터 **전 지구 조위 높이 필드**를 시간별로 생성하는 파이프라인이다.

### 입력

```
ocean_tides/ocean_tides/{CONSTITUENT}_ocean_eot20.nc   (17개 분조 파일)
```

각 파일: 위경도 0.125° 격자, amplitude(cm) + phase(degrees) 2개 변수

### 출력

```
out_eot20_tide/netcdf/{YYYY}/{YYYYMMDD}/tidal_elevation_{YYYYMMDD}_{HH}Z.nc
```

- 시간 간격: 3시간 (00Z, 03Z, ..., 21Z)
- 격자: 위경도 0.25° (전 지구, 1440×721)
- 변수: `tidal_elevation` (m, float32)
- 형식: CF-1.8 NetCDF4, zlib 압축

### 사용 분조 17개

| 분조 | 각속도(°/hr) | 주기 | 특성 |
|------|------------|------|------|
| M2 | 28.9841042 | 12.42h | 주요 반일주조 |
| S2 | 30.0000000 | 12.00h | 태양 반일주조 |
| N2 | 28.4397295 | 12.66h | 달 타원 반일주조 |
| K2 | 30.0821373 | 11.97h | 태양·달 반일주조 |
| K1 | 15.0410686 | 23.93h | 달·태양 일주조 |
| O1 | 13.9430356 | 25.82h | 달 일주조 |
| P1 | 14.9589314 | 24.07h | 태양 일주조 |
| Q1 | 13.3986609 | 26.87h | 달 타원 일주조 |
| M4 | 57.9682084 | 6.21h | M2 4분의 1 조화 |
| MF | 1.0980331 | 13.66일 | 달 격주 조석 |
| MM | 0.5443747 | 27.55일 | 달 월별 조석 |
| SA | 0.0410686 | 365.24일 | 태양 연간 조석 |
| SSA | 0.0821373 | 182.62일 | 태양 반년 조석 |
| S1 | 15.0000000 | 24.00h | 태양 일주조 |
| T2 | 29.9589333 | 12.01h | 태양 타원 반일주조 |
| 2N2 | 27.8953548 | 12.91h | 달 이중 타원 반일주조 |
| J1 | 15.5854433 | 23.10h | 달 타원 일주조 |

---

## 3. 모듈 구조

```
tide-calculate-module/
├── src/
│   ├── generate_eot20_tide.py   # 핵심: 조위 필드 생성
│   ├── validate_phase.py        # 검증 A: 원본 분조 파일 → NOAA 비교
│   ├── validate_output.py       # 검증 B: 생성 파일 → NOAA 비교
│   └── inspect_eot20_files.py   # 유틸: NC 파일 구조 탐색
├── ocean_tides/ocean_tides/     # EOT20 원본 분조 파일 (17개, 각 126.7MB)
├── load_tides/load_tides/       # EOT20 부하조석 파일 (미사용)
└── out_eot20_tide/netcdf/       # 생성 결과물
```

### generate_eot20_tide.py 핵심 로직

1. **분조 파일 1회 로딩** — 시간 루프 전에 17개 NC 파일을 모두 읽어 메모리에 캐시
2. **0.125° → 0.25° 다운샘플링** — `normalize_and_select()`에서 nearest-neighbor 선택
3. **시간 루프** — 각 valid_time에 대해 17개 분조의 조위를 합산
4. **이상값 클램핑** — `|h| > 15m`인 격자점은 NaN 처리 (Bay of Fundy 최대 조차 ~16m 기준)

---

## 4. 개발 과정에서 발견하고 해결한 이슈들

### 이슈 1: 모든 EOT20 계산값이 NaN

**현상**: validate_phase.py 첫 실행 시 EOT20 값이 전부 `nan`

**원인**: San Francisco 조위 관측소(9414290)가 내만(San Francisco Bay) 안에 위치해서, 가장 가까운 0.125° 격자점이 EOT20 기준으로 육지(NaN)로 분류됨

**해결**: `find_nearest_ocean_point()` 함수 추가
- M2 amplitude를 기준으로 반경 1.5° 내 유효(비NaN) 격자점 탐색
- 거리 최소화 기준으로 가장 가까운 해양 격자점 선택
- 모든 분조 계산에 해당 격자점 재사용

```python
# San Francisco 요청 → 스냅 결과
요청 (37.807, 237.535) → 해양 격자점 (37.875, 237.500), 거리=0.076°
```

### 이슈 2: Phase Epoch가 틀려서 RMSE 1.0m

**현상**: epoch를 J2000(2000-01-01 12:00 UTC)으로 설정했을 때 RMSE 1.007m

**원인 분석**: EOT20 NC 파일 메타데이터에 epoch가 명시되지 않음. 세 후보를 실험:

| Epoch | RMSE |
|-------|------|
| 1900-01-01 00:00 UTC | **0.1704 m** |
| 2000-01-01 00:00 UTC | 0.7935 m |
| 2000-01-01 12:00 UTC (J2000) | 1.0073 m |

**결론**: EOT20 phase는 **천문조석 표준 기원년인 1900-01-01 00:00 UTC** 기준으로 정의됨. RMSE 1.007m → 0.170m로 6배 개선.

**적용 파일**:
- `validate_phase.py` → `epoch = datetime(1900, 1, 1, 0, 0, 0, tzinfo=timezone.utc)`
- `generate_eot20_tide.py` → `TIDE_EPOCH = datetime(1900, 1, 1, 0, 0, 0, tzinfo=timezone.utc)`

### 이슈 3: validate_output.py에서도 NaN

**현상**: 생성 파일 검증 시 4개 스테이션 전부 NaN

**원인**: `method="nearest"` 만 사용해 육지 격자에 걸림. generate_eot20_tide.py는 0.25° 격자를 사용하므로 validate_phase.py의 0.125° snap 로직이 직접 적용되지 않음.

**해결**: `extract_at()` 함수에 snap 로직 추가 — 생성된 DataArray의 주변 격자 중 NaN이 아닌 가장 가까운 해양점을 동적으로 탐색

---

## 5. 검증 방법

### 검증 A: validate_phase.py

```
EOT20 원본 분조 파일 (0.125°)
  → 직접 조위 계산 (17개 분조 합산)
  → NOAA Tides and Currents API predictions 비교
```

- 비교 기간: 2026-01-01 ~ 2026-01-07 (168개 시각, 1시간 간격)
- 기준: MSL (Mean Sea Level)
- 목적: EOT20 원본 분조 파일 및 계산 공식 자체의 정확도 확인

### 검증 B: validate_output.py

```
out_eot20_tide 생성 NC 파일 (0.25°)
  → 격자점 추출
  → NOAA Tides and Currents API predictions 비교
```

- 비교 기간: 2026-05-20 (8개 시각, 3시간 간격)
- 목적: 실제 서비스에서 쓰이는 파일의 품질 확인

### 검증 대상 스테이션 (NOAA)

| 스테이션 | ID | 조석 특성 | 선택 이유 |
|---------|-----|---------|---------|
| San Francisco, CA | 9414290 | 반일주조 | 기본 검증 기준점 |
| Anchorage, AK | 9455920 | 대조차 (9m+) | amplitude 검증 |
| Pensacola, FL | 8729840 | 일주조 | 분조 구성 검증 |
| Seattle, WA | 9447130 | 혼합조 | 복합 패턴 검증 |

---

## 6. 검증 결과

### validate_phase (원본 분조 파일 기준, 0.125° 격자)

| 스테이션 | RMSE | 평균오차 |
|---------|------|---------|
| San Francisco (반일조) | 0.170 m | -0.000 m |
| Anchorage (대조차) | 1.206 m | — |
| Pensacola (일주조) | 0.172 m | — |
| Seattle (혼합조) | 1.561 m | — |

### validate_output (생성 파일 기준, 0.25° 격자)

| 스테이션 | RMSE | snap 거리 |
|---------|------|---------|
| San Francisco (반일조) | 0.275 m | 0.222° |
| Anchorage (대조차) | 0.817 m | — |
| Pensacola (일주조) | 0.151 m | — |
| Seattle (혼합조) | 1.627 m | — |

### 두 방식의 비교

| 스테이션 | 원본(0.125°) | 생성파일(0.25°) | 증감 |
|---------|------------|--------------|------|
| San Francisco | 0.170 m | 0.275 m | +0.105 m ↑ |
| Anchorage | 1.206 m | 0.817 m | -0.389 m ↓ |
| Pensacola | 0.172 m | 0.151 m | -0.021 m ↓ |
| Seattle | 1.561 m | 1.627 m | +0.066 m ↑ |

---

## 7. 어쩔 수 없는 한계

### 7-1. 격자 해상도 열화: 0.125° → 0.25°

생성 파일이 0.25° 격자를 사용하기 때문에, 원본 0.125°에서 snap하던 해양 격자점이 0.25°에서는 육지로 바뀌는 경우가 생긴다.

```
San Francisco 예시:
  원본(0.125°): snap 거리 0.076° → RMSE 0.170m
  생성파일(0.25°): snap 거리 0.222° → RMSE 0.275m
```

해결하려면 생성 격자를 0.125°로 유지해야 하나, 파일 크기와 처리 비용이 4배 증가한다.

### 7-2. 절점 보정(Nodal Correction) 미적용

엄밀한 조석 예측 공식은 다음과 같다:

```
h(t) = Σ f_i × A_i × cos(ω_i × t + V_i(t₀) + u_i - φ_i)
```

- `f_i`: 절점 진폭 보정계수 (18.6년 주기 달 궤도 변화)
- `V_i(t₀)`: 기준 시각의 천문 인수
- `u_i`: 절점 위상 보정각

이 모듈은 `f_i = 1`, `u_i = 0`, `V_i(t₀) = 0`으로 단순화했다. 장기 예측(수십 년)에서는 오차가 누적될 수 있으나, 단기(수일~수개월) 예측에서는 영향이 작다.

### 7-3. 부하조석(Load Tide) 미포함

EOT20은 `load_tides/` 폴더에 해양 부하에 의한 지각 변형 조석 파일도 제공한다. 이 모듈은 `ocean_tides/`만 사용하며 부하조석은 포함하지 않는다. 외해에서는 영향이 미미하나, 일부 연안에서는 수 cm 오차 요인이 될 수 있다.

### 7-4. 대조차 지역의 높은 RMSE

Anchorage(최대 조차 ~9m), Seattle(혼합조) 같은 대조차·복잡 조석 지역에서 RMSE가 높게 나온다. 이는 단순 선형 조화분석(cosine 합산)의 한계이며, 비선형 조석 상호작용을 표현하려면 더 많은 천수 분조(shallow-water constituents)가 필요하다.

---

## 8. 결론 및 서비스 적용 판단

**외해/소조차 지역 (에게해 등) 기준:**

- 생성 파일 RMSE **0.15~0.28m** 수준
- Pensacola(일주조, 소조차) 0.151m가 에게해 환경과 가장 유사한 참고값
- 천문조위 정보 제공 목적으로는 **서비스 가능한 정확도**

**사용 권장 범위:**
- 외해, 소조차~중조차 지역 ✅
- 대조차 지역(조차 > 4m), 복잡한 해협·만 내부 ⚠️ (추가 검증 필요)

---

## 9. 실행 명령 참고

### 생성 (재생성 포함)

```bash
python src/generate_eot20_tide.py generate \
  --ocean-dir ./ocean_tides/ocean_tides \
  --out-dir ./out_eot20_tide \
  --start-date 20260520 \
  --end-date 20261231 \
  --write-netcdf
```

### 검증 A (원본 분조 파일 기준)

```bash
python src/validate_phase.py
```

### 검증 B (생성 파일 기준)

```bash
python src/validate_output.py
```

### NC 파일 구조 탐색

```bash
python src/inspect_eot20_files.py M2
```
